//! A data directory: `packs/<name>-<version>/` (schemas 1 and 2) or `packs/<name>-<version>.pw`
//! (schema 3) for each installed pack, the cached index and the lock. Installing follows
//! docs/pack-format-schema2.md, "Distribution": a pack is either fully in place and verified, or
//! not there at all.
//!
//! The install pipeline is fetch → check the download's size and SHA-256 → unpack → check every
//! file → rename into place. A schema-3 pack is one `.pw` file: fetch → check size and SHA-256 →
//! check every section → keep it as published or inflate it, as the [`StoragePolicy`] says →
//! rename into place (docs/pack-format.md, "The storage policy").

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::time::SystemTime;

use sha2::{Digest, Sha256};

use crate::archive::{safe_extract, unpack_limit};
use crate::consts::{
    CHUNK_BYTES, DOWNLOAD_SLACK_BYTES, INDEX_CACHE, INDEX_V3_SCHEMA, LOCK_FILE, PACK_FILE_SCHEMA,
    PACK_FILE_SUFFIX, PACK_SCHEMAS, PACKS_DIR, SETS_DIR, TEMP_PREFIX,
};
use crate::fetch::is_fatal;
use crate::fsx::{TempTree, rename, temp_dir, write_atomic};
use crate::pwfile::{Form, StoragePolicy, check_pw, inflate};
use crate::verify::hex;
use crate::{
    DirLock, Entry, Error, Fetcher, Index, LockOptions, check_name, check_pack_dir, check_version,
    parse_pack_dir, version_key,
};

/// Paths inside a data directory. Pack paths are built only from validated names and versions,
/// so they can never point outside `packs/`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Layout {
    pub root: PathBuf,
}

impl Layout {
    pub fn packs(&self) -> PathBuf {
        self.root.join(PACKS_DIR)
    }

    pub fn index(&self) -> PathBuf {
        self.root.join(INDEX_CACHE)
    }

    pub fn lock(&self) -> PathBuf {
        self.root.join(LOCK_FILE)
    }

    /// The packs of index-v3 release `release`, each at the version its index listed it:
    /// `sets/<release>.json` ([`Store::cache_index`]).
    pub fn release_set(&self, release: &str) -> Result<PathBuf, Error> {
        Ok(self
            .root
            .join(SETS_DIR)
            .join(format!("{}.json", check_version(release)?)))
    }

    /// A pack directory (schemas 1 and 2).
    pub fn pack(&self, name: &str, version: &str) -> Result<PathBuf, Error> {
        Ok(self
            .packs()
            .join(format!("{}-{}", check_name(name)?, check_version(version)?)))
    }

    /// A schema-3 pack file.
    pub fn pack_file(&self, name: &str, version: &str) -> Result<PathBuf, Error> {
        Ok(self.packs().join(format!(
            "{}-{}{PACK_FILE_SUFFIX}",
            check_name(name)?,
            check_version(version)?
        )))
    }

    /// Where `name` `version` is installed: its `.pw` file when there is one, else its
    /// directory (which may not exist).
    pub fn installed_path(&self, name: &str, version: &str) -> Result<PathBuf, Error> {
        let file = self.pack_file(name, version)?;
        if fs::symlink_metadata(&file).is_ok_and(|m| m.is_file()) {
            return Ok(file);
        }
        self.pack(name, version)
    }
}

/// How an install may proceed.
pub struct InstallOptions<'a> {
    /// False to refuse any download (an offline or locked mode): a pack must already be intact.
    pub allow_download: bool,
    /// Base URLs (or local directories) of copies of the release, tried in order before the
    /// index's own URL and its mirrors ([`Index::candidates`]).
    pub extra_mirrors: Vec<String>,
    /// Called with (bytes received, bytes expected) as a download proceeds.
    pub progress: Option<&'a mut dyn FnMut(u64, u64)>,
    /// How schema-3 packs are kept (compressed as published, or inflated).
    pub storage: StoragePolicy,
}

impl Default for InstallOptions<'_> {
    fn default() -> Self {
        Self {
            allow_download: true,
            extra_mirrors: Vec::new(),
            progress: None,
            storage: StoragePolicy::default(),
        }
    }
}

