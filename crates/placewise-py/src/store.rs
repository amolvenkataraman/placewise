//! `placewise._core` store functions and classes: `placewise-store` under `placewise.store`.
//!
//! The Python store keeps its API, settings and modes; this is the work underneath: the index
//! (`StoreIndex`), `releases.json` (`Releases`), installing, verifying, pruning and the lock
//! (`PackStore`, `StoreLock`). The fetcher is a Python callable (`placewise.store.net.open_stream`,
//! urllib), so the network code stays in Python. The GIL is released while the store works and
//! taken back only to call the fetcher, read its stream or report progress, so threads waiting on
//! the lock don't block the one holding it.

use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, Read};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use placewise_store::ondemand::{Needs, needed};
use placewise_store::resolve::Want;
use placewise_store::{
    Coverage, DirLock, Error, FetchError, Fetcher, Form, Index, InstallOptions, LockOptions, StoragePolicy,
    Store,
};
use pyo3::exceptions::{PyException, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// A Rust store error as the matching `placewise.store.errors` exception.
fn py_err(py: Python<'_>, e: Error) -> PyErr {
    let class = match &e {
        Error::Invalid(m) => return PyValueError::new_err(m.clone()),
        Error::Io(_) => {
            let Error::Io(io) = e else { unreachable!() };
            return io.into();
        }
        Error::NotInstalled { name, version } => {
            return errors(py)
                .and_then(|m| m.getattr("PackNotInstalled"))
                .and_then(|c| {
                    let kwargs = pyo3::types::PyDict::new(py);
                    kwargs.set_item("hint", false)?;
                    c.call((name, version), Some(&kwargs))
                })
                .map_or_else(|err| err, PyErr::from_value);
        }
        Error::Store(_) | Error::Aborted(_) => "StoreError",
        Error::Integrity(_) => "IntegrityError",
        Error::Download(_) => "DownloadError",
        Error::Unsupported(_) => "UnsupportedSchemaError",
        Error::Offline(_) => "OfflineError",
        Error::Lock(_) => "LockError",
    };
    errors(py)
        .and_then(|m| m.getattr(class))
        .and_then(|c| c.call1((e.to_string(),)))
        .map_or_else(|err| err, PyErr::from_value)
}

fn errors(py: Python<'_>) -> PyResult<Bound<'_, PyModule>> {
    py.import("placewise.store.errors")
}

/// A Python exception raised in a callback, kept to re-raise once the store returns.
type Stash = Arc<Mutex<Option<PyErr>>>;

fn stash_err(stash: &Stash, e: PyErr) {
    if let Ok(mut slot) = stash.lock()
        && slot.is_none()
    {
        *slot = Some(e);
    }
}

fn take_stash(stash: &Stash) -> Option<PyErr> {
    stash.lock().ok().and_then(|mut s| s.take())
}

fn has_stash(stash: &Stash) -> bool {
    stash.lock().is_ok_and(|s| s.is_some())
}

/// The fetcher: a Python callable `fetch(url, expected_size, expected_sha256)` returning an
/// object with `read(n)` (and optionally `close()`). An `Exception` it raises fails that URL (the
/// next candidate is tried); anything else (`KeyboardInterrupt`) stops the install and is
/// re-raised.
struct PyFetcher {
    fetch: Py<PyAny>,
    stash: Stash,
}

impl PyFetcher {
    fn failure(&self, py: Python<'_>, e: PyErr) -> FetchError {
        let message = e
            .value(py)
            .str()
            .map_or_else(|_| e.to_string(), |s| s.to_string());
        if e.is_instance_of::<PyException>(py) {
            FetchError::new(message)
        } else {
            stash_err(&self.stash, e);
            FetchError::fatal(message)
        }
    }
}

impl Fetcher for PyFetcher {
    fn fetch(
        &self,
        url: &str,
        expected_size: u64,
        expected_sha256: &str,
    ) -> Result<Box<dyn Read + '_>, FetchError> {
        Python::attach(
            |py| match self.fetch.call1(py, (url, expected_size, expected_sha256)) {
                Ok(stream) => Ok(Box::new(PyStream {
                    stream,
                    fetcher: self,
                }) as Box<dyn Read>),
                Err(e) => Err(self.failure(py, e)),
            },
        )
    }
}

struct PyStream<'a> {
    stream: Py<PyAny>,
    fetcher: &'a PyFetcher,
}

