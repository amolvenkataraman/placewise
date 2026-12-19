//! ECEF, local east-north-up frames and Web Mercator (geocoordinates'). A point that is nowhere, or
//! off the projection, answers NaN, as a distance does.

use geocoordinates::geodesy::{Ecef, Enu};
use geocoordinates::map::WebMercator;
use geocoordinates::{Coordinate, Crs, Height};
use placewise_pack::sphere;
use pyo3::prelude::*;

use super::{Array, F64s, each_pair, each_three};

type Three = (f64, f64, f64);
const NOWHERE: Three = (f64::NAN, f64::NAN, f64::NAN);

/// A point at a height above the ellipsoid.
fn place(lat: f64, lon: f64, h: f64) -> Option<Coordinate> {
    sphere::wgs84(lat, lon)?.with_height(Height::Ellipsoidal(h)).ok()
}

fn ecef(p: Coordinate) -> Option<Ecef> {
    Ecef::try_from_coordinate(p).ok()
}

fn xyz(e: Ecef) -> Three {
    (e.x_m(), e.y_m(), e.z_m())
}

/// The point at an ECEF position.
fn at([x, y, z]: [f64; 3]) -> Option<Coordinate> {
    Ecef::new(x, y, z).ok()?.try_to_coordinate(Crs::Wgs84).ok()
}

/// ECEF (x, y, z) of points, in metres.
#[pyfunction]
fn to_ecef<'py>(
    py: Python<'py>,
    lat: F64s<'py>,
    lon: F64s<'py>,
    h: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>, Array<'py>)> {
    each_three(py, [lat, lon, h], |[lat, lon, h]| {
        place(lat, lon, h).and_then(ecef).map_or(NOWHERE, xyz)
    })
}

/// (lat, lon, height) of ECEF positions.
#[pyfunction]
fn from_ecef<'py>(
    py: Python<'py>,
    x: F64s<'py>,
    y: F64s<'py>,
    z: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>, Array<'py>)> {
    each_three(py, [x, y, z], |given| {
        at(given).map_or(NOWHERE, |p| {
            let h = match p.height() {
                Some(Height::Ellipsoidal(h)) => h,
                _ => f64::NAN,
            };
            (p.lat(), p.lon(), h)
        })
    })
}

/// (east, north, up) of ECEF positions, from an observer.
#[pyfunction]
fn ecef_to_enu<'py>(
    py: Python<'py>,
    x: F64s<'py>,
    y: F64s<'py>,
    z: F64s<'py>,
    lat0: F64s<'py>,
    lon0: F64s<'py>,
    h0: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>, Array<'py>)> {
    each_three(py, [x, y, z, lat0, lon0, h0], |[x, y, z, lat0, lon0, h0]| {
        let enu = || Enu::try_from_coordinate(at([x, y, z])?, place(lat0, lon0, h0)?).ok();
        enu().map_or(NOWHERE, |e| (e.east_m(), e.north_m(), e.up_m()))
    })
}

/// ECEF (x, y, z) of (east, north, up) from an observer.
#[pyfunction]
fn enu_to_ecef<'py>(
    py: Python<'py>,
    east: F64s<'py>,
    north: F64s<'py>,
    up: F64s<'py>,
    lat0: F64s<'py>,
    lon0: F64s<'py>,
    h0: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>, Array<'py>)> {
    each_three(
        py,
        [east, north, up, lat0, lon0, h0],
        |[e, n, u, lat0, lon0, h0]| {
            let target = || {
                let enu = Enu::new(e, n, u).ok()?;
                ecef(enu.try_to_coordinate(place(lat0, lon0, h0)?).ok()?)
            };
            target().map_or(NOWHERE, xyz)
        },
    )
}

/// (azimuth, elevation, range) of the second points seen from the first.
#[pyfunction]
fn aer<'py>(
    py: Python<'py>,
    lat0: F64s<'py>,
    lon0: F64s<'py>,
    h0: F64s<'py>,
    lat: F64s<'py>,
    lon: F64s<'py>,
    h: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>, Array<'py>)> {
    each_three(
        py,
        [lat0, lon0, h0, lat, lon, h],
        |[lat0, lon0, h0, lat, lon, h]| {
            let enu = || Enu::try_from_coordinate(place(lat, lon, h)?, place(lat0, lon0, h0)?).ok();
            enu().map_or(NOWHERE, |e| {
                let a = e.to_aer();
                (a.azimuth_deg(), a.elevation_deg(), a.range().meters())
            })
        },
    )
}

/// EPSG:3857 (x, y) of points, in metres.
#[pyfunction]
fn to_web_mercator<'py>(
    py: Python<'py>,
    lat: F64s<'py>,
    lon: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>)> {
    each_pair(py, [lat, lon], |[lat, lon]| {
        sphere::wgs84(lat, lon).map_or((f64::NAN, f64::NAN), |p| {
            let m = WebMercator::from_coordinate(p);
            (m.x_m(), m.y_m())
        })
    })
}

/// The map's edge, pi * a: 20037508.342789244.
const EDGE_M: f64 = std::f64::consts::PI * 6_378_137.0;

/// A map coordinate, on the edge when a rounding beyond it (software writes the edge as
/// ...89244 and as ...89248).
fn on_map(m: f64) -> f64 {
    if (EDGE_M..EDGE_M + 1e-6).contains(&m.abs()) {
        EDGE_M.copysign(m)
    } else {
        m
    }
}

/// (lat, lon) of EPSG:3857 metres.
#[pyfunction]
fn from_web_mercator<'py>(py: Python<'py>, x: F64s<'py>, y: F64s<'py>) -> PyResult<(Array<'py>, Array<'py>)> {
    each_pair(py, [x, y], |[x, y]| {
        WebMercator::new(on_map(x), on_map(y), Crs::Wgs84).map_or((f64::NAN, f64::NAN), |m| {
            let p = m.to_coordinate();
            (p.lat(), p.lon())
        })
    })
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(to_ecef, m)?)?;
    m.add_function(wrap_pyfunction!(from_ecef, m)?)?;
    m.add_function(wrap_pyfunction!(ecef_to_enu, m)?)?;
    m.add_function(wrap_pyfunction!(enu_to_ecef, m)?)?;
    m.add_function(wrap_pyfunction!(aer, m)?)?;
    m.add_function(wrap_pyfunction!(to_web_mercator, m)?)?;
    m.add_function(wrap_pyfunction!(from_web_mercator, m)?)?;
    Ok(())
}