/// The pack store over one data directory.
#[derive(Clone, Debug)]
pub struct Store {
    pub layout: Layout,
    pub lock_options: LockOptions,
}

impl Store {
    pub fn new(root: impl Into<PathBuf>) -> Self {
        Self {
            layout: Layout { root: root.into() },
            lock_options: LockOptions::default(),
        }
    }

    /// Cache `index` for offline use (absolute URLs, [`Index::to_cache_json`]), atomically. An
    /// index-v3's set (each pack at the version it lists) is kept under `sets/` first, since the
    /// next release's index replaces the cache while `data.pin` may still name this one
    /// ([`Store::pinned`]).
    pub fn cache_index(&self, index: &Index) -> Result<(), Error> {
        if let Some(release) = index.version.as_deref() {
            let set: BTreeMap<&str, &str> = index
                .entries()
                .iter()
                .map(|e| (e.name.as_str(), e.version.as_str()))
                .collect();
            let path = self.layout.release_set(release)?;
            let data = serde_json::to_vec(&set).expect("a map of strings serializes");
            write_atomic(&path, &data).map_err(|e| Error::io(path.display(), e))?;
        }
        let path = self.layout.index();
        write_atomic(&path, &index.to_cache_json()).map_err(|e| Error::io(path.display(), e))
    }

    /// Take the data directory's lock (installs, pruning and removal take it themselves).
    pub fn lock(&self) -> Result<DirLock, Error> {
        DirLock::acquire(&self.layout.lock(), self.lock_options)
    }

    /// Installed versions per pack, oldest first, by name.
    pub fn installed(&self) -> Result<BTreeMap<String, Vec<String>>, Error> {
        let packs = self.layout.packs();
        let mut found: BTreeMap<String, Vec<String>> = BTreeMap::new();
        let entries = match fs::read_dir(&packs) {
            Ok(e) => e,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(found),
            Err(e) => return Err(Error::io(packs.display(), e)),
        };
        for entry in entries {
            let entry = entry.map_err(|e| Error::io(packs.display(), e))?;
            let name = entry.file_name().to_string_lossy().into_owned();
            // temp dirs start with a dot; a symlink isn't something install created
            let Ok(kind) = entry.file_type() else {
                continue;
            };
            if name.starts_with('.') {
                continue;
            }
            let stem = match name.strip_suffix(PACK_FILE_SUFFIX) {
                Some(stem) if kind.is_file() => stem,
                None if kind.is_dir() => &name,
                _ => continue,
            };
            if let Some((pack, version)) = parse_pack_dir(stem) {
                found.entry(pack.to_owned()).or_default().push(version.to_owned());
            }
        }
        for versions in found.values_mut() {
            versions.sort_by_key(|v| version_key(v));
            versions.dedup(); // a .pw beside a directory of the same version
        }
        Ok(found)
    }

    /// Whether `name` `version` is installed and matches its `pack.json` byte for byte (a
    /// directory), or opens as that pack (a `.pw`: header, directory and manifest; its sections
    /// were hashed at install, and `verify` hashes them again).
    pub fn intact(&self, name: &str, version: &str) -> Result<bool, Error> {
        let file = self.layout.pack_file(name, version)?;
        if fs::symlink_metadata(&file).is_ok_and(|m| m.is_file()) {
            let problems = check_pw(&file, name, version, "its file name", false)
                .map_err(|e| Error::io(file.display(), e))?;
            return Ok(problems.is_empty());
        }
        let path = self.layout.pack(name, version)?;
        if !fs::symlink_metadata(&path).is_ok_and(|m| m.is_dir()) {
            return Ok(false);
        }
        let problems = check_pack_dir(&path, name, version, "its directory name")
            .map_err(|e| Error::io(path.display(), e))?;
        Ok(problems.is_empty())
    }

    /// Whether the installed pack of `entry`'s name and version is the build `entry` names: the
    /// file it was installed from has the entry's SHA-256. A release rebuilt before it is published
    /// keeps its version, so the version alone can't tell. True for a schema-1 or -2 directory,
    /// whose archive isn't kept, and for a pack that isn't installed as a file.
    pub fn is_build(&self, entry: &Entry) -> Result<bool, Error> {
        let installed = self.published_sha256(&entry.name, &entry.version)?;
        Ok(installed.is_none_or(|sha| sha == entry.sha256))
    }

