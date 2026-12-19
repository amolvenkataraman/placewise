//! `placewise._core` resolver functions: `placewise-store`'s pack resolver (#21) under
//! `placewise.store.resolve`. JSON in and out, as npm's `resolvePacks` takes it, so the two can't
//! disagree on a shape; refusals raise `placewise.store.resolve.errors` exceptions.

use placewise_store::resolver::{Preferences, ResolveError, code_overlap, resolve_json, tag_matches};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use serde_json::Value;

fn parse(text: &str, what: &str) -> PyResult<Value> {
    serde_json::from_str(text).map_err(|e| PyValueError::new_err(format!("{what}: {e}")))
}

/// A resolver refusal as `ResolveError` or `MixedVersionError`.
pub(crate) fn py_err(py: Python<'_>, e: &ResolveError) -> PyErr {
    let class = if e.mixed_version {
        "MixedVersionError"
    } else {
        "ResolveError"
    };
    py.import("placewise.store.resolve.errors")
        .and_then(|m| m.getattr(class))
        .and_then(|c| c.call1((e.message.clone(),)))
        .map_or_else(|err| err, PyErr::from_value)
}

/// The resolution of `index` (index-v3.json) for `preferences`, with `installed` (`{name:
/// version}`), all as JSON text; the resolution as JSON text.
#[pyfunction]
fn resolve_packs(
    py: Python<'_>,
    index: &str,
    preferences: &str,
    installed: &str,
    allow_replace: bool,
) -> PyResult<String> {
    let (index, prefs, installed) = (
        parse(index, "index")?,
        parse(preferences, "preferences")?,
        parse(installed, "installed")?,
    );
    resolve_json(&index, &prefs, &installed, allow_replace)
        .map(|v| v.to_string())
        .map_err(|e| py_err(py, &e))
}

/// `preferences` (JSON text) validated and in canonical order, as JSON text.
#[pyfunction]
fn resolve_preferences(py: Python<'_>, preferences: &str) -> PyResult<String> {
    Preferences::from_json(&parse(preferences, "preferences")?)
        .map(|p| p.to_json().to_string())
        .map_err(|e| py_err(py, &e))
}

/// `Index::resolve` for `StoreIndex.resolve`: the store's cached index-v3.json.
pub fn resolve_index(
    py: Python<'_>,
    index: &placewise_store::Index,
    preferences: &str,
    installed: &str,
    allow_replace: bool,
) -> PyResult<String> {
    let prefs = Preferences::from_json(&parse(preferences, "preferences")?).map_err(|e| py_err(py, &e))?;
    let installed: std::collections::BTreeMap<String, String> =
        serde_json::from_str(installed).map_err(|e| PyValueError::new_err(format!("installed: {e}")))?;
    index
        .resolve(&prefs, &installed, allow_replace)
        .map(|r| r.to_json().to_string())
        .map_err(|e| py_err(py, &e))
}

/// Whether two region codes overlap (equal, or one a subdivision of the other).
#[pyfunction]
fn resolve_code_overlap(a: &str, b: &str) -> bool {
    code_overlap(a, b)
}

/// Whether a pack's language tag `have` answers a request for `want`.
#[pyfunction]
fn resolve_tag_matches(have: &str, want: &str) -> bool {
    tag_matches(have, want)
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(resolve_packs, m)?)?;
    m.add_function(wrap_pyfunction!(resolve_preferences, m)?)?;
    m.add_function(wrap_pyfunction!(resolve_code_overlap, m)?)?;
    m.add_function(wrap_pyfunction!(resolve_tag_matches, m)?)?;
    Ok(())
}