impl Read for PyStream<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        if has_stash(&self.fetcher.stash) {
            // a callback raised: stop here
            return Err(io::Error::other(FetchError::fatal("interrupted")));
        }
        Python::attach(|py| {
            let chunk = self
                .stream
                .call_method1(py, "read", (buf.len(),))
                .map_err(|e| io::Error::other(self.fetcher.failure(py, e)))?;
            let bytes = chunk
                .cast_bound::<PyBytes>(py)
                .map_err(|_| io::Error::other("the fetcher's stream returned something other than bytes"))?
                .as_bytes();
            let n = bytes.len().min(buf.len());
            buf[..n].copy_from_slice(&bytes[..n]);
            Ok(n)
        })
    }
}

impl Drop for PyStream<'_> {
    fn drop(&mut self) {
        Python::attach(|py| {
            if self.stream.bind(py).hasattr("close").unwrap_or(false) {
                let _ = self.stream.call_method0(py, "close");
            }
        });
    }
}

/// (kind, covers, requires, installed_bytes): `placewise.store.coverage.Coverage`'s fields.
type CoverageTuple = (String, Vec<String>, Vec<String>, Option<u64>);

fn coverage_tuple(c: &Coverage) -> CoverageTuple {
    (
        c.kind.clone(),
        c.covers.clone(),
        c.requires.clone(),
        c.installed_bytes,
    )
}

type EntryTuple = (
    String,
    String,
    u64,
    String,
    u64,
    Vec<String>,
    String,
    CoverageTuple,
);

/// A parsed `index.json`.
#[pyclass(frozen, module = "placewise._core")]
pub struct StoreIndex {
    inner: Arc<Index>,
}

#[pymethods]
impl StoreIndex {
    /// Parse index bytes read from `source` (a URL; relative pack URLs resolve against it).
    #[staticmethod]
    fn parse(py: Python<'_>, data: &[u8], source: &str) -> PyResult<Self> {
        let inner = Index::parse(data, source).map_err(|e| py_err(py, e))?;
        Ok(Self {
            inner: Arc::new(inner),
        })
    }

    /// Read and parse the index cached at `path`; `source` is its file URL. Read by Rust, whose
    /// files on Windows don't stop another thread replacing the cache meanwhile.
    #[staticmethod]
    fn read(py: Python<'_>, path: PathBuf, source: &str) -> PyResult<Self> {
        let data = py.detach(|| std::fs::read(&path))?;
        Self::parse(py, &data, source)
    }

    #[getter]
    fn source(&self) -> &str {
        &self.inner.source
    }

    /// Where a cached index was downloaded from; None for one that doesn't say.
    #[getter]
    fn fetched_from(&self) -> Option<&str> {
        self.inner.fetched_from.as_deref()
    }

    /// The release's version (index-v3.json), else None.
    #[getter]
    fn version(&self) -> Option<&str> {
        self.inner.version.as_deref()
    }

    #[getter]
    fn mirrors(&self) -> Vec<String> {
        self.inner.mirrors.clone()
    }

    /// (name, version, schema, sha256, size_bytes, sources, url, (kind, covers, requires,
    /// installed_bytes)) per pack, by name.
    fn entries(&self) -> Vec<EntryTuple> {
        self.inner
            .entries()
            .iter()
            .map(|e| {
                (
                    e.name.clone(),
                    e.version.clone(),
                    e.schema,
                    e.sha256.clone(),
                    e.size_bytes,
                    e.sources.clone(),
                    e.url.clone(),
                    coverage_tuple(&e.coverage),
                )
            })
            .collect()
    }

    /// Where to fetch pack `name`, in order (`extra`, then the index's URL, then its mirrors).
    #[pyo3(signature = (name, extra=Vec::new()))]
    fn candidates(&self, name: &str, extra: Vec<String>) -> Vec<String> {
        self.inner.candidates(name, &extra)
    }

    /// The pack resolver over this index (`Index::resolve`, #21): `preferences` and `installed`
    /// (name -> version) as JSON text, the resolution as JSON text.
    fn resolve(
        &self,
        py: Python<'_>,
        preferences: &str,
        installed: &str,
        allow_replace: bool,
    ) -> PyResult<String> {
        crate::resolver::resolve_index(py, &self.inner, preferences, installed, allow_replace)
    }