    /// Problems with installed packs (every version of `name`, or of every pack), one line each,
    /// prefixed with the pack directory's name.
    pub fn verify(&self, name: Option<&str>) -> Result<Vec<String>, Error> {
        let mut installed = self.installed()?;
        if let Some(name) = name {
            check_name(name)?;
            let versions = installed.remove(name).ok_or_else(|| Error::NotInstalled {
                name: name.to_owned(),
                version: None,
            })?;
            installed = BTreeMap::from([(name.to_owned(), versions)]);
        }
        let mut problems = Vec::new();
        for (pack, versions) in &installed {
            for version in versions {
                let path = self.layout.installed_path(pack, version)?;
                let found = if path.is_file() {
                    check_pw(&path, pack, version, "its file name", true)
                } else {
                    check_pack_dir(&path, pack, version, "its directory name")
                }
                .map_err(|e| Error::io(path.display(), e))?;
                let dir = path.file_name().map_or_else(
                    || format!("{pack}-{version}"),
                    |n| n.to_string_lossy().into_owned(),
                );
                problems.extend(found.into_iter().map(|p| format!("{dir}: {p}")));
            }
        }
        Ok(problems)
    }

    /// Install pack `name` from `index` (its version, or `version`, which must be the one the
    /// index offers), after the packs it requires that aren't installed yet. A version already
    /// installed and intact is left alone, unless it is another build than the one the index names
    /// ([`Store::is_build`]) and may be downloaded. Returns the pack's directory or `.pw` file.
    pub fn install(
        &self,
        index: &Index,
        name: &str,
        version: Option<&str>,
        fetcher: &dyn Fetcher,
        options: &mut InstallOptions<'_>,
    ) -> Result<PathBuf, Error> {
        self.install_requiring(index, name, version, fetcher, options, &[])
    }

    fn install_requiring(
        &self,
        index: &Index,
        name: &str,
        version: Option<&str>,
        fetcher: &dyn Fetcher,
        options: &mut InstallOptions<'_>,
        requiring: &[&str],
    ) -> Result<PathBuf, Error> {
        check_name(name)?;
        if let Some(v) = version {
            check_version(v)?;
            let offered = index
                .get(name)
                .filter(|e| e.version == v && options.allow_download);
            if self.intact(name, v)? && offered.map_or(Ok(true), |e| self.is_build(e))? {
                return self.layout.installed_path(name, v);
            }
        }
        let entry = index.get(name).ok_or_else(|| {
            let offered: Vec<&str> = index.names().collect();
            let offered = if offered.is_empty() {
                "none".into()
            } else {
                offered.join(", ")
            };
            Error::Store(format!(
                "the index has no pack named '{name}' (available: {offered})"
            ))
        })?;
        if let Some(v) = version
            && v != entry.version
        {
            return Err(Error::Store(format!(
                "the index offers {name} {}, not {v}",
                entry.version
            )));
        }
        if !PACK_SCHEMAS.contains(&entry.schema) {
            return Err(Error::Unsupported(format!(
                "{name} {} uses pack schema {}, but this placewise reads schemas {PACK_SCHEMAS:?}; \
                 upgrade placewise to use it",
                entry.version, entry.schema
            )));
        }
        if (entry.schema == PACK_FILE_SCHEMA) != (index.schema == INDEX_V3_SCHEMA) {
            // a schema-3 pack in index.json would reach released clients; a release lists them in
            // index-v3.json only, and that lists nothing else
            return Err(Error::Unsupported(format!(
                "{name} {} uses pack schema {}, which index schema {} doesn't list \
                 (schema-3 packs come from index-v3.json, others from index.json)",
                entry.version, entry.schema, index.schema
            )));
        }
        let mut chain = requiring.to_vec();
        chain.push(name);
        for required in &entry.coverage.requires {
            if !chain.contains(&required.as_str()) && !self.installed()?.contains_key(required) {
                self.install_requiring(index, required, None, fetcher, options, &chain)?;
            }
        }
        let lock = self.lock()?;
        if self.intact(name, &entry.version)? && (!options.allow_download || self.is_build(entry)?) {
            // another process may have just installed it
            return self.layout.installed_path(name, &entry.version);
        }
        if !options.allow_download {
            return Err(Error::Offline(format!(
                "{name} {} can't be downloaded",
                entry.version
            )));
        }
        self.clean_temp();
        let candidates = index.candidates(name, &options.extra_mirrors);
        let mut quiet = |_, _| {};
        let progress: &mut dyn FnMut(u64, u64) = match options.progress.as_mut() {
            Some(p) => &mut **p,
            None => &mut quiet,
        };
        let form = options.storage.form(name);
        self.install_locked_as(entry, &candidates, fetcher, progress, &lock, form)
    }

