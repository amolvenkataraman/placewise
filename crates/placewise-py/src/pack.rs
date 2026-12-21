//! `placewise._core.Pack` and `PolygonLayer`: packs read by `placewise-pack`, NumPy arrays in
//! and out, the GIL released while a query runs.

use std::borrow::Cow;
use std::path::PathBuf;
use std::sync::Arc;

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_files::{DirFiles, map_file};
use placewise_pack::pw::{Options as PwOptions, Pw};
use placewise_pack::{Container, DirContainer, Error};
use pyo3::create_exception;
use pyo3::exceptions::{PyIndexError, PyKeyError, PyOSError, PyValueError};
use pyo3::prelude::*;

use crate::files::{AnyContainer, PyFetch};

pub(crate) type DirPack = placewise_pack::Pack<crate::files::AnyContainer>;

create_exception!(
    placewise._core,
    PackFormatError,
    PyValueError,
    "Not a pack this reader can read."
);
create_exception!(
    placewise._core,
    PackIntegrityError,
    PyValueError,
    "A file is missing or doesn't match the checksum or size pack.json records for it."
);

pub(crate) fn py_err(e: Error) -> PyErr {
    match e {
        Error::Format(m) => PackFormatError::new_err(m),
        Error::Integrity(m) => PackIntegrityError::new_err(m),
        Error::NotFound(m) if m.contains("out of range") => PyIndexError::new_err(m),
        Error::NotFound(m) => PyKeyError::new_err(m),
        Error::Read(r) => PyOSError::new_err(r.to_string()),
    }
}

/// Values of a 1-D array, borrowed when contiguous.
pub(crate) fn values<'a, T: numpy::Element + Copy>(a: &'a PyReadonlyArray1<'_, T>) -> Cow<'a, [T]> {
    match a.as_slice() {
        Ok(s) => Cow::Borrowed(s),
        Err(_) => Cow::Owned(a.as_array().iter().copied().collect()),
    }
}

pub(crate) fn same_length(a: usize, b: usize) -> PyResult<()> {
    if a != b {
        return Err(PyValueError::new_err(format!(
            "arrays differ in length: {a} and {b}"
        )));
    }
    Ok(())
}

/// A pack: a directory (schema 1 or 2) or a `.pw` file (schema 3), memory-mapped, or a `.pw`
/// read by range through a fetcher the host supplies.
#[pyclass(frozen, module = "placewise._core")]
pub struct Pack {
    pub(crate) inner: Arc<DirPack>,
}

fn pw_of(pack: &DirPack) -> PyResult<PwRef<'_>> {
    match pack.container() {
        AnyContainer::File(p) => Ok(PwRef::File(p)),
        AnyContainer::Remote(p) => Ok(PwRef::Remote(p)),
        AnyContainer::Dir(_) => Err(PyValueError::new_err("not a schema-3 pack")),
    }
}

enum PwRef<'a> {
    File(&'a Pw<placewise_files::Mapped>),
    Remote(&'a Pw<placewise_pack::RangeSource<PyFetch>>),
}

macro_rules! with_pw {
    ($pack:expr, $p:ident => $e:expr) => {
        match pw_of($pack)? {
            PwRef::File($p) => $e,
            PwRef::Remote($p) => $e,
        }
    };
}

/// (dtype descr, shape, offset of bytes mapped in place, or the bytes).
type ArraySpec<'py> = (
    &'static str,
    Vec<u64>,
    Option<u64>,
    Option<Bound<'py, pyo3::types::PyBytes>>,
);
/// (name, dtype code, codec code, shape, raw bytes, stored bytes, frames).
type SectionRow = (String, u8, u8, Vec<u64>, u64, u64, usize);

fn dtype_descr(d: placewise_pack::Dtype) -> &'static str {
    use placewise_pack::Dtype as D;
    match d {
        D::U1 => "|u1",
        D::I1 => "|i1",
        D::U2 => "<u2",
        D::I2 => "<i2",
        D::U4 => "<u4",
        D::I4 => "<i4",
        D::U8 => "<u8",
        D::I8 => "<i8",
        D::F4 => "<f4",
        D::F8 => "<f8",
        D::Bool => "|b1",
    }
}

