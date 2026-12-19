//! Areas as JSON gives them.

use placewise_engine::area::Area;
use serde_json::Value;

use crate::session::Failure;

/// An area as JSON gives it: `[south, west, north, east]`, or a GeoJSON Polygon or MultiPolygon
/// (a geometry, or a Feature holding one).
pub fn area_of_json(v: &Value) -> Result<Area, Failure> {
    if let Some(b) = v
        .as_array()
        .filter(|a| a.len() == 4 && a.iter().all(Value::is_number))
    {
        let f = |k: usize| b[k].as_f64().unwrap_or(f64::NAN);
        return Area::rect(f(0), f(1), f(2), f(3));
    }
    let geometry = if v["type"] == "Feature" { &v["geometry"] } else { v };
    let ring = |r: &Value| -> Result<Vec<(f64, f64)>, Failure> {
        r.as_array()
            .ok_or("a ring is an array of [lon, lat]")?
            .iter()
            .map(|p| match p.as_array().map(Vec::as_slice) {
                Some([x, y, ..]) => Ok((x.as_f64().unwrap_or(f64::NAN), y.as_f64().unwrap_or(f64::NAN))),
                _ => Err("a vertex is [lon, lat]".to_string()),
            })
            .collect()
    };
    let polygon = |p: &Value| -> Result<Vec<Vec<(f64, f64)>>, Failure> {
        p.as_array()
            .ok_or("a polygon is an array of rings")?
            .iter()
            .map(ring)
            .collect()
    };
    let coords = &geometry["coordinates"];
    let polygons = match geometry["type"].as_str() {
        Some("Polygon") => vec![polygon(coords)?],
        Some("MultiPolygon") => coords
            .as_array()
            .ok_or("a MultiPolygon's coordinates are an array of polygons")?
            .iter()
            .map(polygon)
            .collect::<Result<_, _>>()?,
        _ => return Err("an area is [south, west, north, east] or a GeoJSON Polygon or MultiPolygon".into()),
    };
    Area::polygons(&polygons)
}
