//! Areas a rule applies in (`placewise.model.AreaSelector`): a circle (point + km), a box, GeoJSON
//! polygons, a place the answer mentions, or a country; and the polygons themselves
//! (`placewise.model.Outline`, read from GeoJSON as `placewise.io.read_geojson` reads it).

use std::collections::BTreeSet;

use serde_json::{Map, Value, json};

use placewise_pack::sphere::haversine_km;

/// A rule's area: exactly one shape.
#[derive(Debug, Clone, PartialEq)]
pub enum Area {
    /// Within `km` (haversine on the mean sphere) of a point.
    Circle { lat: f64, lon: f64, km: f64 },
    /// (south, west, north, east); west > east crosses the antimeridian.
    BBox([f64; 4]),
    /// A GeoJSON file, as written (relative to the rule file's directory).
    GeoJson(String),
    /// The answer mentions this place id.
    Place(String),
    /// ISO 3166-1 alpha-2, upper case.
    Country(String),
}

/// A polygon, (lat, lon) rings: the outer ring first, then holes; even-odd over all rings.
#[derive(Debug, Clone, PartialEq)]
pub struct Outline {
    pub rings: Vec<Vec<(f64, f64)>>,
    /// (south, west, north, east) of every vertex.
    pub bbox: [f64; 4],
}

impl Outline {
    /// An outline from its rings; an error unless each ring has three distinct corners and every
    /// vertex is a valid latitude and longitude.
    pub fn new(rings: Vec<Vec<(f64, f64)>>) -> Result<Self, String> {
        if rings.is_empty() {
            return Err("an outline needs at least one ring".into());
        }
        let mut bbox = [f64::INFINITY, f64::INFINITY, f64::NEG_INFINITY, f64::NEG_INFINITY];
        for ring in &rings {
            let corners = if ring.len() > 1 && ring[0] == ring[ring.len() - 1] {
                &ring[..ring.len() - 1]
            } else {
                &ring[..]
            };
            let mut distinct: Vec<(u64, u64)> =
                corners.iter().map(|&(a, b)| (a.to_bits(), b.to_bits())).collect();
            distinct.sort_unstable();
            distinct.dedup();
            if distinct.len() < 3 {
                return Err("each ring needs at least three distinct corners".into());
            }
            for &(lat, lon) in ring {
                if !(lat.is_finite() && lon.is_finite() && lat.abs() <= 90.0 && lon.abs() <= 180.0) {
                    return Err(format!("({lat}, {lon}) is not a valid latitude and longitude"));
                }
                bbox = [
                    bbox[0].min(lat),
                    bbox[1].min(lon),
                    bbox[2].max(lat),
                    bbox[3].max(lon),
                ];
            }
        }
        Ok(Self { rings, bbox })
    }

    /// Whether the point lies inside (holes excluded): the box first, then even-odd ray casting
    /// with `placewise.geo.shapes.contains`' arithmetic, so a point lands where Python puts it.
    pub fn contains(&self, lat: f64, lon: f64) -> bool {
        if !bbox_contains(self.bbox, lat, lon) {
            return false;
        }
        let mut inside = false;
        for ring in &self.rings {
            for (k, &(ya, xa)) in ring.iter().enumerate() {
                let (yb, xb) = ring[(k + 1) % ring.len()];
                if ya == yb {
                    continue;
                }
                let crosses = (ya > lat) != (yb > lat);
                let x_cross = xa + (lat - ya) * (xb - xa) / (yb - ya);
                inside ^= crosses && lon < x_cross;
            }
        }
        inside
    }
}

/// Polygons of a GeoJSON file, a feature, a collection or a bare geometry; other geometry types
/// are skipped. An error for something that isn't GeoJSON, or that holds no polygon.
pub fn read_geojson(data: &Value) -> Result<Vec<Outline>, String> {
    let kind = data.get("type").and_then(Value::as_str);
    let items: Vec<&Value> = match kind {
        Some("FeatureCollection") => data
            .get("features")
            .and_then(Value::as_array)
            .map(|a| a.iter().collect())
            .unwrap_or_default(),
        Some("Feature") => vec![data],
        Some("Polygon" | "MultiPolygon" | "GeometryCollection") => {
            return outlines(data).and_then(nonempty);
        }
        _ => {
            return Err(format!(
                "not GeoJSON: type {}",
                kind.map_or("None".into(), |k| format!("'{k}'"))
            ));
        }
    };
    let mut out = Vec::new();
    for item in items {
        if let Some(g) = item.get("geometry").filter(|g| !g.is_null()) {
            out.extend(outlines(g)?);
        }
    }
    nonempty(out)
}

fn nonempty(out: Vec<Outline>) -> Result<Vec<Outline>, String> {
    if out.is_empty() {
        Err("no polygons in this GeoJSON".into())
    } else {
        Ok(out)
    }
}

