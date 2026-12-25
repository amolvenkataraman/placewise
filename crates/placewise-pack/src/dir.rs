//! Schema 1 and 2 packs: a directory of `.npy`, `.bin` and JSON files (docs/pack-format.md),
//! read through [`PackFiles`], which whoever may open files implements (a directory of memory
//! maps in the bindings; [`MemFiles`] here, for tests and for packs held in memory).

use std::borrow::Cow;
use std::collections::BTreeMap;
use std::sync::{Arc, OnceLock};

use sha2::{Digest, Sha256};

use crate::array::ArrayInfo;
use crate::container::{Container, RawArray};
use crate::error::Error;
use crate::npy;
use crate::source::ByteSource;

/// Schemas this reader opens as directories.
pub const DIR_SCHEMAS: [u32; 2] = [1, 2];

const HASH_CHUNK: usize = 1 << 20;

/// The files of one pack directory, by POSIX path relative to it (`countries/geom/lat.npy`).
pub trait PackFiles {
    /// An open file.
    type File: ByteSource;

    /// The file at `path`, None when there is none. Implementations refuse paths that leave the
    /// pack (absolute, or with a `..` part).
    fn open(&self, path: &str) -> Result<Option<Self::File>, Error>;
}

/// Whether a manifest path stays inside the pack: relative, no `..`, not empty.
pub fn safe_path(path: &str) -> bool {
    !path.is_empty()
        && !path.starts_with('/')
        && !path.contains('\\')
        && !path.contains(':')
        && path.split('/').all(|p| !p.is_empty() && p != "." && p != "..")
}

/// Pack files held in memory: tests, and packs fetched whole into a buffer.
#[derive(Debug, Clone, Default)]
pub struct MemFiles(pub BTreeMap<String, Arc<[u8]>>);

impl MemFiles {
    /// Add (or replace) a file.
    pub fn insert(&mut self, path: &str, data: impl Into<Arc<[u8]>>) {
        self.0.insert(path.to_string(), data.into());
    }
}

impl PackFiles for MemFiles {
    type File = Arc<[u8]>;

    fn open(&self, path: &str) -> Result<Option<Self::File>, Error> {
        Ok(self.0.get(path).cloned())
    }
}

impl ByteSource for Arc<[u8]> {
    fn size(&self) -> u64 {
        (**self).size()
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, crate::ReadError> {
        (**self).bytes(offset, len)
    }

    fn in_place(&self) -> bool {
        true
    }

    fn shared(&self, offset: u64, len: usize) -> Option<crate::Shared> {
        let start = usize::try_from(offset).ok()?;
        let owner: Arc<dyn AsRef<[u8]> + Send + Sync> = Arc::new(Arc::clone(self));
        crate::Shared::new(owner, start, start.checked_add(len)?)
    }
}

struct Opened<S> {
    file: S,
    array: Option<ArrayInfo>,
}

/// A schema 1 or 2 pack directory as a [`Container`]. Files open on first use and stay open;
/// only the files `pack.json` lists are read.
pub struct DirContainer<F: PackFiles> {
    files: F,
    schema: u32,
    pack_json: serde_json::Value,
    /// path -> (sha256, size), as pack.json lists them
    listed: BTreeMap<String, (String, u64)>,
    opened: BTreeMap<String, OnceLock<Opened<F::File>>>,
}

impl<F: PackFiles> DirContainer<F> {
    /// Read `pack.json` and check its schema; nothing else is read.
    pub fn open(files: F) -> Result<Self, Error> {
        let pack_json = read_json(&files, "pack.json")?
            .ok_or_else(|| Error::Format("no pack.json; is this a pack directory?".into()))?;
        let schema = pack_json.get("schema").and_then(serde_json::Value::as_u64);
        let schema = match schema {
            Some(s) if DIR_SCHEMAS.contains(&(s as u32)) => s as u32,
            _ => {
                return Err(Error::Format(format!(
                    "pack schema {} is not supported; this reader reads schemas {DIR_SCHEMAS:?}",
                    pack_json.get("schema").unwrap_or(&serde_json::Value::Null)
                )));
            }
        };
        let mut listed = BTreeMap::new();
        if let Some(map) = pack_json.get("files").and_then(serde_json::Value::as_object) {
            for (path, meta) in map {
                let sha = meta.get("sha256").and_then(|v| v.as_str()).unwrap_or("");
                let size = meta
                    .get("size")
                    .and_then(serde_json::Value::as_u64)
                    .unwrap_or(u64::MAX);
                listed.insert(path.clone(), (sha.to_string(), size));
            }
        } else {
            return Err(Error::Format("pack.json: missing 'files'".into()));
        }
        let opened = listed.keys().map(|k| (k.clone(), OnceLock::new())).collect();
        Ok(Self {
            files,
            schema,
            pack_json,
            listed,
            opened,
        })
    }

    /// The files behind it.
    pub fn files(&self) -> &F {
        &self.files
    }

    fn file(&self, path: &str) -> Result<Option<&Opened<F::File>>, Error> {
        let Some(cell) = self.opened.get(path) else {
            return Ok(None);
        };
        if let Some(found) = cell.get() {
            return Ok(Some(found));
        }
        if !safe_path(path) {
            return Err(Error::Integrity(format!("{path}: path escapes the pack")));
        }
        let file = self
            .files
            .open(path)?
            .ok_or_else(|| Error::Integrity(format!("{path}: missing")))?;
        let array = if path.ends_with(".npy") {
            Some(npy::read_header(&file, path)?)
        } else {
            None
        };
        // two threads may both open it: either copy is the same file
        let _ = cell.set(Opened { file, array });
        Ok(cell.get())
    }

