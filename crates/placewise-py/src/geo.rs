//! Distances, bearings and point search (`placewise_pack::sphere`, `placewise_pack::PointIndex`):
//! the same bits on every platform. Functions take equal-length 1-D float64 arrays (Python
//! broadcasts and reshapes).

use std::borrow::Cow;

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_pack::sphere;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::pack::{same_length, values};

mod cells;
mod frames;
mod grids;

type F64s<'py> = PyReadonlyArray1<'py, f64>;
type Array<'py> = Bound<'py, PyArray1<f64>>;

/// Great-circle km on a sphere of radius_km (haversine; NaN for an invalid point).
#[pyfunction]
fn haversine<'py>(
    py: Python<'py>,
    lat1: F64s<'py>,
    lon1: F64s<'py>,
    lat2: F64s<'py>,
    lon2: F64s<'py>,
    radius_km: f64,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let k = radius_km / sphere::MEAN_RADIUS_KM;
    let exact = radius_km == sphere::MEAN_RADIUS_KM;
    each(py, [lat1, lon1, lat2, lon2], move |[a, b, c, d]| {
        let km = sphere::haversine_km(a, b, c, d);
        if exact { km } else { km * k }
    })
}

/// Great-circle km on the mean sphere between two points, for scalars.
#[pyfunction]
fn haversine_km(lat1: f64, lon1: f64, lat2: f64, lon2: f64) -> f64 {
    sphere::haversine_km(lat1, lon1, lat2, lon2)
}

/// km on the WGS 84 ellipsoid (Karney's geodesic; NaN for an invalid point).
#[pyfunction]
fn geodesic<'py>(
    py: Python<'py>,
    lat1: F64s<'py>,
    lon1: F64s<'py>,
    lat2: F64s<'py>,
    lon2: F64s<'py>,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    each(py, [lat1, lon1, lat2, lon2], |[a, b, c, d]| {
        sphere::geodesic_km(a, b, c, d)
    })
}

/// Initial great-circle bearing, degrees [0, 360).
#[pyfunction]
fn initial_bearing<'py>(
    py: Python<'py>,
    lat1: F64s<'py>,
    lon1: F64s<'py>,
    lat2: F64s<'py>,
    lon2: F64s<'py>,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    each(py, [lat1, lon1, lat2, lon2], |[a, b, c, d]| {
        sphere::initial_bearing(a, b, c, d)
    })
}

/// The columns of a function over points: equal-length 1-D arrays.
fn columns<'a, const N: usize>(given: &'a [F64s<'_>; N]) -> PyResult<[Cow<'a, [f64]>; N]> {
    let out = given.each_ref().map(values);
    for c in &out[1..] {
        same_length(out[0].len(), c.len())?;
    }
    Ok(out)
}

/// f(row) -> one column.
fn each<'py, const N: usize>(
    py: Python<'py>,
    given: [F64s<'py>; N],
    f: impl Fn([f64; N]) -> f64 + Send + Sync,
) -> PyResult<Array<'py>> {
    let c = columns(&given)?;
    let out = py.detach(|| (0..c[0].len()).map(|i| f(c.each_ref().map(|c| c[i]))).collect());
    Ok(PyArray1::from_vec(py, out))
}

/// f(row) -> two columns.
fn each_pair<'py, const N: usize>(
    py: Python<'py>,
    given: [F64s<'py>; N],
    f: impl Fn([f64; N]) -> (f64, f64) + Send + Sync,
) -> PyResult<(Array<'py>, Array<'py>)> {
    let c = columns(&given)?;
    let (a, b): (Vec<f64>, Vec<f64>) =
        py.detach(|| (0..c[0].len()).map(|i| f(c.each_ref().map(|c| c[i]))).unzip());
    Ok((PyArray1::from_vec(py, a), PyArray1::from_vec(py, b)))
}

/// f(row) -> three columns.
#[allow(clippy::type_complexity)]
fn each_three<'py, const N: usize>(
    py: Python<'py>,
    given: [F64s<'py>; N],
    f: impl Fn([f64; N]) -> (f64, f64, f64) + Send + Sync,
) -> PyResult<(Array<'py>, Array<'py>, Array<'py>)> {
    let c = columns(&given)?;
    let rows: Vec<_> = py.detach(|| (0..c[0].len()).map(|i| f(c.each_ref().map(|c| c[i]))).collect());
    Ok((
        PyArray1::from_iter(py, rows.iter().map(|r| r.0)),
        PyArray1::from_iter(py, rows.iter().map(|r| r.1)),
        PyArray1::from_iter(py, rows.iter().map(|r| r.2)),
    ))
}

/// (lat, lon) reached along a great circle from each point.
#[pyfunction]
fn destination<'py>(
    py: Python<'py>,
    lat: F64s<'py>,
    lon: F64s<'py>,
    bearing: F64s<'py>,
    km: F64s<'py>,
    radius_km: f64,
) -> PyResult<(Array<'py>, Array<'py>)> {
    each_pair(py, [lat, lon, bearing, km], |[lat, lon, bearing, km]| {
        sphere::destination(lat, lon, bearing, km, radius_km)
    })
}