#[pymethods]
impl Pack {
    #[new]
    fn new(py: Python<'_>, path: PathBuf) -> PyResult<Self> {
        let inner = py.detach(|| -> Result<DirPack, Error> {
            if path.is_file() {
                let options = PwOptions {
                    frame_cache_bytes: placewise_pack::pw::INSTALLED_FRAME_CACHE,
                    ..PwOptions::default()
                };
                let pw = Pw::open_with(map_file(&path)?, options)?;
                DirPack::open(AnyContainer::File(pw))
            } else {
                DirPack::open(AnyContainer::Dir(DirContainer::open(DirFiles::new(path))?))
            }
        });
        Ok(Self {
            inner: Arc::new(inner.map_err(py_err)?),
        })
    }

    /// A schema-3 pack read by range: `fetch(offset, length) -> bytes` reads the file (HTTP
    /// Range, say), `size` is its length. Reads are rounded to `block` bytes and kept; decoded
    /// frames are kept up to `frame_cache_bytes`; every frame is checked against its hash.
    #[staticmethod]
    #[pyo3(signature = (fetch, size, head_bytes=None, block=4096, frame_cache_bytes=32 << 20))]
    fn remote(
        py: Python<'_>,
        fetch: Py<PyAny>,
        size: u64,
        head_bytes: Option<u64>,
        block: usize,
        frame_cache_bytes: usize,
    ) -> PyResult<Self> {
        let src = placewise_pack::RangeSource::with_block(PyFetch::new(fetch, size), block);
        let options = PwOptions {
            verify_frames: true,
            frame_cache_bytes,
            head_bytes,
        };
        let inner =
            py.detach(|| Pw::open_with(src, options).and_then(|p| DirPack::open(AnyContainer::Remote(p))));
        Ok(Self {
            inner: Arc::new(inner.map_err(py_err)?),
        })
    }

    /// The ids this pack retired (docs/pack-format.md, "Retired ids"), as (id, successor or None,
    /// note) in id order; None when it carries no table.
    #[allow(clippy::type_complexity)]
    fn retired(&self) -> PyResult<Option<Vec<(String, Option<String>, String)>>> {
        let table = self.inner.retired().map_err(py_err)?;
        Ok(table.map(|t| {
            t.iter()
                .map(|(id, to, note)| (id.to_string(), to.map(str::to_string), note.to_string()))
                .collect()
        }))
    }

    /// A JSON document by logical name (`pack.json`, `<layer>/layer.json`, ...), as text.
    fn json(&self, name: &str) -> PyResult<Option<String>> {
        let doc = self.inner.container().json(name).map_err(py_err)?;
        Ok(doc.map(|d| d.to_string()))
    }

