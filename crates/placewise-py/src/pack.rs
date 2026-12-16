//! `placewise._core.Pack` and `PolygonLayer`: packs read by `placewise-pack`, NumPy arrays in
//! and out, the GIL released while a query runs.

use std::borrow::Cow;
use std::path::PathBuf;
use std::sync::Arc;

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_pack::{DirContainer, Error};
use pyo3::create_exception;
use pyo3::exceptions::{PyIndexError, PyKeyError, PyOSError, PyValueError};
use pyo3::prelude::*;

use crate::files::DirFiles;

pub(crate) type DirPack = placewise_pack::Pack<DirContainer<DirFiles>>;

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

/// A pack directory (schema 1 or 2), memory-mapped.
#[pyclass(frozen, module = "placewise._core")]
pub struct Pack {
    pub(crate) inner: Arc<DirPack>,
}

#[pymethods]
impl Pack {
    #[new]
    fn new(py: Python<'_>, path: PathBuf) -> PyResult<Self> {
        let inner = py.detach(|| DirContainer::open(DirFiles::new(path)).and_then(DirPack::open));
        Ok(Self {
            inner: Arc::new(inner.map_err(py_err)?),
        })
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