    /// The packs to fetch, in install order, and the release in use when the index's is another
    /// (nothing may be fetched then): `placewise_store::ondemand::needed`.
    #[pyo3(signature = (installed, kinds, countries, usable=None, everywhere=false, share_alike=false, languages=Vec::new(), region_languages=Vec::new(), release=None))]
    #[allow(clippy::too_many_arguments)]
    fn needed(
        &self,
        py: Python<'_>,
        installed: BTreeMap<String, Vec<String>>,
        kinds: BTreeSet<String>,
        countries: BTreeSet<String>,
        usable: Option<BTreeSet<String>>,
        everywhere: bool,
        share_alike: bool,
        languages: Vec<String>,
        region_languages: Vec<(String, Vec<String>)>,
        release: Option<&str>,
    ) -> PyResult<(Vec<String>, Option<String>)> {
        let needs = Needs {
            want: Want {
                countries: &countries,
                kinds: &kinds,
                usable: usable.as_ref(),
                everywhere,
                share_alike,
            },
            languages: &languages,
            region_languages: &region_languages,
            release,
        };
        let found = py.detach(|| needed(&self.inner, &installed, &needs));
        found
            .map(|n| (n.packs, n.held))
            .map_err(|e| crate::resolver::py_err(py, &e))
    }
}

/// A parsed `releases.json` (docs/pack-format.md, "releases.json"): every data release with its
/// schema and its index's path under a mirror's base, newest first.
#[pyclass(frozen, module = "placewise._core")]
pub struct Releases {
    inner: placewise_store::Releases,
}

#[pymethods]
impl Releases {
    /// Parse `releases.json` bytes; a malformed or doubled release, or an index that isn't a
    /// path, is a StoreError.
    #[staticmethod]
    fn parse(py: Python<'_>, data: &[u8]) -> PyResult<Self> {
        let inner = placewise_store::Releases::parse(data).map_err(|e| py_err(py, e))?;
        Ok(Self { inner })
    }

    /// (version, schema, index path) per release, newest first.
    fn entries(&self) -> Vec<(String, u64, String)> {
        self.inner
            .releases
            .iter()
            .map(|r| (r.version.clone(), r.schema, r.index.clone()))
            .collect()
    }

    /// The newest release of a schema in `schemas` (default: every pack schema this store
    /// installs) as (version, schema, its index's URL under `base`); None when there is none.
    #[pyo3(signature = (base, schemas = placewise_store::consts::PACK_SCHEMAS.to_vec()))]
    fn newest_index(
        &self,
        py: Python<'_>,
        base: &str,
        schemas: Vec<u64>,
    ) -> PyResult<Option<(String, u64, String)>> {
        let Some(release) = self.inner.newest(&schemas) else {
            return Ok(None);
        };
        let url = release.index_url(base).map_err(|e| py_err(py, e))?;
        Ok(Some((release.version.clone(), release.schema, url)))
    }
}

fn lock_options(wait: f64, stale: f64, poll: f64, heartbeat: f64) -> PyResult<LockOptions> {
    let d = |s: f64| {
        Duration::try_from_secs_f64(s).map_err(|_| PyValueError::new_err("lock timings must be >= 0"))
    };
    Ok(LockOptions {
        wait: d(wait)?,
        stale: d(stale)?,
        poll: d(poll)?,
        heartbeat: d(heartbeat)?,
    })
}

/// The packs in a data directory.
#[pyclass(frozen, module = "placewise._core")]
pub struct PackStore {
    inner: Store,
}

#[pymethods]
impl PackStore {
    #[new]
    fn new(root: PathBuf, wait: f64, stale: f64, poll: f64, heartbeat: f64) -> PyResult<Self> {
        let mut inner = Store::new(root);
        inner.lock_options = lock_options(wait, stale, poll, heartbeat)?;
        Ok(Self { inner })
    }

    /// Installed versions per pack, oldest first.
    fn installed(&self, py: Python<'_>) -> PyResult<BTreeMap<String, Vec<String>>> {
        py.detach(|| self.inner.installed()).map_err(|e| py_err(py, e))
    }

    /// Whether the installed pack `name`, at the index's version, is the build the index names
    /// (`Store::is_build`). False for a pack the index doesn't offer.
    fn is_build(&self, py: Python<'_>, index: &StoreIndex, name: &str) -> PyResult<bool> {
        let Some(entry) = index.inner.get(name) else {
            return Ok(false);
        };
        py.detach(|| self.inner.is_build(entry))
            .map_err(|e| py_err(py, e))
    }