    /// An array by logical name (schema 2's path without `.npy`): (dtype descr, shape, offset,
    /// data). `offset` is where its bytes start in a schema-3 file when they can be mapped in
    /// place (a raw section), and then `data` is None; else `data` is the bytes.
    fn array<'py>(&self, py: Python<'py>, name: &str) -> PyResult<Option<ArraySpec<'py>>> {
        let c = self.inner.container();
        if let AnyContainer::File(pw) = c {
            let logical = if let Some(rest) = name.strip_prefix("names/") {
                format!("search/{rest}")
            } else {
                name.to_string()
            };
            if let Some(s) = pw.section(&logical) {
                let translated = c.array(name).map_err(py_err)?.is_some_and(|(info, _)| {
                    !matches!(s.ty, placewise_pack::pw::format::SectionType::Array(d) if d == info.dtype)
                });
                if s.codec == placewise_pack::pw::format::Codec::Raw && !translated {
                    if let placewise_pack::pw::format::SectionType::Array(d) = s.ty {
                        return Ok(Some((dtype_descr(d), s.shape.clone(), Some(s.offset), None)));
                    }
                }
            }
        }
        let Some((info, bytes)) = c.array(name).map_err(py_err)? else {
            return Ok(None);
        };
        Ok(Some((
            dtype_descr(info.dtype),
            info.shape,
            None,
            Some(pyo3::types::PyBytes::new(py, &bytes)),
        )))
    }

    /// Schema 3: the bytes of a section (the strings of a names table, which are no array), None
    /// when there is none.
    fn section<'py>(
        &self,
        py: Python<'py>,
        name: &str,
    ) -> PyResult<Option<Bound<'py, pyo3::types::PyBytes>>> {
        with_pw!(&self.inner, p => match p.section(name) {
            None => Ok(None),
            Some(_) => Ok(Some(pyo3::types::PyBytes::new(py, &p.bytes_of(name).map_err(py_err)?))),
        })
    }

    /// Whether the pack holds an array or blob of this logical name.
    fn has(&self, name: &str) -> PyResult<bool> {
        let c = self.inner.container();
        if c.json(name).map_err(py_err)?.is_some() {
            return Ok(true);
        }
        match c {
            AnyContainer::Dir(_) => {
                Ok(c.array(name).map_err(py_err)?.is_some() || c.blob(name).map_err(py_err)?.is_some())
            }
            AnyContainer::File(p) => Ok(p.section(&name.replacen("names/", "search/", 1)).is_some()),
            AnyContainer::Remote(p) => Ok(p.section(&name.replacen("names/", "search/", 1)).is_some()),
        }
    }

    /// Schema 3: every section as (name, dtype code, codec code, shape, raw bytes, stored bytes,
    /// frames).
    fn sections(&self) -> PyResult<Vec<SectionRow>> {
        with_pw!(&self.inner, p => Ok(p
            .sections()
            .iter()
            .map(|s| (s.name.clone(), s.ty.code(), s.codec.code(), s.shape.clone(), s.raw_length, s.stored_length, s.frames.len()))
            .collect()))
    }

    /// Schema 3: the manifest as stored (JSON text; `json("pack.json")` gives the schema-2 view).
    #[getter]
    fn manifest(&self) -> PyResult<String> {
        with_pw!(&self.inner, p => Ok(p.manifest().to_string()))
    }

    /// Schema 3: what opening reads (header, directory, manifest), in bytes.
    #[getter]
    fn head_bytes(&self) -> PyResult<u64> {
        with_pw!(&self.inner, p => Ok(p.head_bytes()))
    }

    /// Schema 3: the directory's SHA-256 (hex).
    #[getter]
    fn dir_sha256(&self) -> PyResult<String> {
        with_pw!(&self.inner, p => Ok(p.dir_sha256().iter().map(|b| format!("{b:02x}")).collect()))
    }

    /// Schema 3: whether it is the inflated form (every section raw).
    #[getter]
    fn inflated(&self) -> PyResult<bool> {
        with_pw!(&self.inner, p => Ok(p.inflated()))
    }

    /// Schema 3: the stored bytes of the index sections (what a range reader prefetches).
    #[getter]
    fn index_bytes(&self) -> PyResult<u64> {
        with_pw!(&self.inner, p => Ok(p.index_bytes()))
    }

    /// Schema 3: write the inflated form to `out` (a new file), recording `published_sha256`;
    /// returns its size. With `prebuilt`, add the prebuilt indexes the pack lacks, as the store
    /// does when it installs a pack inflated (docs/pack-format.md, "Per-feature indexes").
    #[pyo3(signature = (out, published_sha256=None, prebuilt=false))]
    fn inflate(
        &self,
        py: Python<'_>,
        out: PathBuf,
        published_sha256: Option<String>,
        prebuilt: bool,
    ) -> PyResult<u64> {
        let extra = if prebuilt {
            pw_of(&self.inner)?;
            py.detach(|| {
                placewise_pack::prebuilt::sections(&self.inner, placewise_pack::prebuilt::Which::MISSING)
            })
            .map_err(py_err)?
        } else {
            Vec::new()
        };
        let file = std::fs::File::create_new(&out)
            .map_err(|e| PyOSError::new_err(format!("{}: {e}", out.display())))?;
        let mut w = std::io::BufWriter::new(file);
        let n = py.detach(|| {
            with_pw!(&self.inner, p => Ok::<_, PyErr>(p.inflate_with(published_sha256.as_deref(), extra, &mut w).map_err(py_err)?))
        })?;
        use std::io::Write;
        w.flush().map_err(|e| PyOSError::new_err(e.to_string()))?;
        w.into_inner()
            .map_err(|e| PyOSError::new_err(e.to_string()))?
            .sync_all()
            .map_err(|e| PyOSError::new_err(e.to_string()))?;
        Ok(n)
    }

    /// A range reader's counts: (requests, bytes fetched, frames decoded, frame-cache bytes).
    fn read_stats(&self) -> PyResult<(u64, u64, u64, usize)> {
        match self.inner.container() {
            AnyContainer::Remote(p) => {
                let (req, bytes) = p.source().fetcher().counts();
                Ok((req, bytes, p.stats().frames_decoded, p.frame_cache_bytes()))
            }
            AnyContainer::File(p) => Ok((0, 0, p.stats().frames_decoded, p.frame_cache_bytes())),
            AnyContainer::Dir(_) => Ok((0, 0, 0, 0)),
        }
    }

    /// Range reads: fetch the index sections in one request when they are at most `limit` bytes.
    #[pyo3(signature = (limit=512 << 10))]
    fn prefetch_index(&self, py: Python<'_>, limit: u64) -> PyResult<bool> {
        py.detach(|| with_pw!(&self.inner, p => p.prefetch_index(limit).map_err(py_err)))
    }

    /// Range reads: the first feature of polygon layer `layer` containing (lat, lon), or -1.
    fn first_match(&self, py: Python<'_>, layer: &str, lat: f64, lon: f64) -> PyResult<i64> {
        py.detach(|| with_pw!(&self.inner, p => p.first_match(layer, lat, lon).map(|r| r.map_or(-1, |r| r as i64)).map_err(py_err)))
    }

    /// Range reads: the k nearest points of point layer `layer`: [(row, km)].
    #[pyo3(signature = (layer, lat, lon, k=1, max_km=None))]
    fn nearest_points(
        &self,
        py: Python<'_>,
        layer: &str,
        lat: f64,
        lon: f64,
        k: usize,
        max_km: Option<f64>,
    ) -> PyResult<Vec<(usize, f64)>> {
        py.detach(|| {
            with_pw!(&self.inner, p => p
            .nearest_points(layer, lat, lon, k, max_km)
            .map(|v| v.into_iter().map(|f| (f.index, f.km)).collect())
            .map_err(py_err))
        })
    }

    /// Range reads: row `row` of layer `layer`, every field, as JSON text (an object).
    fn values(&self, py: Python<'_>, layer: &str, row: usize) -> PyResult<String> {
        py.detach(|| {
            with_pw!(&self.inner, p => p.values(layer, row).map(|v| {
            serde_json::Value::Object(v.into_iter().collect()).to_string()
        }).map_err(py_err))
        })
    }

    /// Row `row`'s stable feature id, None when the layer has none (schema 3).
    fn fid(&self, layer: &str, row: usize) -> PyResult<Option<u64>> {
        with_pw!(&self.inner, p => p.fid(layer, row).map_err(py_err))
    }

    /// The row whose fid is `fid`, None when there is none (schema 3).
    fn row_of_fid(&self, layer: &str, fid: u64) -> PyResult<Option<usize>> {
        with_pw!(&self.inner, p => p.row_of_fid(layer, fid).map_err(py_err))
    }

    #[getter]
    fn name(&self) -> &str {
        &self.inner.manifest().name
    }

    #[getter]
    fn version(&self) -> &str {
        &self.inner.manifest().version
    }

    #[getter]
    fn schema(&self) -> u32 {
        self.inner.manifest().schema
    }

    /// Re-hash every file pack.json lists; PackIntegrityError names the first bad one.
    fn verify(&self, py: Python<'_>) -> PyResult<()> {
        py.detach(|| self.inner.verify()).map_err(py_err)
    }

    /// The polygon layer called `name` (its geometry and grid checked once, here).
    fn polygon_layer(&self, py: Python<'_>, name: String) -> PyResult<PolygonLayer> {
        py.detach(|| self.inner.polygon_layer(&name).map(|_| ()))
            .map_err(py_err)?;
        Ok(PolygonLayer {
            pack: Arc::clone(&self.inner),
            name,
        })
    }

    /// Row `row`'s id in layer `layer` (derived from its template, or stored).
    fn id(&self, layer: &str, row: usize) -> PyResult<String> {
        self.inner.layer(layer).and_then(|l| l.id(row)).map_err(py_err)
    }

    /// Every id of layer `layer`, in row order.
    fn ids(&self, py: Python<'_>, layer: &str) -> PyResult<Vec<String>> {
        py.detach(|| self.inner.layer(layer).and_then(|l| l.ids()))
            .map_err(py_err)
    }

    /// How many strings layer `layer`'s string table holds (string 0 is "").
    fn string_count(&self, layer: &str) -> PyResult<usize> {
        let layer = self.inner.layer(layer).map_err(py_err)?;
        Ok(layer.strings().map_err(py_err)?.len())
    }

    /// String `k` of layer `layer`'s string table, read from the mapped file.
    fn string(&self, layer: &str, k: usize) -> PyResult<String> {
        let layer = self.inner.layer(layer).map_err(py_err)?;
        let table = layer.strings().map_err(py_err)?;
        table.get(k).map(String::from).map_err(py_err)
    }

    /// Strings `ks` of layer `layer`'s string table, in that order.
    fn strings(&self, layer: &str, ks: PyReadonlyArray1<'_, i64>) -> PyResult<Vec<String>> {
        let layer = self.inner.layer(layer).map_err(py_err)?;
        let table = layer.strings().map_err(py_err)?;
        values(&ks)
            .iter()
            .map(|&k| {
                let k = usize::try_from(k).map_err(|_| PyIndexError::new_err(format!("string {k}")))?;
                table.get(k).map(String::from).map_err(py_err)
            })
            .collect()
    }
}

