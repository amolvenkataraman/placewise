//! The override rules engine (`placewise_engine::overrides`) for `placewise.overrides`: rules
//! arrive as the Python model's `to_dict()`, answers as `Result.to_dict()`, GeoJSON areas as the
//! polygons Python read from their files.

use std::sync::Arc;

use placewise_engine::overrides::area::Outline;
use placewise_engine::overrides::index::circle_boxes;
use placewise_engine::overrides::rules::{Layer, Rule};
use placewise_engine::overrides::{Applied, Entry, Overrides as Core, Shapes, Unreadable, index};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PyString, PyTuple};
use serde_json::{Map, Number, Value};

pyo3::create_exception!(
    _core,
    OverrideAreaError,
    PyValueError,
    "A GeoJSON area couldn't be read."
);

/// A Python value (dict, list, tuple, str, int, float, bool, None) as JSON.
pub fn to_json(obj: &Bound<'_, PyAny>) -> PyResult<Value> {
    if obj.is_none() {
        return Ok(Value::Null);
    }
    if let Ok(b) = obj.cast::<PyBool>() {
        return Ok(Value::Bool(b.is_true()));
    }
    if obj.is_instance_of::<PyInt>() {
        if let Ok(i) = obj.extract::<i64>() {
            return Ok(Value::Number(i.into()));
        }
        return Ok(Value::from(obj.extract::<f64>()?));
    }
    if let Ok(f) = obj.cast::<PyFloat>() {
        let x = f.value();
        return Number::from_f64(x)
            .map(Value::Number)
            .ok_or_else(|| PyValueError::new_err(format!("{x} has no JSON form")));
    }
    if let Ok(s) = obj.cast::<PyString>() {
        return Ok(Value::String(s.to_str()?.to_string()));
    }
    if let Ok(d) = obj.cast::<PyDict>() {
        let mut m = Map::new();
        for (k, v) in d.iter() {
            m.insert(k.str()?.to_str()?.to_string(), to_json(&v)?);
        }
        return Ok(Value::Object(m));
    }
    if obj.is_instance_of::<PyList>() || obj.is_instance_of::<PyTuple>() {
        return obj
            .try_iter()?
            .map(|v| to_json(&v?))
            .collect::<PyResult<Vec<_>>>()
            .map(Value::Array);
    }
    // enums and other str-like values: their value, else their text
    if let Ok(v) = obj.getattr("value") {
        return to_json(&v);
    }
    Ok(Value::String(obj.str()?.to_str()?.to_string()))
}

/// JSON as Python values.
pub fn to_py<'py>(py: Python<'py>, v: &Value) -> PyResult<Bound<'py, PyAny>> {
    Ok(match v {
        Value::Null => py.None().into_bound(py),
        Value::Bool(b) => PyBool::new(py, *b).to_owned().into_any(),
        Value::Number(n) => match n.as_i64() {
            Some(i) => i.into_pyobject(py)?.into_any(),
            None => n.as_f64().unwrap_or(f64::NAN).into_pyobject(py)?.into_any(),
        },
        Value::String(s) => PyString::new(py, s).into_any(),
        Value::Array(a) => {
            PyList::new(py, a.iter().map(|x| to_py(py, x)).collect::<PyResult<Vec<_>>>()?)?.into_any()
        }
        Value::Object(m) => {
            let d = PyDict::new(py);
            for (k, x) in m {
                d.set_item(k, to_py(py, x)?)?;
            }
            d.into_any()
        }
    })
}

type Rings = Vec<Vec<Vec<(f64, f64)>>>;

/// (layer, rule type, the rule's `to_dict()`, origin, base directory).
type EntryArg<'py> = (String, String, Bound<'py, PyAny>, Option<String>, Option<String>);

fn outlines(found: Result<Rings, String>) -> Result<Arc<Vec<Outline>>, String> {
    let rings = found?;
    rings
        .into_iter()
        .map(Outline::new)
        .collect::<Result<Vec<_>, _>>()
        .map(Arc::new)
}

fn err(e: impl std::fmt::Display) -> PyErr {
    PyValueError::new_err(e.to_string())
}

fn unreadable(e: Unreadable) -> PyErr {
    OverrideAreaError::new_err((e.path, e.base_dir, e.message))
}

/// The override rules, in the order they apply.
#[pyclass(module = "placewise._core", frozen)]
pub struct Overrides {
    inner: std::sync::RwLock<Core>,
}