    /// The installed regional packs of release `version` to open: `Store::regional`.
    #[pyo3(signature = (version, known, share_alike, pin=None))]
    fn regional(
        &self,
        py: Python<'_>,
        version: &str,
        known: BTreeSet<String>,
        share_alike: bool,
        pin: Option<&str>,
    ) -> PyResult<Vec<PathBuf>> {
        py.detach(|| self.inner.regional(version, &known, share_alike, pin))
            .map_err(|e| py_err(py, e))
    }

    /// Cache `index` in the data directory for offline use, and an index-v3's set: `Store::cache_index`.
    fn cache_index(&self, py: Python<'_>, index: &StoreIndex) -> PyResult<()> {
        py.detach(|| self.inner.cache_index(&index.inner))
            .map_err(|e| py_err(py, e))
    }

    /// Each pack's version in data release `release` as the cached index lists it: `Store::pinned`.
    fn pinned(&self, py: Python<'_>, release: &str) -> BTreeMap<String, String> {
        py.detach(|| self.inner.pinned(release))
    }

    fn intact(&self, py: Python<'_>, name: &str, version: &str) -> PyResult<bool> {
        py.detach(|| self.inner.intact(name, version))
            .map_err(|e| py_err(py, e))
    }

    #[pyo3(signature = (name=None))]
    fn verify(&self, py: Python<'_>, name: Option<&str>) -> PyResult<Vec<String>> {
        py.detach(|| self.inner.verify(name)).map_err(|e| py_err(py, e))
    }

    /// The SHA-256 of the file the release published for installed `name` `version` (None for
    /// a directory pack), placewise-store's `Store::published_sha256`.
    fn published_sha256(&self, py: Python<'_>, name: &str, version: &str) -> PyResult<Option<String>> {
        py.detach(|| self.inner.published_sha256(name, version))
            .map_err(|e| py_err(py, e))
    }

    /// Install `name` (and what it requires) from `index`, fetching with `fetch`. A schema-3
    /// pack is kept in the form `storage` names ("compressed" or "inflated"), or the one
    /// `storage_packs` gives for it by name.
    #[pyo3(signature = (index, name, version, fetch, allow_download, extra_mirrors, progress=None, storage="compressed", storage_packs=Vec::new()))]
    #[allow(clippy::too_many_arguments)]
    fn install(
        &self,
        py: Python<'_>,
        index: &StoreIndex,
        name: &str,
        version: Option<&str>,
        fetch: Py<PyAny>,
        allow_download: bool,
        extra_mirrors: Vec<String>,
        progress: Option<Py<PyAny>>,
        storage: &str,
        storage_packs: Vec<(String, String)>,
    ) -> PyResult<PathBuf> {
        let form = |text: &str| {
            Form::parse(text).ok_or_else(|| {
                PyValueError::new_err(format!(
                    "storage form {text:?} must be \"compressed\" or \"inflated\""
                ))
            })
        };
        let mut policy = StoragePolicy {
            default: form(storage)?,
            ..StoragePolicy::default()
        };
        for (pack, text) in &storage_packs {
            policy.packs.insert(pack.clone(), form(text)?);
        }
        let stash: Stash = Arc::default();
        let fetcher = PyFetcher {
            fetch,
            stash: stash.clone(),
        };
        let index = index.inner.clone();
        let result = py.detach(|| {
            let mut report = |done: u64, total: u64| {
                if let Some(p) = &progress {
                    Python::attach(|py| {
                        if let Err(e) = p.call1(py, (done, total)) {
                            stash_err(&stash, e);
                        }
                    });
                }
            };
            let mut options = InstallOptions {
                allow_download,
                extra_mirrors,
                progress: Some(&mut report),
                storage: policy,
            };
            self.inner.install(&index, name, version, &fetcher, &mut options)
        });
        if let Some(e) = take_stash(&stash) {
            return Err(e);
        }
        result.map_err(|e| py_err(py, e))
    }

    fn prune(&self, py: Python<'_>, keep: usize, pin: Option<&str>) -> PyResult<Vec<(String, String)>> {
        py.detach(|| self.inner.prune(keep, pin))
            .map_err(|e| py_err(py, e))
    }