    /// Fetch `entry` from the first of `candidates` that sends the right bytes, verify, unpack,
    /// check and rename into place. The caller holds `lock`. A schema-3 pack is kept compressed.
    pub fn install_locked(
        &self,
        entry: &Entry,
        candidates: &[String],
        fetcher: &dyn Fetcher,
        progress: &mut dyn FnMut(u64, u64),
        lock: &DirLock,
    ) -> Result<PathBuf, Error> {
        self.install_locked_as(entry, candidates, fetcher, progress, lock, Form::default())
    }

    /// [`Store::install_locked`], keeping a schema-3 pack in `form`.
    pub fn install_locked_as(
        &self,
        entry: &Entry,
        candidates: &[String],
        fetcher: &dyn Fetcher,
        progress: &mut dyn FnMut(u64, u64),
        lock: &DirLock,
        form: Form,
    ) -> Result<PathBuf, Error> {
        let top = format!("{}-{}", entry.name, entry.version);
        let packs = self.layout.packs();
        fs::create_dir_all(&packs).map_err(|e| Error::io(packs.display(), e))?;
        // inside packs/ so the final rename stays on one filesystem and is atomic
        let work = TempTree(temp_dir(&packs).map_err(|e| Error::io(packs.display(), e))?);
        let file = entry.schema == PACK_FILE_SCHEMA;
        let download = work.0.join(if file { "download.pw" } else { "download.tar.xz" });
        let mut failures: Vec<(String, Error)> = Vec::new();
        let mut fetched = false;
        for url in candidates {
            match download_one(url, entry, &top, fetcher, &download, progress, lock) {
                Ok(()) => {
                    fetched = true;
                    break;
                }
                Err(e) => {
                    let _ = fs::remove_file(&download);
                    if matches!(e, Error::Aborted(_) | Error::Io(_)) {
                        return Err(e);
                    }
                    failures.push((url.clone(), e));
                }
            }
        }
        if !fetched {
            return Err(all_failed(&top, failures));
        }
        if file {
            return self.place_file(entry, &top, &download, &work.0, form);
        }
        let unpacked = work.0.join("unpacked");
        fs::create_dir(&unpacked).map_err(|e| Error::io(unpacked.display(), e))?;
        safe_extract(&download, &unpacked, &top, unpack_limit(entry.size_bytes))?;
        let _ = fs::remove_file(&download);
        let staged = unpacked.join(&top);
        if !fs::symlink_metadata(&staged).is_ok_and(|m| m.is_dir()) {
            return Err(Error::Integrity(format!(
                "{top}: the archive has no {top}/ directory"
            )));
        }
        let problems = check_pack_dir(&staged, &entry.name, &entry.version, "the index")
            .map_err(|e| Error::io(staged.display(), e))?;
        if !problems.is_empty() {
            let more = if problems.len() > 3 {
                format!(" (and {} more)", problems.len() - 3)
            } else {
                String::new()
            };
            return Err(Error::Integrity(format!(
                "{top}: {}{more}",
                problems[..problems.len().min(3)].join("; ")
            )));
        }
        let target = self.layout.pack(&entry.name, &entry.version)?;
        if fs::symlink_metadata(&target).is_ok() {
            // a damaged copy: set it aside, it's deleted with `work`
            rename(&target, &work.0.join("damaged")).map_err(|e| Error::io(target.display(), e))?;
        }
        rename(&staged, &target).map_err(|e| Error::io(target.display(), e))?;
        Ok(target)
    }