fn outlines(geometry: &Value) -> Result<Vec<Outline>, String> {
    let coords = || geometry.get("coordinates").and_then(Value::as_array);
    let polygons: Vec<&Value> = match geometry.get("type").and_then(Value::as_str) {
        Some("Polygon") => coords()
            .map(|_| vec![&geometry["coordinates"]])
            .unwrap_or_default(),
        Some("MultiPolygon") => coords().map(|a| a.iter().collect()).unwrap_or_default(),
        Some("GeometryCollection") => {
            let mut out = Vec::new();
            for g in geometry
                .get("geometries")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
            {
                out.extend(outlines(g)?);
            }
            return Ok(out);
        }
        _ => return Ok(Vec::new()),
    };
    let mut out = Vec::new();
    for polygon in polygons {
        let mut rings = Vec::new();
        for ring in polygon.as_array().ok_or("a polygon is a list of rings")? {
            let mut r = Vec::new();
            for pos in ring.as_array().ok_or("a ring is a list of positions")? {
                let lon = pos.get(0).and_then(Value::as_f64);
                let lat = pos.get(1).and_then(Value::as_f64);
                match (lat, lon) {
                    (Some(lat), Some(lon)) => r.push((lat, lon)),
                    _ => return Err(format!("not a position: {pos}")),
                }
            }
            rings.push(r);
        }
        out.push(Outline::new(rings)?);
    }
    Ok(out)
}

/// `placewise.geo.shapes.bbox_contains` for one point: edges included, antimeridian boxes too.
pub fn bbox_contains([south, west, north, east]: [f64; 4], lat: f64, lon: f64) -> bool {
    let in_lon = if west <= east {
        lon >= west && lon <= east
    } else {
        lon >= west || lon <= east
    };
    lat >= south && lat <= north && in_lon
}

/// What an area is tested against besides the point: the answer's country code and the ids it
/// mentions (read only by place areas), and the polygons of a GeoJSON area.
pub struct Probe<'a> {
    pub cc: Option<&'a str>,
    pub place_ids: Option<&'a BTreeSet<String>>,
}

impl Area {
    /// Whether the point lies in the area; `shapes` gives a GeoJSON area's polygons (an error
    /// when they can't be read).
    pub fn matches(
        &self,
        lat: f64,
        lon: f64,
        probe: &Probe<'_>,
        shapes: impl FnOnce(&str) -> Result<std::sync::Arc<Vec<Outline>>, String>,
    ) -> Result<bool, String> {
        Ok(match self {
            Area::Circle { lat: a, lon: b, km } => haversine_km(*a, *b, lat, lon) <= *km,
            Area::BBox(b) => bbox_contains(*b, lat, lon),
            Area::GeoJson(path) => shapes(path)?.iter().any(|o| o.contains(lat, lon)),
            Area::Country(code) => probe.cc.is_some_and(|cc| cc.to_uppercase() == *code),
            Area::Place(id) => probe.place_ids.is_some_and(|ids| ids.contains(id)),
        })
    }

    /// The area as `AreaSelector.to_dict()` writes it.
    pub fn to_json(&self) -> Value {
        match self {
            Area::Circle { lat, lon, km } => json!({"point": {"lat": lat, "lon": lon}, "km": km}),
            Area::BBox([s, w, n, e]) => json!({"bbox": {"south": s, "west": w, "north": n, "east": e}}),
            Area::GeoJson(p) => json!({"geojson": p}),
            Area::Place(p) => json!({"place": p}),
            Area::Country(c) => json!({"country": c}),
        }
    }

    /// An area from its document form, checked as `AreaSelector` checks it.
    pub fn parse(v: &Value) -> Result<Self, String> {
        let m = v.as_object().ok_or("AreaSelector expects a mapping")?;
        unknown(
            m,
            &["point", "km", "bbox", "geojson", "place", "country"],
            "AreaSelector",
        )?;
        let given = |k: &str| m.get(k).is_some_and(|v| !v.is_null());
        let shapes = ["point", "bbox", "geojson", "place", "country"]
            .iter()
            .filter(|k| given(k))
            .count();
        if shapes != 1 {
            return Err("an area is exactly one of: point + km, bbox, geojson, place, country".into());
        }
        let km = if given("km") {
            Some(number(&m["km"], "km")?)
        } else {
            None
        };
        if given("point") != km.is_some() || km.is_some_and(|k| k <= 0.0) {
            return Err("a point area needs a positive km radius (and km needs a point)".into());
        }
        if given("point") {
            let (lat, lon) = point(&m["point"])?;
            return Ok(Area::Circle {
                lat,
                lon,
                km: km.unwrap_or_default(),
            });
        }
        if given("bbox") {
            return Ok(Area::BBox(bbox(&m["bbox"])?));
        }
        if given("geojson") {
            return Ok(Area::GeoJson(text(&m["geojson"], "geojson")?));
        }
        if given("place") {
            return Ok(Area::Place(text(&m["place"], "place")?));
        }
        let raw = match &m["country"] {
            Value::String(s) => s.clone(),
            other => other.to_string(),
        };
        let code = raw.to_uppercase();
        if code.chars().count() != 2 || !code.chars().all(char::is_alphabetic) {
            return Err(format!(
                "area country must be an ISO 3166-1 alpha-2 code, not '{raw}'"
            ));
        }
        Ok(Area::Country(code))
    }
}

