//! Areas as Python gives them: read once, by the rule every client has (crates/placewise, area.rs).

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString};
use serde_json::{Map, Value};

/// A Feature's geometry's coordinates: 2 dicts, then polygons, rings, vertices and numbers. A list
/// that holds itself ends here.
const DEEPEST: usize = 6;

/// An area as `Geocoder.lookup_area_many` takes one: a (south, west, north, east) box, GeoJSON,
/// or a polygon's rings of (lon, lat); a ValueError for anything else.
#[pyclass(frozen, module = "placewise._core")]
pub struct Area {
    pub inner: placewise_engine::area::Area,
}

#[pymethods]
impl Area {
    #[new]
    fn new(area: &Bound<'_, PyAny>) -> PyResult<Self> {
        let inner =
            placewise::area_of_json(&json_of(area, 0)?).map_err(|e| PyValueError::new_err(e.to_string()))?;
        Ok(Self { inner })
    }

    /// The (lat, lon) corners and centre of the box around each part, for the packs to fetch.
    fn around(&self) -> Vec<(f64, f64)> {
        let degrees = |v: f64| v / 1e7;
        let mut out = Vec::with_capacity(5 * self.inner.parts.len());
        for part in &self.inner.parts {
            let [s, w, n, e] = part.bbox.map(|v| degrees(f64::from(v)));
            out.extend([(s, w), (s, e), (n, w), (n, e), ((s + n) / 2.0, (w + e) / 2.0)]);
        }
        out
    }
}

/// A geometry as JSON: numbers (NumPy's too; one that is not finite is null), text, and sequences
/// of them; of a dict, the members a geometry is read from. `depth`: how deep `v` lies.
fn json_of(v: &Bound<'_, PyAny>, depth: usize) -> PyResult<Value> {
    if depth > DEEPEST {
        return Err(PyValueError::new_err("an area is nested too deeply"));
    }
    if let Ok(d) = v.cast::<PyDict>() {
        let mut out = Map::new();
        for key in ["type", "geometry", "coordinates"] {
            if let Some(x) = d.get_item(key)?.filter(|x| !x.is_none()) {
                out.insert(key.into(), json_of(&x, depth + 1)?);
            }
        }
        return Ok(Value::Object(out));
    }
    if let Ok(s) = v.cast::<PyString>() {
        return Ok(Value::String(s.to_str()?.into()));
    }
    if let Ok(items) = v.try_iter() {
        return items.map(|x| json_of(&x?, depth + 1)).collect();
    }
    let number = v.extract::<f64>().map_err(|_| {
        let text = v.repr().map_or_else(|_| "that".into(), |r| r.to_string());
        PyValueError::new_err(format!("an area is made of numbers, not {text}"))
    })?;
    Ok(Value::from(number))
}