    /// Check a downloaded `.pw` whole, keep it in `form`, and rename it into place.
    fn place_file(
        &self,
        entry: &Entry,
        top: &str,
        download: &Path,
        work: &Path,
        form: Form,
    ) -> Result<PathBuf, Error> {
        let problems = check_pw(download, &entry.name, &entry.version, "the index", true)
            .map_err(|e| Error::io(download.display(), e))?;
        if !problems.is_empty() {
            return Err(Error::Integrity(format!("{top}: {}", problems.join("; "))));
        }
        let staged = match form {
            Form::Compressed => download.to_path_buf(),
            Form::Inflated => {
                let inflated = work.join("inflated.pw");
                inflate(download, &inflated, &entry.sha256)
                    .map_err(|e| Error::Integrity(format!("{top}: inflating: {e}")))?;
                let _ = fs::remove_file(download);
                inflated
            }
        };
        let target = self.layout.pack_file(&entry.name, &entry.version)?;
        if fs::symlink_metadata(&target).is_ok() {
            rename(&target, &work.join("damaged")).map_err(|e| Error::io(target.display(), e))?;
        }
        rename(&staged, &target).map_err(|e| Error::io(target.display(), e))?;
        Ok(target)
    }

    /// Delete all but the newest `keep` versions of each pack, never the version data release
    /// `pin` holds it at (`Store::pinned`: an earlier release's where the release lists it from
    /// one). Returns what went.
    pub fn prune(&self, keep: usize, pin: Option<&str>) -> Result<Vec<(String, String)>, Error> {
        if keep < 1 {
            return Err(Error::Invalid("prune keeps at least one version".into()));
        }
        let _lock = self.lock()?;
        let mut removed = Vec::new();
        let pinned = pin.map(|p| self.pinned(p)).unwrap_or_default();
        for (name, versions) in self.installed()? {
            let mut spare: BTreeSet<&str> = versions[versions.len().saturating_sub(keep)..]
                .iter()
                .map(String::as_str)
                .collect();
            spare.extend(pin);
            spare.extend(pinned.get(&name).map(String::as_str));
            for version in &versions {
                if !spare.contains(version.as_str()) {
                    self.delete(&name, version)?;
                    removed.push((name.clone(), version.clone()));
                }
            }
        }
        Ok(removed)
    }

    /// Delete one installed version of a pack, or every version. Returns the versions removed.
    pub fn remove(&self, name: &str, version: Option<&str>) -> Result<Vec<String>, Error> {
        check_name(name)?;
        if let Some(v) = version {
            check_version(v)?;
        }
        let _lock = self.lock()?;
        let versions = self.installed()?.remove(name).unwrap_or_default();
        let targets: Vec<String> = match version {
            Some(v) => vec![v.to_owned()],
            None => versions.clone(),
        };
        if targets.is_empty() || !targets.iter().all(|t| versions.contains(t)) {
            return Err(Error::NotInstalled {
                name: name.to_owned(),
                version: version.map(str::to_owned),
            });
        }
        for v in &targets {
            self.delete(name, v)?;
        }
        Ok(targets)
    }

    /// Renamed aside first, so an interrupted delete leaves a temp dir, not a half-pack that looks
    /// installed. On Windows a pack another process has open can't be renamed: that's an error
    /// naming the directory, and the pack stays whole.
    fn delete(&self, name: &str, version: &str) -> Result<(), Error> {
        let file = self.layout.pack_file(name, version)?;
        if fs::symlink_metadata(&file).is_ok_and(|m| m.is_file()) {
            let packs = self.layout.packs();
            let doomed = TempTree(temp_dir(&packs).map_err(|e| Error::io(packs.display(), e))?);
            rename(&file, &doomed.0.join("doomed")).map_err(|e| Error::io(file.display(), e))?;
            drop(doomed);
            if fs::symlink_metadata(self.layout.pack(name, version)?).is_err() {
                return Ok(());
            }
        }
        let path = self.layout.pack(name, version)?;
        let packs = self.layout.packs();
        let packs_real = fs::canonicalize(&packs).map_err(|e| Error::io(packs.display(), e))?;
        let is_dir = fs::symlink_metadata(&path).is_ok_and(|m| m.is_dir());
        let inside = fs::canonicalize(&path)
            .ok()
            .and_then(|p| p.parent().map(|p| p == packs_real))
            .unwrap_or(false);
        if !is_dir || !inside {
            return Err(Error::Store(format!(
                "refusing to delete {}: not a pack directory inside {}",
                path.display(),
                packs_real.display()
            )));
        }
        let doomed = TempTree(temp_dir(&packs).map_err(|e| Error::io(packs.display(), e))?);
        rename(&path, &doomed.0.join("doomed")).map_err(|e| Error::io(path.display(), e))?;
        fs::remove_dir_all(&doomed.0).map_err(|e| Error::io(doomed.0.display(), e))?;
        Ok(())
    }