/// An error naming the fields `m` has that `known` doesn't list.
pub fn unknown(m: &Map<String, Value>, known: &[&str], what: &str) -> Result<(), String> {
    let mut bad: Vec<&str> = m
        .keys()
        .map(String::as_str)
        .filter(|k| !known.contains(k))
        .collect();
    if bad.is_empty() {
        return Ok(());
    }
    bad.sort_unstable();
    Err(format!("{what}: unknown field(s) {}", bad.join(", ")))
}

/// A number field (not text, not a boolean).
pub fn number(v: &Value, name: &str) -> Result<f64, String> {
    v.as_f64()
        .ok_or_else(|| format!("{name}: expected a number, got {v}"))
}

/// A text field.
pub fn text(v: &Value, name: &str) -> Result<String, String> {
    v.as_str()
        .map(str::to_string)
        .ok_or_else(|| format!("{name}: expected text, got {v}"))
}

/// A `{"lat", "lon"}` point, validated.
pub fn point(v: &Value) -> Result<(f64, f64), String> {
    let m = v.as_object().ok_or("Point expects a mapping")?;
    unknown(m, &["lat", "lon"], "Point")?;
    let lat = number(m.get("lat").unwrap_or(&Value::Null), "lat")?;
    let lon = number(m.get("lon").unwrap_or(&Value::Null), "lon")?;
    if lat.is_nan() || lat.abs() > 90.0 {
        return Err(format!("latitude {lat} is outside [-90, 90]"));
    }
    if lon.is_nan() || lon.abs() > 180.0 {
        return Err(format!("longitude {lon} is outside [-180, 180]"));
    }
    Ok((lat, lon))
}

fn bbox(v: &Value) -> Result<[f64; 4], String> {
    let m = v.as_object().ok_or("BBox expects a mapping")?;
    unknown(m, &["south", "west", "north", "east"], "BBox")?;
    let mut out = [0.0; 4];
    for (k, name) in ["south", "west", "north", "east"].iter().enumerate() {
        out[k] = number(m.get(*name).unwrap_or(&Value::Null), name)?;
    }
    let [s, w, n, e] = out;
    let ok = |x: f64, limit: f64| x.abs() <= limit;
    if !(ok(s, 90.0) && ok(n, 90.0) && ok(w, 180.0) && ok(e, 180.0)) {
        return Err(format!(
            "bbox ({s}, {w}, {n}, {e}) is outside the valid latitudes and longitudes"
        ));
    }
    if s > n {
        return Err(format!("bbox south ({s}) is north of its north ({n})"));
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn areas_parse_and_match() {
        let probe = Probe {
            cc: Some("ca"),
            place_ids: None,
        };
        let none = |_: &str| Err::<std::sync::Arc<Vec<Outline>>, _>("no file".to_string());
        let a = Area::parse(&json!({"country": "ca"})).unwrap();
        assert_eq!(a, Area::Country("CA".into()));
        assert!(a.matches(0.0, 0.0, &probe, none).unwrap());
        let wrap =
            Area::parse(&json!({"bbox": {"south": -1, "west": 179, "north": 1, "east": -179}})).unwrap();
        assert!(wrap.matches(0.0, -179.5, &probe, none).unwrap());
        assert!(!wrap.matches(0.0, 0.0, &probe, none).unwrap());
        let c = Area::parse(&json!({"point": {"lat": 43.6, "lon": -79.4}, "km": 1})).unwrap();
        assert!(c.matches(43.6, -79.4, &probe, none).unwrap());
        assert!(Area::parse(&json!({"point": {"lat": 0, "lon": 0}})).is_err());
        assert!(Area::parse(&json!({"country": "CAN"})).is_err());
        assert!(Area::parse(&json!({"place": "x", "country": "CA"})).is_err());
        assert!(Area::GeoJson("x".into()).matches(0.0, 0.0, &probe, none).is_err());
    }

    #[test]
    fn polygons_are_even_odd() {
        let square = |d: f64| vec![[-d, -d], [d, -d], [d, d], [-d, d], [-d, -d]];
        let g = json!({"type": "Polygon", "coordinates": [square(2.0), square(1.0)]});
        let o = read_geojson(&g).unwrap();
        assert!(o[0].contains(1.5, 1.5));
        assert!(!o[0].contains(0.0, 0.0));
        assert!(!o[0].contains(3.0, 0.0));
        assert!(read_geojson(&json!({"type": "Point", "coordinates": [0, 0]})).is_err());
        let fc = json!({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": g}]});
        assert_eq!(read_geojson(&fc).unwrap().len(), 1);
    }
}
