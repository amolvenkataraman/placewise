//! An inter-process lock on the data directory, built on creating a file that mustn't exist yet
//! (`O_CREAT | O_EXCL`, `CREATE_NEW`), so it works on every OS and filesystem, network ones
//! included, without `flock` or `LockFileEx`.
//!
//! The holder writes a random token into the file and refreshes its modification time while it
//! works ([`DirLock::touch`]); a lock untouched for [`LockOptions::stale`] belongs to a process
//! that died, and the next one takes it over. Release deletes the file only if it still holds our
//! token, so a holder never deletes a lock another process took after breaking ours.
//!
//! Windows (#30): a file being deleted lingers until every handle to it closes, and creating it
//! again meanwhile fails with `PermissionDenied` rather than `AlreadyExists`; there that means
//! "held", and the waiter keeps polling.

use std::fs;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime};

use crate::Error;
use crate::consts::{LOCK_HEARTBEAT, LOCK_POLL, LOCK_STALE, LOCK_WAIT};
use crate::fsx::{random_hex, sleep};

#[derive(Clone, Copy, Debug)]
pub struct LockOptions {
    /// How long to wait for another holder before giving up.
    pub wait: Duration,
    /// A lock file untouched this long is taken over.
    pub stale: Duration,
    pub poll: Duration,
    /// `touch` refreshes the file at most this often.
    pub heartbeat: Duration,
}

impl Default for LockOptions {
    fn default() -> Self {
        Self {
            wait: LOCK_WAIT,
            stale: LOCK_STALE,
            poll: LOCK_POLL,
            heartbeat: LOCK_HEARTBEAT,
        }
    }
}

/// The held lock; dropping it releases it.
#[derive(Debug)]
pub struct DirLock {
    path: PathBuf,
    token: String,
    heartbeat: Duration,
    last_touch: Mutex<Instant>,
}

/// Whether creating the lock file failed because someone else's is there.
fn held_elsewhere(e: &io::Error) -> bool {
    e.kind() == io::ErrorKind::AlreadyExists || (cfg!(windows) && e.kind() == io::ErrorKind::PermissionDenied)
}

impl DirLock {
    /// Take the lock at `path`, waiting up to `options.wait` for another holder.
    pub fn acquire(path: &Path, options: LockOptions) -> Result<Self, Error> {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).map_err(|e| Error::io(parent.display(), e))?;
        }
        let deadline = Instant::now() + options.wait;
        let token = format!("{} {}\n", std::process::id(), random_hex());
        loop {
            match fs::OpenOptions::new().write(true).create_new(true).open(path) {
                Ok(mut f) => {
                    f.write_all(token.as_bytes())
                        .map_err(|e| Error::io(path.display(), e))?;
                    return Ok(Self {
                        path: path.to_owned(),
                        token,
                        heartbeat: options.heartbeat,
                        last_touch: Mutex::new(Instant::now()),
                    });
                }
                Err(e) if held_elsewhere(&e) => {
                    if break_if_stale(path, options.stale) {
                        continue;
                    }
                    if Instant::now() >= deadline {
                        return Err(Error::Lock(format!(
                            "another placewise process is using the data directory (lock file {}); \
                             if none is running, delete that file",
                            path.display()
                        )));
                    }
                    sleep(options.poll);
                }
                Err(e) => return Err(Error::io(path.display(), e)),
            }
        }
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Refresh the lock file's modification time, at most once per heartbeat, so others don't
    /// take it for stale during long work. Errors are ignored: the next touch tries again.
    pub fn touch(&self) {
        let Ok(mut last) = self.last_touch.lock() else {
            return;
        };
        if last.elapsed() < self.heartbeat {
            return;
        }
        *last = Instant::now();
        if let Ok(f) = fs::OpenOptions::new().append(true).open(&self.path) {
            let _ = f.set_modified(SystemTime::now());
        }
    }
}

impl Drop for DirLock {
    fn drop(&mut self) {
        let mut found = String::new();
        let ours = fs::File::open(&self.path)
            .and_then(|mut f| f.read_to_string(&mut found))
            .is_ok_and(|_| found == self.token);
        if ours {
            let _ = fs::remove_file(&self.path);
        }
    }
}

/// True if the lock is gone (or was stale and is now removed), so acquiring should be retried.
fn break_if_stale(path: &Path, stale: Duration) -> bool {
    let modified = match fs::metadata(path).and_then(|m| m.modified()) {
        Ok(m) => m,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return true,
        Err(_) => return false, // being deleted (Windows), or unreadable: held, as far as we know
    };
    let age = SystemTime::now()
        .duration_since(modified)
        .unwrap_or(Duration::ZERO);
    if age < stale {
        return false;
    }
    // Two waiters can both see the same stale lock; create_new still lets only one of them create
    // the next one. The remaining window (unlinking a lock created a moment ago) needs a holder
    // that died more than `stale` ago racing two newcomers, and costs one redundant install at
    // worst: the installer re-checks for an intact pack under the lock.
    match fs::remove_file(path) {
        Ok(()) => true,
        Err(e) => e.kind() == io::ErrorKind::NotFound,
    }
}