/// (lat, lon) at a fraction of the way along the great circle from point 1 to point 2.
#[pyfunction]
fn along<'py>(
    py: Python<'py>,
    lat1: F64s<'py>,
    lon1: F64s<'py>,
    lat2: F64s<'py>,
    lon2: F64s<'py>,
    fraction: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>)> {
    each_pair(py, [lat1, lon1, lat2, lon2, fraction], |[a, b, c, d, f]| {
        sphere::along(a, b, c, d, f)
    })
}

/// Signed km from point 3 to the great circle through points 1 and 2 (right positive).
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn cross_track<'py>(
    py: Python<'py>,
    lat1: F64s<'py>,
    lon1: F64s<'py>,
    lat2: F64s<'py>,
    lon2: F64s<'py>,
    lat3: F64s<'py>,
    lon3: F64s<'py>,
    radius_km: f64,
) -> PyResult<Array<'py>> {
    each(py, [lat1, lon1, lat2, lon2, lat3, lon3], |p| {
        sphere::cross_track(p, radius_km)
    })
}

/// Signed km from point 1 along the great circle through points 1 and 2 to its closest point to
/// point 3.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn along_track<'py>(
    py: Python<'py>,
    lat1: F64s<'py>,
    lon1: F64s<'py>,
    lat2: F64s<'py>,
    lon2: F64s<'py>,
    lat3: F64s<'py>,
    lon3: F64s<'py>,
    radius_km: f64,
) -> PyResult<Array<'py>> {
    each(py, [lat1, lon1, lat2, lon2, lat3, lon3], |p| {
        sphere::along_track(p, radius_km)
    })
}

/// Flat-earth km on a sphere of radius_km.
#[pyfunction]
fn equirectangular<'py>(
    py: Python<'py>,
    lat1: F64s<'py>,
    lon1: F64s<'py>,
    lat2: F64s<'py>,
    lon2: F64s<'py>,
    radius_km: f64,
) -> PyResult<Array<'py>> {
    each(py, [lat1, lon1, lat2, lon2], |[a, b, c, d]| {
        sphere::equirectangular(a, b, c, d, radius_km)
    })
}

/// Exact k-nearest and radius search over fixed points, haversine km.
#[pyclass(frozen)]
pub struct PointIndex {
    index: placewise_pack::PointIndex<'static>,
}

#[pymethods]
impl PointIndex {
    #[new]
    fn new(py: Python<'_>, lat: F64s<'_>, lon: F64s<'_>) -> PyResult<Self> {
        let (lat, lon) = (values(&lat).into_owned(), values(&lon).into_owned());
        let index = py
            .detach(|| placewise_pack::PointIndex::new(lat, lon))
            .map_err(PyValueError::new_err)?;
        Ok(Self { index })
    }

    fn __len__(&self) -> usize {
        self.index.len()
    }

    /// (indexes, km), each (points, k) flattened: the k nearest within max_km, nearest first,
    /// ties to the lower index; -1 and inf past the last found.
    #[pyo3(signature = (lat, lon, k = 1, max_km = None))]
    #[allow(clippy::type_complexity)]
    fn nearest<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        k: usize,
        max_km: Option<f64>,
    ) -> PyResult<(Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<f64>>)> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        if k == 0 {
            return Err(PyValueError::new_err("k must be at least 1"));
        }
        let (idx, km) = py.detach(|| {
            let mut idx = vec![-1i64; lat.len() * k];
            let mut km = vec![f64::INFINITY; lat.len() * k];
            for i in 0..lat.len() {
                for (j, found) in self.index.nearest(lat[i], lon[i], k, max_km).iter().enumerate() {
                    idx[i * k + j] = found.index as i64;
                    km[i * k + j] = found.km;
                }
            }
            (idx, km)
        });
        Ok((PyArray1::from_vec(py, idx), PyArray1::from_vec(py, km)))
    }

    /// (indexes, km) of every point within radius_km of one point, nearest first.
    fn within<'py>(
        &self,
        py: Python<'py>,
        lat: f64,
        lon: f64,
        radius_km: f64,
    ) -> (Bound<'py, PyArray1<i64>>, Bound<'py, PyArray1<f64>>) {
        let found = py.detach(|| self.index.within(lat, lon, radius_km));
        let idx = found.iter().map(|f| f.index as i64).collect();
        let km = found.iter().map(|f| f.km).collect();
        (PyArray1::from_vec(py, idx), PyArray1::from_vec(py, km))
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    cells::register(m)?;
    frames::register(m)?;
    grids::register(m)?;
    m.add_function(wrap_pyfunction!(haversine, m)?)?;
    m.add_function(wrap_pyfunction!(haversine_km, m)?)?;
    m.add_function(wrap_pyfunction!(geodesic, m)?)?;
    m.add_function(wrap_pyfunction!(initial_bearing, m)?)?;
    m.add_function(wrap_pyfunction!(destination, m)?)?;
    m.add_function(wrap_pyfunction!(along, m)?)?;
    m.add_function(wrap_pyfunction!(cross_track, m)?)?;
    m.add_function(wrap_pyfunction!(along_track, m)?)?;
    m.add_function(wrap_pyfunction!(equirectangular, m)?)?;
    m.add_class::<PointIndex>()?;
    Ok(())
}
