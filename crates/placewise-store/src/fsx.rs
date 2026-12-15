//! File operations the store needs to be atomic on every platform.
//!
//! On Windows a rename onto, or out of, a path another handle has open is refused (ERROR_ACCESS_DENIED
//! or ERROR_SHARING_VIOLATION) for as long as that handle lives: a reader of the cached index, a
//! virus scanner, the search indexer. Those hold a file for milliseconds, so renames are retried
//! for a short while there (#30). Everywhere else a rename is atomic and `PermissionDenied` means
//! what it says, so it is never retried.

use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::time::Duration;

use crate::consts::TEMP_PREFIX;

/// How long a Windows rename keeps retrying a path held open elsewhere.
#[cfg(windows)]
const RETRY_FOR: Duration = Duration::from_secs(5);

/// Whether `e` is Windows refusing a path another handle holds: ERROR_ACCESS_DENIED (5, also a
/// file being deleted), ERROR_SHARING_VIOLATION (32) or ERROR_LOCK_VIOLATION (33). Never true
/// elsewhere.
pub(crate) fn held_open(e: &io::Error) -> bool {
    cfg!(windows)
        && (e.kind() == io::ErrorKind::PermissionDenied || matches!(e.raw_os_error(), Some(5 | 32 | 33)))
}

fn retrying<T>(mut op: impl FnMut() -> io::Result<T>) -> io::Result<T> {
    #[cfg(windows)]
    {
        let deadline = std::time::Instant::now() + RETRY_FOR;
        let mut pause = Duration::from_millis(1);
        loop {
            match op() {
                Err(e) if held_open(&e) && std::time::Instant::now() < deadline => {
                    sleep(pause);
                    pause = (pause * 2).min(Duration::from_millis(100));
                }
                other => return other,
            }
        }
    }
    #[cfg(not(windows))]
    op()
}

/// Sleeps, except on wasm32-unknown-unknown, which has no clock to sleep on (and no files for the
/// store to wait for either).
pub(crate) fn sleep(d: Duration) {
    #[cfg(not(all(target_family = "wasm", target_os = "unknown")))]
    std::thread::sleep(d);
    #[cfg(all(target_family = "wasm", target_os = "unknown"))]
    let _ = d;
}

/// `fs::rename`, retried on Windows while another handle holds either path.
pub(crate) fn rename(from: &Path, to: &Path) -> io::Result<()> {
    retrying(|| fs::rename(from, to))
}

/// A random-enough hex string for temporary names and lock tokens: std's per-process random
/// hash keys, mixed with the time and a counter. Not for cryptography.
pub(crate) fn random_hex() -> String {
    use std::hash::{BuildHasher, Hasher};
    use std::sync::atomic::{AtomicU64, Ordering};
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let mut h = std::collections::hash_map::RandomState::new().build_hasher();
    h.write_u64(COUNTER.fetch_add(1, Ordering::Relaxed));
    h.write_u32(std::process::id());
    if let Ok(t) = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH) {
        h.write_u128(t.as_nanos());
    }
    format!("{:016x}", h.finish())
}

/// A new, empty directory in `parent` named `.tmp-<random>`.
pub(crate) fn temp_dir(parent: &Path) -> io::Result<PathBuf> {
    loop {
        let path = parent.join(format!("{TEMP_PREFIX}{}", random_hex()));
        match fs::create_dir(&path) {
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            other => return other.map(|()| path),
        }
    }
}

/// Write `data` to `path` atomically: readers see the old file or the new one, never a part.
/// The temporary file sits beside `path`, so the rename stays on one filesystem.
pub fn write_atomic(path: &Path, data: &[u8]) -> io::Result<()> {
    let parent = path.parent().unwrap_or(Path::new("."));
    fs::create_dir_all(parent)?;
    let tmp = loop {
        let tmp = parent.join(format!("{TEMP_PREFIX}{}", random_hex()));
        match fs::OpenOptions::new().write(true).create_new(true).open(&tmp) {
            Ok(mut f) => {
                let written = io::Write::write_all(&mut f, data);
                drop(f);
                if let Err(e) = written {
                    let _ = fs::remove_file(&tmp);
                    return Err(e);
                }
                break tmp;
            }
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    };
    rename(&tmp, path).inspect_err(|_| {
        let _ = fs::remove_file(&tmp);
    })
}

/// Removes a directory tree on drop (a failed install's work directory).
pub(crate) struct TempTree(pub PathBuf);

impl Drop for TempTree {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
