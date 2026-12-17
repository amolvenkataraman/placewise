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
    Map(std::sync::Arc<Mmap>),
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

    /// The map's own pages, shared with every process mapping the file.
    fn in_place(&self) -> bool {
        true
    }

    fn shared(&self, offset: u64, len: usize) -> Option<placewise_pack::Shared> {
        let Self::Map(m) = self else { return None };
        let start = usize::try_from(offset).ok()?;
        let owner: std::sync::Arc<dyn AsRef<[u8]> + Send + Sync> = m.clone();
        placewise_pack::Shared::new(owner, start, start.checked_add(len)?)
    }

    /// Drop the pages wholly inside these ranges from the resident set (compressed frames the
    /// reader has decoded); they stay in the page cache and fault back in if read again.
    fn release(&self, ranges: &[(u64, usize)]) {
        #[cfg(unix)]
        if let Self::Map(m) = self {
            const PAGE: u64 = 4096;
            for &(offset, len) in ranges {
                let (start, end) = (offset.div_ceil(PAGE) * PAGE, (offset + len as u64) / PAGE * PAGE);
                if end > start && end <= m.len() as u64 {
                    // SAFETY: the map is a read-only private map of a file never written in
                    // place (map_file); MADV_DONTNEED drops its pages, and any read after
                    // refaults the same bytes from the file, so no borrowed slice sees a change.
                    let _ = unsafe {
                        m.unchecked_advise_range(
                            memmap2::UncheckedAdvice::DontNeed,
                            start as usize,
                            (end - start) as usize,
                        )
                    };
                }
            }
        }
        #[cfg(not(unix))]
        let _ = ranges;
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
        Ok(Some(Mapped::Map(std::sync::Arc::new(map))))
    }
}

fn io_error(path: &std::path::Path, e: &std::io::Error) -> Error {
    Error::Read(ReadError::Fetch(format!("{}: {e}", path.display())))
}

/// A whole file memory-mapped (a schema-3 pack).
pub fn map_file(path: &std::path::Path) -> Result<Mapped, Error> {
    let file = File::open(path).map_err(|e| io_error(path, &e))?;
    let len = file.metadata().map_err(|e| io_error(path, &e))?.len();
    if len == 0 {
        return Ok(Mapped::Empty);
    }
    // SAFETY: as for DirFiles::open: an installed pack file is never written to in place (the
    // store renames a verified file into place, and replaces rather than rewrites it).
    let map = unsafe { Mmap::map(&file) }.map_err(|e| io_error(path, &e))?;
    Ok(Mapped::Map(std::sync::Arc::new(map)))
}

/// A range fetcher the Python host supplies: a callable `fetch(offset, length) -> bytes` (HTTP
/// Range, a file read, anything), counted.
pub struct PyFetch {
    fetch: pyo3::Py<pyo3::PyAny>,
    size: u64,
    requests: std::sync::atomic::AtomicU64,
    bytes: std::sync::atomic::AtomicU64,
}

impl PyFetch {
    pub fn new(fetch: pyo3::Py<pyo3::PyAny>, size: u64) -> Self {
        Self {
            fetch,
            size,
            requests: 0.into(),
            bytes: 0.into(),
        }
    }

    /// (requests, bytes) fetched so far.
    pub fn counts(&self) -> (u64, u64) {
        use std::sync::atomic::Ordering::Relaxed;
        (self.requests.load(Relaxed), self.bytes.load(Relaxed))
    }
}

impl placewise_pack::RangeFetch for PyFetch {
    fn size(&self) -> u64 {
        self.size
    }

    fn fetch(&self, offset: u64, len: usize) -> Result<Vec<u8>, String> {
        use pyo3::prelude::*;
        use std::sync::atomic::Ordering::Relaxed;
        self.requests.fetch_add(1, Relaxed);
        self.bytes.fetch_add(len as u64, Relaxed);
        Python::attach(|py| {
            let got = self.fetch.call1(py, (offset, len)).map_err(|e| e.to_string())?;
            let bytes = got
                .cast_bound::<pyo3::types::PyBytes>(py)
                .map_err(|e| format!("fetch must return bytes: {e}"))?;
            Ok(bytes.as_bytes().to_vec())
        })
    }
}

/// The containers Python opens: a schema-1/2 directory, a schema-3 file (memory-mapped), or a
/// schema-3 file read by range through a host fetcher.
pub enum AnyContainer {
    Dir(placewise_pack::DirContainer<DirFiles>),
    File(placewise_pack::pw::Pw<Mapped>),
    Remote(placewise_pack::pw::Pw<placewise_pack::RangeSource<PyFetch>>),
}

macro_rules! each {
    ($self:ident, $c:ident => $e:expr) => {
        match $self {
            AnyContainer::Dir($c) => $e,
            AnyContainer::File($c) => $e,
            AnyContainer::Remote($c) => $e,
        }
    };
}

impl placewise_pack::Container for AnyContainer {
    fn schema(&self) -> u32 {
        each!(self, c => c.schema())
    }

    fn json(&self, name: &str) -> Result<Option<serde_json::Value>, Error> {
        each!(self, c => c.json(name))
    }

    fn array(&self, name: &str) -> Result<Option<placewise_pack::RawArray<'_>>, Error> {
        each!(self, c => c.array(name))
    }

    fn blob(&self, name: &str) -> Result<Option<Cow<'_, [u8]>>, Error> {
        each!(self, c => c.blob(name))
    }

    fn verify(&self) -> Result<(), Error> {
        each!(self, c => c.verify())
    }

    fn strings(&self, layer: &str) -> Result<Option<placewise_pack::StringTable<'_>>, Error> {
        each!(self, c => c.strings(layer))
    }

    fn framed(&self, name: &str) -> Result<bool, Error> {
        each!(self, c => c.framed(name))
    }

    fn shared(&self, name: &str) -> Result<Option<placewise_pack::Shared>, Error> {
        each!(self, c => c.shared(name))
    }

    fn in_place(&self, name: &str) -> Result<bool, Error> {
        each!(self, c => c.in_place(name))
    }

    fn array_frames(
        &self,
        name: &str,
        start: u64,
        end: u64,
    ) -> Result<Option<placewise_pack::Frames>, Error> {
        each!(self, c => c.array_frames(name, start, end))
    }

    fn array_info(&self, name: &str) -> Result<Option<placewise_pack::ArrayInfo>, Error> {
        each!(self, c => c.array_info(name))
    }
}
