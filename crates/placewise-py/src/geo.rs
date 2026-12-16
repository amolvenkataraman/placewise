//! Distances, bearings and point search (`placewise_pack::sphere`, `placewise_pack::PointIndex`):
//! the same bits on every platform. Functions take equal-length 1-D float64 arrays (Python
//! broadcasts and reshapes).

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_pack::sphere;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::pack::{same_length, values};

type F64s<'py> = PyReadonlyArray1<'py, f64>;

fn pairwise<'py>(
    py: Python<'py>,
    [lat1, lon1, lat2, lon2]: [F64s<'py>; 4],
    f: impl Fn(f64, f64, f64, f64) -> f64 + Send + Sync,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let (lat1, lon1, lat2, lon2) = (values(&lat1), values(&lon1), values(&lat2), values(&lon2));
    for n in [lon1.len(), lat2.len(), lon2.len()] {
        same_length(lat1.len(), n)?;
    }
    let out = py.detach(|| {
        (0..lat1.len())
            .map(|i| f(lat1[i], lon1[i], lat2[i], lon2[i]))
            .collect::<Vec<f64>>()
    });
    Ok(PyArray1::from_vec(py, out))
}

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
    pairwise(py, [lat1, lon1, lat2, lon2], move |a, b, c, d| {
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
    pairwise(py, [lat1, lon1, lat2, lon2], sphere::geodesic_km)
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
    pairwise(py, [lat1, lon1, lat2, lon2], sphere::initial_bearing)
}

/// (lat, lon) reached along a great circle from each point.
#[allow(clippy::type_complexity)]
#[pyfunction]
fn destination<'py>(
    py: Python<'py>,
    lat: F64s<'py>,
    lon: F64s<'py>,
    bearing: F64s<'py>,
    km: F64s<'py>,
    radius_km: f64,
) -> PyResult<(Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<f64>>)> {
    let (lat, lon, bearing, km) = (values(&lat), values(&lon), values(&bearing), values(&km));
    for n in [lon.len(), bearing.len(), km.len()] {
        same_length(lat.len(), n)?;
    }
    let (out_lat, out_lon): (Vec<f64>, Vec<f64>) = py.detach(|| {
        (0..lat.len())
            .map(|i| sphere::destination(lat[i], lon[i], bearing[i], km[i], radius_km))
            .unzip()
    });
    Ok((PyArray1::from_vec(py, out_lat), PyArray1::from_vec(py, out_lon)))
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
    m.add_function(wrap_pyfunction!(haversine, m)?)?;
    m.add_function(wrap_pyfunction!(haversine_km, m)?)?;
    m.add_function(wrap_pyfunction!(geodesic, m)?)?;
    m.add_function(wrap_pyfunction!(initial_bearing, m)?)?;
    m.add_function(wrap_pyfunction!(destination, m)?)?;
    m.add_class::<PointIndex>()?;
    Ok(())
}