    #[pyo3(signature = (name, version=None))]
    fn remove(&self, py: Python<'_>, name: &str, version: Option<&str>) -> PyResult<Vec<String>> {
        py.detach(|| self.inner.remove(name, version))
            .map_err(|e| py_err(py, e))
    }

    fn lock(&self) -> StoreLock {
        StoreLock {
            path: self.inner.layout.lock(),
            options: self.inner.lock_options,
            held: Mutex::new(None),
        }
    }
}

/// The data directory's lock as a context manager.
#[pyclass(frozen, module = "placewise._core")]
pub struct StoreLock {
    path: PathBuf,
    options: LockOptions,
    held: Mutex<Option<DirLock>>,
}

#[pymethods]
impl StoreLock {
    #[new]
    fn new(path: PathBuf, wait: f64, stale: f64, poll: f64, heartbeat: f64) -> PyResult<Self> {
        Ok(Self {
            path,
            options: lock_options(wait, stale, poll, heartbeat)?,
            held: Mutex::new(None),
        })
    }

    fn __enter__(slf: Py<Self>, py: Python<'_>) -> PyResult<Py<Self>> {
        let this = slf.get();
        let lock = py
            .detach(|| DirLock::acquire(&this.path, this.options))
            .map_err(|e| py_err(py, e))?;
        if let Ok(mut held) = this.held.lock() {
            *held = Some(lock);
        }
        Ok(slf)
    }

    fn __exit__(&self, _t: Py<PyAny>, _v: Py<PyAny>, _tb: Py<PyAny>) {
        if let Ok(mut held) = self.held.lock() {
            held.take();
        }
    }

    /// Refresh the lock during long work, so other processes don't take it for stale.
    fn touch(&self) {
        if let Ok(held) = self.held.lock()
            && let Some(lock) = held.as_ref()
        {
            lock.touch();
        }
    }
}

/// Problems with the pack directory `root` against its pack.json; empty if it's intact.
#[pyfunction]
fn check_pack_dir(
    py: Python<'_>,
    root: PathBuf,
    name: &str,
    version: &str,
    expected_from: &str,
) -> PyResult<Vec<String>> {
    Ok(py.detach(|| placewise_store::check_pack_dir(&root, name, version, expected_from))?)
}

/// Write `data` to `path` atomically.
#[pyfunction]
fn write_atomic(py: Python<'_>, path: PathBuf, data: &[u8]) -> PyResult<()> {
    Ok(py.detach(|| placewise_store::write_atomic(&path, data))?)
}

fn json_object(text: &str) -> PyResult<serde_json::Map<String, serde_json::Value>> {
    match serde_json::from_str(text) {
        Ok(serde_json::Value::Object(m)) => Ok(m),
        _ => Err(PyValueError::new_err("expected a JSON object")),
    }
}

/// (kind, covers, requires, installed_bytes) from a pack's name and layers.
#[pyfunction]
fn coverage_from_name(name: &str, layers: Vec<String>) -> CoverageTuple {
    coverage_tuple(&Coverage::from_name(name, layers.iter().map(String::as_str)))
}

/// The same from a pack.json (as JSON text), whose fields win.
#[pyfunction]
fn coverage_from_manifest(name: &str, manifest: &str, manifest_bytes: u64) -> PyResult<CoverageTuple> {
    Coverage::from_manifest(name, &json_object(manifest)?, manifest_bytes)
        .map(|c| coverage_tuple(&c))
        .map_err(PyValueError::new_err)
}

/// The same from an index entry (as JSON text).
#[pyfunction]
fn coverage_from_entry(name: &str, entry: &str) -> PyResult<CoverageTuple> {
    Coverage::from_entry(name, &json_object(entry)?)
        .map(|c| coverage_tuple(&c))
        .map_err(PyValueError::new_err)
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<StoreIndex>()?;
    m.add_class::<Releases>()?;
    m.add_class::<PackStore>()?;
    m.add_class::<StoreLock>()?;
    m.add_function(wrap_pyfunction!(check_pack_dir, m)?)?;
    m.add_function(wrap_pyfunction!(write_atomic, m)?)?;
    m.add_function(wrap_pyfunction!(coverage_from_name, m)?)?;
    m.add_function(wrap_pyfunction!(coverage_from_manifest, m)?)?;
    m.add_function(wrap_pyfunction!(coverage_from_entry, m)?)?;
    Ok(())
}
