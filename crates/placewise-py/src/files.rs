//! The packs Python opens: files on disk (`placewise-files`), or ranges a Python callable reads.

use std::borrow::Cow;

use placewise_files::{DirFiles, Mapped};
use placewise_pack::Error;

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

    fn section_sha256(&self, name: &str) -> Option<[u8; 32]> {
        each!(self, c => c.section_sha256(name))
    }

    fn lazy(&self, name: &str) -> Result<Option<placewise_pack::pw::Lazy>, Error> {
        each!(self, c => c.lazy(name))
    }

    fn take_read_error(&self) -> Option<Error> {
        each!(self, c => c.take_read_error())
    }
}
