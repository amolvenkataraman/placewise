//! Geohashes, Plus Codes, web-map tiles and quadkeys (geocoordinates'). What no cell can be made of
//! or read from is a ValueError that says why.

use geocoordinates::Crs;
use geocoordinates::grids::{Geohash, PlusCode, ShortPlusCode};
use geocoordinates::map::Tile;
use numpy::PyArray1;
use pyo3::prelude::*;

use super::grids::{bad, point};
use super::{F64s, columns};

/// The codes of points, one `encode` at a time.
fn encoded(
    py: Python<'_>,
    given: [F64s<'_>; 2],
    encode: impl Fn(f64, f64) -> Result<String, String> + Send + Sync,
) -> PyResult<Vec<String>> {
    let [lat, lon] = columns(&given)?;
    py.detach(|| {
        (0..lat.len())
            .map(|i| encode(lat[i], lon[i]))
            .collect::<Result<_, _>>()
    })
    .map_err(bad)
}

/// A code's length as geocoordinates takes it: one it can't hold is one it refuses.
fn length(n: i64) -> u8 {
    u8::try_from(n).unwrap_or(0)
}

#[pyfunction]
fn geohash_encode(py: Python<'_>, lat: F64s<'_>, lon: F64s<'_>, precision: i64) -> PyResult<Vec<String>> {
    encoded(py, [lat, lon], |lat, lon| {
        Geohash::encode(point(lat, lon)?, length(precision))
            .map(String::from)
            .map_err(|_| format!("geohash precision must be 1 to 12, not {precision}"))
    })
}

/// (lat, lon, lat_error, lon_error): the cell's centre and its half-sizes in degrees.
#[pyfunction]
fn geohash_decode(code: &str) -> PyResult<(f64, f64, f64, f64)> {
    let b = Geohash::parse(code).map_err(bad)?.bounds();
    let (dlat, dlon) = ((b.north() - b.south()) / 2.0, (b.east() - b.west()) / 2.0);
    Ok((b.south() + dlat, b.west() + dlon, dlat, dlon))
}

/// A point as the Plus Code specification takes it: latitude is clipped to the globe, and a
/// longitude brought into range keeps the decimals it was written with (its code is the cell of
/// that decimal, and -192.97 + 360 is not quite 167.03).
fn clipped(lat: f64, lon: f64) -> Result<geocoordinates::Coordinate, String> {
    let p = point(lat.clamp(-90.0, 90.0), lon)?;
    if p.lon() == lon {
        return Ok(p);
    }
    let decimals = lon.to_string().split_once('.').map_or(0, |(_, d)| d.len());
    let written = format!("{:.decimals$}", p.lon());
    point(p.lat(), written.parse().unwrap_or(p.lon()))
}

#[pyfunction]
fn plus_encode(py: Python<'_>, lat: F64s<'_>, lon: F64s<'_>, digits: i64) -> PyResult<Vec<String>> {
    encoded(py, [lat, lon], |lat, lon| {
        PlusCode::encode(clipped(lat, lon)?, length(digits.min(15)))
            .map(String::from)
            .map_err(|_| format!("invalid plus code length {digits}: use 2, 4, 6, 8, or 10 and above"))
    })
}

/// (south, west, north, east) of a full code's cell.
#[pyfunction]
fn plus_decode(code: &str) -> PyResult<(f64, f64, f64, f64)> {
    let b = PlusCode::parse(code).map_err(bad)?.bounds();
    Ok((b.south(), b.west(), b.north(), b.east()))
}

/// Whether a code is full (true) or short (false); None for neither.
#[pyfunction]
fn plus_is_full(code: &str) -> Option<bool> {
    if PlusCode::parse(code).is_ok() {
        return Some(true);
    }
    ShortPlusCode::parse(code).is_ok().then_some(false)
}

/// The shortest form of a full code near a reference, None where none recovers to it.
#[pyfunction]
fn plus_shorten(code: &str, lat: f64, lon: f64) -> PyResult<Option<String>> {
    let reference = clipped(lat, lon).map_err(bad)?;
    let short = PlusCode::parse(code).map_err(bad)?.shorten(reference);
    Ok(short.map_err(bad)?.map(String::from))
}

/// The full code nearest a reference that ends in `code`.
#[pyfunction]
fn plus_recover(code: &str, lat: f64, lon: f64) -> PyResult<String> {
    if let Ok(full) = PlusCode::parse(code) {
        return Ok(full.into());
    }
    let reference = clipped(lat, lon).map_err(bad)?;
    let short = ShortPlusCode::parse(code).map_err(bad)?;
    Ok(short.recover_nearest(reference).map_err(bad)?.into())
}

fn the_tile(x: i64, y: i64, zoom: i64) -> PyResult<Tile> {
    let given = || {
        let (x, y) = (u32::try_from(x).ok()?, u32::try_from(y).ok()?);
        Tile::new(u8::try_from(zoom).ok()?, x, y).ok()
    };
    given().ok_or_else(|| {
        bad(format!(
            "no tile {zoom}/{x}/{y}: zooms are 0 to 30, each 2^zoom tiles across"
        ))
    })
}

type Columns<'py> = Bound<'py, PyArray1<i64>>;

/// The (x, y) of the tiles holding points.
#[pyfunction]
fn tile<'py>(
    py: Python<'py>,
    lat: F64s<'py>,
    lon: F64s<'py>,
    zoom: i64,
) -> PyResult<(Columns<'py>, Columns<'py>)> {
    let z = the_tile(0, 0, zoom)?.z();
    let given = [lat, lon];
    let [lat, lon] = columns(&given)?;
    let mut xy = (Vec::with_capacity(lat.len()), Vec::with_capacity(lat.len()));
    for i in 0..lat.len() {
        let t = Tile::from_coordinate(point(lat[i], lon[i]).map_err(bad)?, z).map_err(bad)?;
        xy.0.push(i64::from(t.x()));
        xy.1.push(i64::from(t.y()));
    }
    Ok((PyArray1::from_vec(py, xy.0), PyArray1::from_vec(py, xy.1)))
}

