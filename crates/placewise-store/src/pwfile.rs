//! Installed schema-3 packs: one `<name>-<version>.pw` file each (docs/pack-format.md, "Schema
//! 3"), checked through placewise-pack's reader and kept in the form the storage policy names.

use std::borrow::Cow;
use std::fs::{self, File};
use std::io::{self, BufWriter, Read, Seek, SeekFrom, Write};
use std::path::Path;
use std::sync::Mutex;

use placewise_pack::pw::{INFLATED_FROM, Options, Pw};
use placewise_pack::{ByteSource, ReadError};
use serde_json::Value;

/// How an installed schema-3 pack is kept on disk (docs/pack-format.md, "The storage policy").
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Form {
    /// As published: compressed frames, decoded as they are read. The default.
    #[default]
    Compressed,
    /// Every section raw (about twice the size): read in place, nothing decoded.
    Inflated,
}

impl Form {
    pub fn parse(text: &str) -> Option<Self> {
        match text {
            "compressed" => Some(Self::Compressed),
            "inflated" => Some(Self::Inflated),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Compressed => "compressed",
            Self::Inflated => "inflated",
        }
    }
}

/// The one place that decides each pack's installed form: a default, and per-pack overrides.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct StoragePolicy {
    pub default: Form,
    pub packs: std::collections::BTreeMap<String, Form>,
}

impl StoragePolicy {
    /// The form pack `name` is kept in.
    pub fn form(&self, name: &str) -> Form {
        self.packs.get(name).copied().unwrap_or(self.default)
    }
}

/// A file read by `pread`-style calls (no map: the store checks packs, it doesn't serve them).
pub(crate) struct FileSource {
    file: Mutex<File>,
    size: u64,
}

impl FileSource {
    pub(crate) fn open(path: &Path) -> io::Result<Self> {
        let file = File::open(path)?;
        let size = file.metadata()?.len();
        Ok(Self {
            file: Mutex::new(file),
            size,
        })
    }
}

impl ByteSource for FileSource {
    fn size(&self) -> u64 {
        self.size
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        if offset.checked_add(len as u64).is_none_or(|end| end > self.size) {
            return Err(ReadError::Fetch(format!(
                "bytes {offset}+{len} past the end ({})",
                self.size
            )));
        }
        let mut file = self
            .file
            .lock()
            .map_err(|_| ReadError::Fetch("file lock poisoned".into()))?;
        let mut buf = vec![0u8; len];
        file.seek(SeekFrom::Start(offset))
            .and_then(|_| file.read_exact(&mut buf))
            .map_err(|e| ReadError::Fetch(e.to_string()))?;
        Ok(Cow::Owned(buf))
    }
}

/// Problems with the `.pw` at `path` as pack `name` `version` (`expected_from` says who claims
/// so). `full` hashes every section (and frame); without it only the header, directory and
/// manifest are checked, which is what opening it costs anyway.
pub(crate) fn check_pw(
    path: &Path,
    name: &str,
    version: &str,
    expected_from: &str,
    full: bool,
) -> io::Result<Vec<String>> {
    let source = FileSource::open(path)?;
    let pw = match Pw::open_with(source, small_cache()) {
        Ok(pw) => pw,
        Err(e) => return Ok(vec![e.to_string()]),
    };
    let mut problems = Vec::new();
    let manifest = pw.manifest();
    let field = |k: &str| manifest.get(k).and_then(Value::as_str).unwrap_or("");
    if field("name") != name || field("version") != version {
        problems.push(format!(
            "the manifest names {} {}, not {name} {version} as {expected_from} says",
            field("name"),
            field("version")
        ));
    }
    if full && let Err(e) = pw.verify_sections() {
        problems.push(e.to_string());
    }
    Ok(problems)
}

/// The manifest of the `.pw` at `path` (its header and directory are read, no section).
pub(crate) fn manifest(path: &Path) -> io::Result<Value> {
    let pw = Pw::open_with(FileSource::open(path)?, small_cache()).map_err(io::Error::other)?;
    Ok(pw.manifest().clone())
}

/// The published file's SHA-256 that the inflated `.pw` at `path` recorded at install, or `None`
/// for a pack kept as published (its own bytes are the published file's).
pub(crate) fn published_sha256(path: &Path) -> io::Result<Option<String>> {
    let source = FileSource::open(path)?;
    let pw = Pw::open_with(source, small_cache()).map_err(io::Error::other)?;
    if !pw.inflated() {
        return Ok(None);
    }
    let Some(i) = pw.sections().iter().position(|s| s.name == INFLATED_FROM) else {
        return Err(io::Error::other(
            "an inflated pack without the published file's sha256",
        ));
    };
    let bytes = pw.section_bytes(i).map_err(io::Error::other)?;
    match std::str::from_utf8(&bytes) {
        Ok(hex) if hex.len() == 64 && hex.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) => {
            Ok(Some(hex.to_owned()))
        }
        _ => Err(io::Error::other(
            "an inflated pack whose recorded sha256 is not 64 hex characters",
        )),
    }
}

/// Write the inflated form of the `.pw` at `from` to `to` (a new file), recording `sha256`, the
/// published file's hash, with the prebuilt indexes the pack lacks (docs/pack-format.md,
/// "Prebuilt indexes"): every feature's border tree and point-in-polygon bands, which published
/// packs leave out to stay small, computed from its own vertices by the reader's code, so every
/// process mapping the inflated pack reads them in place. Returns the bytes written.
pub(crate) fn inflate(from: &Path, to: &Path, sha256: &str) -> Result<u64, String> {
    let source = FileSource::open(from).map_err(|e| format!("{}: {e}", from.display()))?;
    let pw = Pw::open_with(source, small_cache()).map_err(|e| e.to_string())?;
    let pack = placewise_pack::Pack::open(pw).map_err(|e| e.to_string())?;
    let extra = placewise_pack::prebuilt::sections(&pack, placewise_pack::prebuilt::Which::MISSING)
        .map_err(|e| format!("prebuilt indexes: {e}"))?;
    let pw = pack.container();
    let file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(to)
        .map_err(|e| format!("{}: {e}", to.display()))?;
    let mut out = BufWriter::new(file);
    let n = pw
        .inflate_with(Some(sha256), extra, &mut out)
        .map_err(|e| e.to_string())?;
    out.flush().map_err(|e| format!("{}: {e}", to.display()))?;
    out.into_inner()
        .map_err(|e| e.to_string())?
        .sync_all()
        .map_err(|e| format!("{}: {e}", to.display()))?;
    Ok(n)
}

fn small_cache() -> Options {
    Options {
        frame_cache_bytes: 4 << 20,
        ..Options::default()
    }
}