impl Overrides {
    pub(crate) fn read(&self) -> std::sync::RwLockReadGuard<'_, Core> {
        self.inner
            .read()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }
}

fn result_tuple<'py>(py: Python<'py>, a: Applied) -> PyResult<Bound<'py, PyTuple>> {
    PyTuple::new(
        py,
        [
            to_py(py, &a.result)?,
            a.names_changed.into_pyobject(py)?.into_any(),
            PyBool::new(py, a.label_set).to_owned().into_any(),
        ],
    )
}

#[pymethods]
impl Overrides {
    /// `entries`: (layer, rule type, the rule's `to_dict()`, origin, base directory) in any
    /// order (sorted by layer here, stably); `shapes`: {(base directory, path): outlines as
    /// [[[(lat, lon), ...] ring, ...] outline, ...], or the text of why it couldn't be read}.
    #[new]
    fn new(entries: Vec<EntryArg<'_>>, shapes: Bound<'_, PyDict>) -> PyResult<Self> {
        let mut out = Vec::with_capacity(entries.len());
        for (layer, kind, rule, origin, base_dir) in entries {
            let rule = Rule::parse(&kind, &to_json(&rule)?, true).map_err(err)?;
            out.push(Entry {
                rule,
                layer: Layer::parse(&layer).map_err(err)?,
                origin,
                base_dir,
            });
        }
        let mut s = Shapes::new();
        for (k, v) in shapes.iter() {
            let (base, path): (Option<String>, String) = k.extract()?;
            let found = match v.extract::<String>() {
                Ok(e) => Err(e),
                Err(_) => Ok(v.extract::<Rings>()?),
            };
            s.insert((base, path), outlines(found));
        }
        Ok(Self {
            inner: std::sync::RwLock::new(Core::new(out, s)),
        })
    }

    /// The repo layer the core embeds (`placewise_engine::overrides::repo`, written from the
    /// package's repo directory by `python -m placewise.tools.repo_layer`).
    #[staticmethod]
    fn repo() -> Self {
        Self {
            inner: std::sync::RwLock::new(placewise_engine::overrides::repo::overrides()),
        }
    }

    /// The answer (`Result.to_dict()`) with every rule applied: (dict, origin of the last rule
    /// that changed a name or None, whether a label rule set the label). `every`: run every rule,
    /// not only those the index picks (for tests). OverrideAreaError(path, base dir, message)
    /// for a GeoJSON area that couldn't be read.
    #[pyo3(signature = (result, lat, lon, every = false))]
    fn apply<'py>(
        &self,
        py: Python<'py>,
        result: &Bound<'py, PyAny>,
        lat: f64,
        lon: f64,
        every: bool,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let value = to_json(result)?;
        let core = self.read();
        let applied = if every {
            core.apply_every(&value, lat, lon)
        } else {
            core.apply(&value, lat, lon)
        };
        result_tuple(py, applied.map_err(unreadable)?)
    }

    /// An area lookup's answer (`Result.to_dict()`, its straddling fields cleared) with every
    /// rule applied over the area given the
    /// fields that `straddles` and the `distances` ranges: (dict, origin of the last rule that
    /// changed a name or None, whether a label rule set the label, straddles, distances)
    /// (docs/area-lookup.md, "Override rules").
    fn apply_area<'py>(
        &self,
        py: Python<'py>,
        result: &Bound<'py, PyAny>,
        area: PyRef<'py, crate::area::Area>,
        straddles: Vec<String>,
        distances: std::collections::BTreeMap<String, (f64, f64)>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let value_json = to_json(result)?;
        let area = area.inner.clone();
        let distances = distances.into_iter().map(|(k, (a, b))| (k, [a, b])).collect();
        let core = self.read();
        let limits = placewise_pack::probe::Limits::default();
        let found = py
            .detach(|| core.apply_area(&value_json, &area.parts, &limits, &straddles, &distances))
            .map_err(unreadable)?;
        let d = PyDict::new(py);
        for (k, [a, b]) in &found.distances {
            d.set_item(k, (*a, *b))?;
        }
        let head = result_tuple(py, found.applied)?;
        let mut items: Vec<Bound<'py, PyAny>> = head.iter().collect();
        items.push(PyTuple::new(py, &found.straddles)?.into_any());
        items.push(d.into_any());
        PyTuple::new(py, items)
    }

    /// Give a GeoJSON area's polygons (or why they can't be read) after the engine was made.
    fn set_shapes(&self, base_dir: Option<String>, path: String, shapes: Bound<'_, PyAny>) -> PyResult<()> {
        let found = match shapes.extract::<String>() {
            Ok(e) => Err(e),
            Err(_) => Ok(shapes.extract::<Rings>()?),
        };
        let mut core = self
            .inner
            .write()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        core.set_shapes(base_dir, path, outlines(found));
        Ok(())
    }

    /// Whether any rule other than an alias could change an answer.
    fn changes_answers(&self) -> bool {
        self.read().changes_answers()
    }

    /// Merged tune knobs {knob: value} for a place (its `to_dict()`).
    fn place_tuning<'py>(&self, py: Python<'py>, place: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyDict>> {
        let d = PyDict::new(py);
        for (k, v, _) in self.read().place_knobs(&to_json(place)?) {
            d.set_item(k, to_py(py, &v)?)?;
        }
        Ok(d)
    }

    /// Merged tune knobs {knob: value} of the rules aimed exactly at an id or a kind.
    #[pyo3(signature = (id = None, kind = None))]
    fn tuning<'py>(
        &self,
        py: Python<'py>,
        id: Option<&str>,
        kind: Option<&str>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let d = PyDict::new(py);
        for (k, v) in self.read().tuning(id, kind) {
            d.set_item(k, to_py(py, &v)?)?;
        }
        Ok(d)
    }

    /// Place ids a name means by override, highest precedence first.
    #[pyo3(signature = (text, country = None, near = None))]
    fn resolve_name(&self, text: &str, country: Option<&str>, near: Option<(f64, f64)>) -> Vec<String> {
        self.read().resolve_name(text, country, near)
    }

    /// Ids hidden by a hide rule or removed by a region rule, sorted.
    fn hidden_ids(&self) -> Vec<String> {
        self.read().hidden_ids().into_iter().collect()
    }

    /// Every rule in the order it applies: [{"layer", "type", "origin", "rule"}].
    fn explain<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyAny>>> {
        self.read().explain().iter().map(|r| to_py(py, r)).collect()
    }

    fn __len__(&self) -> usize {
        self.read().entries().len()
    }
}