    fn verify_file(&self, path: &str, sha: &str, size: u64) -> Result<(), Error> {
        if !safe_path(path) {
            return Err(Error::Integrity(format!("{path}: path escapes the pack")));
        }
        let file = self
            .files
            .open(path)?
            .ok_or_else(|| Error::Integrity(format!("{path}: missing")))?;
        if file.size() != size {
            return Err(Error::Integrity(format!(
                "{path}: size {}, expected {size}",
                file.size()
            )));
        }
        let mut digest = Sha256::new();
        let mut at = 0u64;
        while at < size {
            let n = HASH_CHUNK.min((size - at) as usize);
            digest.update(&*file.bytes(at, n)?);
            at += n as u64;
        }
        if hex(&digest.finalize()) != sha {
            return Err(Error::Integrity(format!(
                "{path}: sha256 mismatch (corrupt or modified)"
            )));
        }
        Ok(())
    }
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn read_json<F: PackFiles>(files: &F, path: &str) -> Result<Option<serde_json::Value>, Error> {
    let Some(file) = files.open(path)? else {
        return Ok(None);
    };
    let text = file.bytes(0, file.size() as usize)?;
    let value: serde_json::Value =
        serde_json::from_slice(&text).map_err(|e| Error::Format(format!("{path}: unreadable JSON: {e}")))?;
    if !value.is_object() {
        return Err(Error::Format(format!("{path}: must be a JSON object")));
    }
    Ok(Some(value))
}

impl<F: PackFiles> Container for DirContainer<F> {
    fn schema(&self) -> u32 {
        self.schema
    }

    fn json(&self, name: &str) -> Result<Option<serde_json::Value>, Error> {
        if name == "pack.json" {
            return Ok(Some(self.pack_json.clone()));
        }
        // read whole each time (they are small, and read once, at open), listed or not: the
        // manifests are how a reader finds its way, even in a pack verify would refuse
        if !safe_path(name) {
            return Err(Error::Format(format!("{name}: not a path inside the pack")));
        }
        read_json(&self.files, name)
    }

    fn array(&self, name: &str) -> Result<Option<RawArray<'_>>, Error> {
        let path = format!("{name}.npy");
        let Some(opened) = self.file(&path)? else {
            return Ok(None);
        };
        let info = opened.array.clone().expect(".npy files have a header");
        let bytes = opened.file.bytes(info.offset, info.byte_len()?)?;
        Ok(Some((info, bytes)))
    }

    fn blob(&self, name: &str) -> Result<Option<Cow<'_, [u8]>>, Error> {
        let path = format!("{name}.bin");
        let Some(opened) = self.file(&path)? else {
            return Ok(None);
        };
        Ok(Some(opened.file.bytes(0, opened.file.size() as usize)?))
    }

    fn verify(&self) -> Result<(), Error> {
        for (path, (sha, size)) in &self.listed {
            self.verify_file(path, sha, *size)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn manifest_paths_stay_inside() {
        assert!(safe_path("countries/geom/lat.npy"));
        for bad in [
            "",
            "/etc/passwd",
            "../outside",
            "a/../b",
            "a//b",
            "C:/x",
            "a\\b",
            "./a",
        ] {
            assert!(!safe_path(bad), "{bad}");
        }
    }

    fn pack(files: &[(&str, &[u8])]) -> MemFiles {
        let mut listed = serde_json::Map::new();
        let mut out = MemFiles::default();
        for (path, data) in files {
            let sha = hex(&Sha256::digest(data));
            listed.insert(
                (*path).into(),
                serde_json::json!({"sha256": sha, "size": data.len()}),
            );
            out.insert(path, data.to_vec());
        }
        let manifest = serde_json::json!({"schema": 2, "name": "t", "version": "2026.11",
                                          "layers": [], "files": listed});
        out.insert("pack.json", serde_json::to_vec(&manifest).unwrap());
        out
    }

    #[test]
    fn verify_names_the_bad_file() {
        let files = pack(&[("a/strings.bin", b"\0abc"), ("a/x.bin", b"x")]);
        DirContainer::open(files.clone()).unwrap().verify().unwrap();
        let mut flipped = files.clone();
        flipped.insert("a/x.bin", b"y".to_vec());
        let err = DirContainer::open(flipped).unwrap().verify().unwrap_err();
        assert_eq!(
            err,
            Error::Integrity("a/x.bin: sha256 mismatch (corrupt or modified)".into())
        );
        let mut missing = files.clone();
        missing.0.remove("a/x.bin");
        let err = DirContainer::open(missing).unwrap().verify().unwrap_err();
        assert_eq!(err, Error::Integrity("a/x.bin: missing".into()));
        let mut resized = files;
        resized.insert("a/strings.bin", b"\0abcd".to_vec());
        let err = DirContainer::open(resized).unwrap().verify().unwrap_err();
        assert_eq!(err, Error::Integrity("a/strings.bin: size 5, expected 4".into()));
    }

    #[test]
    fn refuses_unknown_schemas_and_reads_only_listed_files() {
        let mut files = pack(&[("a/strings.bin", b"\0abc")]);
        files.insert("a/other.bin", b"zz".to_vec());
        let c = DirContainer::open(files.clone()).unwrap();
        assert_eq!(&*c.blob("a/strings").unwrap().unwrap(), b"\0abc");
        assert!(c.blob("a/other").unwrap().is_none());
        let mut manifest: serde_json::Value = serde_json::from_slice(&files.0["pack.json"]).unwrap();
        manifest["schema"] = 3.into();
        files.insert("pack.json", serde_json::to_vec(&manifest).unwrap());
        assert!(matches!(DirContainer::open(files), Err(Error::Format(_))));
    }
}
