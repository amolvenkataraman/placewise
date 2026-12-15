//! A pack directory on disk as [`PackFiles`]: each file memory-mapped on first use, so its pages
//! are read on demand and shared with every other process mapping the same pack.

use std::borrow::Cow;
use std::fs::File;
use std::io::ErrorKind;
use std::path::PathBuf;

use memmap2::Mmap;
use placewise_pack::{ByteSource, Error, PackFiles, ReadError, safe_path};

/// The files of a pack directory.
pub struct DirFiles {
    root: PathBuf,
}

impl DirFiles {
    pub fn new(root: PathBuf) -> Self {
        Self { root }
    }
}

/// One mapped file (an empty file has nothing to map).
pub enum Mapped {
    Map(Mmap),
    Empty,
}

impl ByteSource for Mapped {
    fn size(&self) -> u64 {
        match self {
            Self::Map(m) => m.len() as u64,
            Self::Empty => 0,
        }
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        match self {
            Self::Map(m) => m[..].bytes(offset, len),
            Self::Empty => [].bytes(offset, len),
        }
    }
}

impl PackFiles for DirFiles {
    type File = Mapped;

    fn open(&self, path: &str) -> Result<Option<Mapped>, Error> {
        if !safe_path(path) {
            return Err(Error::Integrity(format!("{path}: path escapes the pack")));
        }
        let full = self.root.join(path);
        let file = match File::open(&full) {
            Ok(f) => f,
            Err(e) if e.kind() == ErrorKind::NotFound => return Ok(None),
            Err(e) => return Err(io_error(&full, &e)),
        };
        let len = file.metadata().map_err(|e| io_error(&full, &e))?.len();
        if len == 0 {
            return Ok(Some(Mapped::Empty));
        }
        // SAFETY: the map is read-only. Packs are immutable once installed (the store renames a
        // verified directory into place and never writes to it), as NumPy's mmap_mode="r", which
        // this replaces, also assumed; a file truncated underneath would fault, as there.
        let map = unsafe { Mmap::map(&file) }.map_err(|e| io_error(&full, &e))?;
        Ok(Some(Mapped::Map(map)))
    }
}

fn io_error(path: &std::path::Path, e: &std::io::Error) -> Error {
    Error::Read(ReadError::Fetch(format!("{}: {e}", path.display())))
}