/// Which feature of a polygon layer contains a point: exact integer even-odd on the stored e7
/// coordinates, the query point rounded to e7 first.
#[pyclass(frozen, module = "placewise._core")]
pub struct PolygonLayer {
    pack: Arc<DirPack>,
    name: String,
}

impl PolygonLayer {
    fn with<T: Send>(
        &self,
        py: Python<'_>,
        f: impl FnOnce(&placewise_pack::PolygonLayer<'_>) -> T + Send,
    ) -> PyResult<T> {
        py.detach(|| self.pack.polygon_layer(&self.name).map(|l| f(&l)))
            .map_err(py_err)
    }
}

#[pymethods]
impl PolygonLayer {
    /// Index of the first feature containing each point, or -1. `use_inside`: answer cells the
    /// grid marks as wholly inside a feature without geometry.
    #[pyo3(signature = (lat, lon, use_inside = true))]
    fn query<'py>(
        &self,
        py: Python<'py>,
        lat: PyReadonlyArray1<'py, f64>,
        lon: PyReadonlyArray1<'py, f64>,
        use_inside: bool,
    ) -> PyResult<Bound<'py, PyArray1<i64>>> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let out = self.with(py, |l| l.query(&lat, &lon, use_inside))?;
        Ok(PyArray1::from_vec(py, out))
    }

    /// Every feature containing one point, ascending.
    fn query_all(&self, py: Python<'_>, lat: f64, lon: f64) -> PyResult<Vec<i64>> {
        self.with(py, |l| l.query_all(lat, lon))
    }

    /// Every feature containing each point: (point, feature), sorted by point then feature.
    #[allow(clippy::type_complexity)]
    fn query_every<'py>(
        &self,
        py: Python<'py>,
        lat: PyReadonlyArray1<'py, f64>,
        lon: PyReadonlyArray1<'py, f64>,
    ) -> PyResult<(Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<i64>>)> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let (p, f) = self.with(py, |l| l.query_every(&lat, &lon))?;
        Ok((PyArray1::from_vec(py, p), PyArray1::from_vec(py, f)))
    }

    /// Whether each point lies in the feature given for it (-1: in none).
    fn contains<'py>(
        &self,
        py: Python<'py>,
        lat: PyReadonlyArray1<'py, f64>,
        lon: PyReadonlyArray1<'py, f64>,
        features: PyReadonlyArray1<'py, i64>,
    ) -> PyResult<Bound<'py, PyArray1<bool>>> {
        let (lat, lon, features) = (values(&lat), values(&lon), values(&features));
        same_length(lat.len(), lon.len())?;
        same_length(lat.len(), features.len())?;
        let out = self
            .with(py, |l| l.contains(&lat, &lon, &features))?
            .map_err(py_err)?;
        Ok(PyArray1::from_vec(py, out))
    }

    /// Distance (km) from each point to the borders of the feature given for it (0..count).
    fn nearest_edge_km<'py>(
        &self,
        py: Python<'py>,
        lat: PyReadonlyArray1<'py, f64>,
        lon: PyReadonlyArray1<'py, f64>,
        features: PyReadonlyArray1<'py, i64>,
    ) -> PyResult<Bound<'py, PyArray1<f64>>> {
        let (lat, lon, features) = (values(&lat), values(&lon), values(&features));
        same_length(lat.len(), lon.len())?;
        same_length(lat.len(), features.len())?;
        let out = self
            .with(py, |l| l.nearest_edge_km(&lat, &lon, &features))?
            .map_err(py_err)?;
        Ok(PyArray1::from_vec(py, out))
    }

    /// Every feature whose borders come within radius_km of each point: (point, feature, km),
    /// sorted by point then feature.
    #[allow(clippy::type_complexity)]
    fn near_boundary<'py>(
        &self,
        py: Python<'py>,
        lat: PyReadonlyArray1<'py, f64>,
        lon: PyReadonlyArray1<'py, f64>,
        radius_km: f64,
    ) -> PyResult<(
        Bound<'py, PyArray1<i64>>,
        Bound<'py, PyArray1<i64>>,
        Bound<'py, PyArray1<f64>>,
    )> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let (p, f, km) = self.with(py, |l| l.near_boundary(&lat, &lon, radius_km))?;
        Ok((
            PyArray1::from_vec(py, p),
            PyArray1::from_vec(py, f),
            PyArray1::from_vec(py, km),
        ))
    }

    /// (feature, km, lat, lon) of the nearest border to each point, ties to the lower feature;
    /// (-1, inf, nan, nan) where none is within max_km.
    #[allow(clippy::type_complexity)]
    #[pyo3(signature = (lat, lon, max_km = None))]
    fn nearest_boundary<'py>(
        &self,
        py: Python<'py>,
        lat: PyReadonlyArray1<'py, f64>,
        lon: PyReadonlyArray1<'py, f64>,
        max_km: Option<f64>,
    ) -> PyResult<(
        Bound<'py, PyArray1<i64>>,
        Bound<'py, PyArray1<f64>>,
        Bound<'py, PyArray1<f64>>,
        Bound<'py, PyArray1<f64>>,
    )> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let out = self.with(py, |l| l.nearest_boundary(&lat, &lon, max_km))?;
        Ok((
            PyArray1::from_vec(py, out.feature),
            PyArray1::from_vec(py, out.km),
            PyArray1::from_vec(py, out.lat),
            PyArray1::from_vec(py, out.lon),
        ))
    }
}