/// (south, west, north, east) of a tile.
#[pyfunction]
fn tile_bounds(x: i64, y: i64, zoom: i64) -> PyResult<(f64, f64, f64, f64)> {
    let b = the_tile(x, y, zoom)?.bounds(Crs::Wgs84);
    Ok((b.south(), b.west(), b.north(), b.east()))
}

#[pyfunction]
fn quadkey(x: i64, y: i64, zoom: i64) -> PyResult<String> {
    Ok(the_tile(x, y, zoom)?.quadkey())
}

/// (x, y, zoom) of a quadkey.
#[pyfunction]
fn from_quadkey(key: &str) -> PyResult<(u32, u32, u8)> {
    let t = Tile::from_quadkey(key).map_err(bad)?;
    Ok((t.x(), t.y(), t.z()))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(geohash_encode, m)?)?;
    m.add_function(wrap_pyfunction!(geohash_decode, m)?)?;
    m.add_function(wrap_pyfunction!(plus_encode, m)?)?;
    m.add_function(wrap_pyfunction!(plus_decode, m)?)?;
    m.add_function(wrap_pyfunction!(plus_is_full, m)?)?;
    m.add_function(wrap_pyfunction!(plus_shorten, m)?)?;
    m.add_function(wrap_pyfunction!(plus_recover, m)?)?;
    m.add_function(wrap_pyfunction!(tile, m)?)?;
    m.add_function(wrap_pyfunction!(tile_bounds, m)?)?;
    m.add_function(wrap_pyfunction!(quadkey, m)?)?;
    m.add_function(wrap_pyfunction!(from_quadkey, m)?)?;
    Ok(())
}