    /// Remove temp dirs that crashed installs left behind (older than the lock's stale age).
    /// Call it with the lock held.
    pub fn clean_temp(&self) {
        let Ok(entries) = fs::read_dir(self.layout.packs()) else {
            return;
        };
        let cutoff = SystemTime::now()
            .checked_sub(self.lock_options.stale)
            .unwrap_or(SystemTime::UNIX_EPOCH);
        for entry in entries.flatten() {
            let old_dir = entry.file_type().is_ok_and(|t| t.is_dir())
                && entry.file_name().to_string_lossy().starts_with(TEMP_PREFIX)
                && entry
                    .metadata()
                    .and_then(|m| m.modified())
                    .is_ok_and(|m| m < cutoff);
            if old_dir {
                let _ = fs::remove_dir_all(entry.path());
            }
        }
    }
}

/// Stream one candidate into `dest`, checking size and hash.
fn download_one(
    url: &str,
    entry: &Entry,
    top: &str,
    fetcher: &dyn Fetcher,
    dest: &Path,
    progress: &mut dyn FnMut(u64, u64),
    lock: &DirLock,
) -> Result<(), Error> {
    let expected = entry.size_bytes;
    let limit = expected.saturating_add(DOWNLOAD_SLACK_BYTES);
    let mut stream = fetcher.fetch(url, expected, &entry.sha256).map_err(|e| {
        if e.is_fatal() {
            Error::Aborted(e.to_string())
        } else {
            Error::Download(e.to_string())
        }
    })?;
    let mut out = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(dest)
        .map_err(|e| Error::io(dest.display(), e))?;
    let mut digest = Sha256::new();
    let mut buf = vec![0u8; CHUNK_BYTES];
    let mut done = 0u64;
    progress(0, expected);
    loop {
        let n = match stream.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) if is_fatal(&e) => return Err(Error::Aborted(e.to_string())),
            Err(e) => return Err(Error::Download(e.to_string())),
        };
        done += n as u64;
        if done > limit {
            return Err(Error::Download(format!(
                "{url} is larger than the {expected} bytes expected; stopped at {done}"
            )));
        }
        digest.update(&buf[..n]);
        out.write_all(&buf[..n])
            .map_err(|e| Error::io(dest.display(), e))?;
        progress(done, expected);
        lock.touch();
    }
    drop(stream);
    out.flush().map_err(|e| Error::io(dest.display(), e))?;
    let got = hex(&digest.finalize());
    if got != entry.sha256 {
        let truncated = if done < expected {
            format!(" (got {done} of {expected} bytes)")
        } else {
            String::new()
        };
        return Err(Error::Integrity(format!(
            "{top}: archive sha256 {got} doesn't match the index ({}){truncated}",
            entry.sha256
        )));
    }
    Ok(())
}

/// The error once every candidate failed: one candidate's own error, or every candidate's,
/// of the kind the last one had.
fn all_failed(top: &str, mut failures: Vec<(String, Error)>) -> Error {
    if failures.len() == 1
        && let Some((url, e)) = failures.pop()
    {
        // the one place tried, named unless the error already does
        return match e {
            Error::Download(m) if !m.contains(&url) => Error::Download(format!("{url}: {m}")),
            Error::Integrity(m) if !m.contains(&url) => Error::Integrity(format!("{m} (from {url})")),
            e => e,
        };
    }
    match failures.len() {
        0 => Error::Download(format!("{top}: no URL to fetch it from")),
        n => {
            let listed: Vec<String> = failures.iter().map(|(u, e)| format!("{u}: {e}")).collect();
            let message = format!("{top}: none of {n} locations sent it: {}", listed.join("; "));
            match failures.pop() {
                Some((_, Error::Integrity(_))) => Error::Integrity(message),
                _ => Error::Download(message),
            }
        }
    }
}