/// Boxes holding every point within `km` of (lat, lon), or None for "anywhere".
#[pyfunction]
fn override_circle_boxes(lat: f64, lon: f64, km: f64) -> Option<Vec<(f64, f64, f64, f64)>> {
    circle_boxes(lat, lon, km).map(|b| b.into_iter().map(|[s, w, n, e]| (s, w, n, e)).collect())
}

/// Ids of the places a rule (type, `to_dict()`) may put into an answer, sorted.
#[pyfunction]
#[pyo3(signature = (kind, rule, origin = None))]
fn override_introduced_ids(
    kind: &str,
    rule: &Bound<'_, PyAny>,
    origin: Option<&str>,
) -> PyResult<Vec<String>> {
    let rule = Rule::parse(kind, &to_json(rule)?, true).map_err(err)?;
    Ok(index::introduced_ids(&rule, origin).into_iter().collect())
}

/// A rule (type, `to_dict()`) with every id the packs' tables of retired ids retire replaced by its
/// successor (`placewise_engine::overrides::retired`): (its `to_dict()` without the origin, [(the
/// retired id, its successor or None, the table's note)]).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn override_redirected<'py>(
    py: Python<'py>,
    kind: &str,
    rule: &Bound<'py, PyAny>,
    packs: Vec<PyRef<'py, crate::pack::Pack>>,
) -> PyResult<(Bound<'py, PyAny>, Vec<(String, Option<String>, String)>)> {
    let mut rule = Rule::parse(kind, &to_json(rule)?, true).map_err(err)?;
    let tables = packs
        .iter()
        .filter_map(|p| p.inner.retired().transpose())
        .collect::<Result<Vec<_>, _>>()
        .map_err(crate::pack::py_err)?;
    let found = rule.redirect(&|id| placewise_pack::retired::resolve(tables.iter().map(|t| &**t), id));
    let found = found.into_iter().map(|r| (r.from, r.to, r.note)).collect();
    Ok((to_py(py, &rule.to_json())?, found))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Overrides>()?;
    m.add("OverrideAreaError", m.py().get_type::<OverrideAreaError>())?;
    m.add_function(wrap_pyfunction!(override_circle_boxes, m)?)?;
    m.add_function(wrap_pyfunction!(override_introduced_ids, m)?)?;
    m.add_function(wrap_pyfunction!(override_redirected, m)?)?;
    Ok(())
}
