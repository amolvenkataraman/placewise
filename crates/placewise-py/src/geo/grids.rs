//! UTM, UPS and MGRS (geocoordinates' grids). A zone is 1 to 60, or 0 for UPS. A point a grid can't
//! hold is a ValueError that names it: there is no NaN to answer with for a zone or a reference.

use geocoordinates::Coordinate;
use geocoordinates::grids::{ExtendedUtm, Mgrs, MgrsPrecision, Ups, Utm, UtmHemisphere};
use numpy::{PyArray1, PyReadonlyArray1};
use placewise_pack::sphere;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use super::{Array, F64s, columns};
use crate::pack::{same_length, values};

type Zones<'py> = PyReadonlyArray1<'py, i64>;

/// The zone asked for where the standard rule picks it.
const STANDARD: i64 = -1;

pub(super) fn bad(e: impl std::fmt::Display) -> PyErr {
    PyValueError::new_err(e.to_string())
}

/// A point, or why there is none.
pub(super) fn point(lat: f64, lon: f64) -> Result<Coordinate, String> {
    sphere::wgs84(lat, lon).ok_or_else(|| format!("not a point on Earth: lat={lat}, lon={lon}"))
}

/// A point as the grids take it. 180 is the place -180 is, so it is in zone 1 too, as GeographicLib
/// has it (geocoordinates puts it in zone 60).
fn on_grid(lat: f64, lon: f64) -> Result<Coordinate, String> {
    point(lat, if lon == 180.0 { -180.0 } else { lon })
}

/// (zone, easting, northing) of a point in `zone`.
fn project(lat: f64, lon: f64, zone: i64) -> Result<(i64, f64, f64), String> {
    let p = on_grid(lat, lon)?;
    let text = |e: geocoordinates::Error| e.to_string();
    if zone == 0 {
        let g = Ups::try_from_coordinate(p).map_err(text)?;
        return Ok((0, g.easting_m(), g.northing_m()));
    }
    if zone == STANDARD {
        let g = Utm::try_from_coordinate(p).map_err(text)?;
        return Ok((i64::from(g.zone()), g.easting_m(), g.northing_m()));
    }
    let forced = u8::try_from(zone).unwrap_or(u8::MAX);
    let g = ExtendedUtm::try_from_coordinate(p, forced)
        .map_err(|e| format!("zone {zone} reaches 30 degrees from its central meridian: {e}"))?;
    Ok((zone, g.easting_m(), g.northing_m()))
}

/// (zones, eastings, northings) of points: in the zones given, 0 for UPS, -1 for the point's own
/// UTM zone.
#[pyfunction]
fn to_grid<'py>(
    py: Python<'py>,
    zone: Zones<'py>,
    lat: F64s<'py>,
    lon: F64s<'py>,
) -> PyResult<(Bound<'py, PyArray1<i64>>, Array<'py>, Array<'py>)> {
    let given = [lat, lon];
    let [lat, lon] = columns(&given)?;
    let zone = values(&zone);
    same_length(lat.len(), zone.len())?;
    let rows: Vec<_> = py
        .detach(|| {
            (0..lat.len())
                .map(|i| project(lat[i], lon[i], zone[i]))
                .collect::<Result<_, String>>()
        })
        .map_err(bad)?;
    Ok((
        PyArray1::from_iter(py, rows.iter().map(|r| r.0)),
        PyArray1::from_iter(py, rows.iter().map(|r| r.1)),
        PyArray1::from_iter(py, rows.iter().map(|r| r.2)),
    ))
}

/// (lats, lons) of grid positions, in the northern hemisphere where `north`.
#[pyfunction]
fn from_grid<'py>(
    py: Python<'py>,
    zone: Zones<'py>,
    north: PyReadonlyArray1<'py, bool>,
    easting: F64s<'py>,
    northing: F64s<'py>,
) -> PyResult<(Array<'py>, Array<'py>)> {
    let given = [easting, northing];
    let [easting, northing] = columns(&given)?;
    let (zone, north) = (values(&zone), values(&north));
    same_length(easting.len(), zone.len())?;
    same_length(easting.len(), north.len())?;
    let decode = |i: usize| {
        let (e, n) = (easting[i], northing[i]);
        let hemisphere = if north[i] {
            UtmHemisphere::North
        } else {
            UtmHemisphere::South
        };
        let p = if zone[i] == 0 {
            Ups::new(hemisphere, e, n)?.to_coordinate()
        } else {
            let zone = u8::try_from(zone[i]).unwrap_or(u8::MAX);
            ExtendedUtm::new(zone, hemisphere, e, n)?.to_coordinate()
        };
        Ok((p.lat(), p.lon()))
    };
    let (lat, lon): (Vec<f64>, Vec<f64>) = py
        .detach(|| {
            (0..easting.len())
                .map(decode)
                .collect::<geocoordinates::Result<Vec<_>>>()
        })
        .map_err(bad)?
        .into_iter()
        .unzip();
    Ok((PyArray1::from_vec(py, lat), PyArray1::from_vec(py, lon)))
}

/// The MGRS references of points, with `digits` (0 to 5) digits per axis.
#[pyfunction]
fn to_mgrs(py: Python<'_>, lat: F64s<'_>, lon: F64s<'_>, digits: u8) -> PyResult<Vec<String>> {
    let precision = match digits {
        0 => MgrsPrecision::Km100,
        1 => MgrsPrecision::Km10,
        2 => MgrsPrecision::Km1,
        3 => MgrsPrecision::M100,
        4 => MgrsPrecision::M10,
        5 => MgrsPrecision::M1,
        _ => return Err(bad("precision must be an integer from 0 (100 km) to 5 (1 m)")),
    };
    let given = [lat, lon];
    let [lat, lon] = columns(&given)?;
    py.detach(|| {
        (0..lat.len())
            .map(|i| {
                let m = Mgrs::try_from_coordinate(on_grid(lat[i], lon[i])?, precision)
                    .map_err(|e| e.to_string())?;
                // written without the zone's leading zero, as placewise always has
                Ok(m.as_str().trim_start_matches('0').to_owned())
            })
            .collect::<Result<_, String>>()
    })
    .map_err(bad)
}

/// (lat, lon) of an MGRS reference: its square's centre, or its south-west corner.
#[pyfunction]
fn from_mgrs(text: &str, centre: bool) -> PyResult<(f64, f64)> {
    let m = Mgrs::parse(text).map_err(bad)?;
    let p = if centre {
        *m.to_coordinate().value()
    } else {
        m.south_west()
    };
    Ok((p.lat(), p.lon()))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(to_grid, m)?)?;
    m.add_function(wrap_pyfunction!(from_grid, m)?)?;
    m.add_function(wrap_pyfunction!(to_mgrs, m)?)?;
    m.add_function(wrap_pyfunction!(from_mgrs, m)?)?;
    Ok(())
}
