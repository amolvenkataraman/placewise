//! Areas as JSON gives them.

use placewise_engine::area::Area;
use serde_json::Value;

use crate::error::Error;

const FORMS: &str = "an area is a [south, west, north, east] box, a GeoJSON Polygon or MultiPolygon \
                     (or a Feature of one), or a polygon: a ring of [lon, lat], a list of rings, or a \
                     list of polygons";

/// An area as JSON gives it: `[south, west, north, east]`; a GeoJSON Polygon or MultiPolygon (a
/// geometry, or a Feature holding one); or such a geometry's coordinates alone, where one ring
/// may stand for a polygon.
pub fn area_of_json(v: &Value) -> Result<Area, Error> {
    if let Some([s, w, n, e]) = v.as_array().map(Vec::as_slice)
        && [s, w, n, e].iter().all(|x| is_number(x))
    {
        return Ok(Area::rect(number(s), number(w), number(n), number(e))?);
    }
    let polygons = if v.is_object() {
        let geometry = if v["type"] == "Feature" { &v["geometry"] } else { v };
        let coords = &geometry["coordinates"];
        match geometry["type"].as_str() {
            Some("Polygon") => vec![polygon(coords)?],
            Some("MultiPolygon") => each(coords, polygon)?,
            _ => return Err(FORMS.into()),
        }
    } else {
        match depth(v) {
            2 => vec![vec![ring(v)?]],
            3 => vec![polygon(v)?],
            4 => each(v, polygon)?,
            _ => return Err(FORMS.into()),
        }
    };
    Ok(Area::polygons(&polygons)?)
}

/// Numbers, and null: how JSON writes one that is not finite, which no area takes.
fn is_number(v: &Value) -> bool {
    v.is_number() || v.is_null()
}

fn number(v: &Value) -> f64 {
    v.as_f64().unwrap_or(f64::NAN)
}

/// How many arrays deep the first value lies.
fn depth(v: &Value) -> usize {
    v.as_array().map_or(0, |a| 1 + a.first().map_or(0, depth))
}

fn each<T>(v: &Value, read: impl Fn(&Value) -> Result<T, Error>) -> Result<Vec<T>, Error> {
    v.as_array().ok_or(FORMS)?.iter().map(read).collect()
}

fn polygon(v: &Value) -> Result<Vec<Vec<(f64, f64)>>, Error> {
    each(v, ring)
}

fn ring(v: &Value) -> Result<Vec<(f64, f64)>, Error> {
    each(v, |p| match p.as_array().map(Vec::as_slice) {
        Some([x, y, ..]) => Ok((number(x), number(y))),
        _ => Err("a vertex is [lon, lat]".into()),
    })
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn every_form_of_a_polygon_is_the_same_area() {
        let ring = json!([[0, 0], [2, 0], [2, 1], [0, 0]]);
        let want = area_of_json(&json!({"type": "Polygon", "coordinates": [ring]})).unwrap();
        for v in [
            json!({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}),
            json!({"type": "MultiPolygon", "coordinates": [[ring]]}),
            ring.clone(),
            json!([ring]),
            json!([[ring]]),
        ] {
            assert_eq!(area_of_json(&v).as_ref(), Ok(&want), "{v}");
        }
    }

    #[test]
    fn a_box_is_four_finite_numbers() {
        assert_eq!(
            area_of_json(&json!([0, 1, 2, 3])).ok(),
            Area::rect(0.0, 1.0, 2.0, 3.0).ok()
        );
        assert!(area_of_json(&json!([0, null, 2, 3])).is_err());
    }

    #[test]
    fn anything_else_is_refused() {
        for v in [
            json!(null),
            json!([]),
            json!([1, 2, 3]),
            json!("Toronto"),
            json!({"type": "Point", "coordinates": [0, 0]}),
            json!([[[[[0, 0]]]]]),
            json!([[0], [1], [2]]),
        ] {
            assert!(area_of_json(&v).is_err(), "{v}");
        }
    }
}
