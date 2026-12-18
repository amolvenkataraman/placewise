//! Places made by the engine (crates/placewise-engine, results/makers.rs), as plain tuples for
//! `placewise.engine._layers` to turn into `placewise.model.Place`.

use placewise_engine::catalog::LayerId;
use placewise_engine::naming::Make;
use placewise_engine::results::place::Place;
use placewise_engine::results::places::{PlaceRef, Seen};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

use crate::engine::Inner;
use crate::pack::py_err;

/// A spec: (layer key, row, make, at), `at` the (layer key, row) of the point's admin 1 or
/// country whose languages name the Place first, or None.
pub type Spec = (String, usize, String, Option<(String, usize)>);

/// A layer row of `key`, checked.
fn row_of(e: &Inner, key: &str, row: usize) -> PyResult<LayerId> {
    let layer = e
        .catalog
        .by_key(key)
        .ok_or_else(|| PyValueError::new_err(format!("no layer {key:?}")))?;
    if row >= e.catalog.count(layer) {
        return Err(PyValueError::new_err(format!("{key}: no row {row}")));
    }
    Ok(layer)
}

/// The PlaceRefs of specs, each with the row it is seen from.
fn refs(e: &Inner, specs: &[Spec]) -> PyResult<Vec<Seen>> {
    specs
        .iter()
        .map(|(key, row, make, at)| {
            let layer = row_of(e, key, *row)?;
            let make =
                Make::parse(make).ok_or_else(|| PyValueError::new_err(format!("unknown make {make:?}")))?;
            let at = match at {
                Some((k, r)) => Some((row_of(e, k, *r)?, *r)),
                None => None,
            };
            Ok((
                PlaceRef {
                    layer,
                    row: *row,
                    make,
                },
                at,
            ))
        })
        .collect()
}

/// One Place as (id, name, kind, point, bbox, tier, codes, aliases, source, type, name_en,
/// names), point (lat, lon), bbox (south, west, north, east), names [(text, tag, kind, source)].
fn tuple<'py>(py: Python<'py>, p: Place) -> PyResult<Bound<'py, PyTuple>> {
    let codes = PyDict::new(py);
    for (k, v) in &p.codes {
        codes.set_item(k, v)?;
    }
    let names = PyList::empty(py);
    for n in p.names {
        names.append((n.text, n.tag, n.kind, n.source))?;
    }
    (
        p.id,
        p.name,
        p.kind,
        p.point,
        p.bbox.map(|[s, w, n, e]| (s, w, n, e)),
        p.tier,
        codes,
        PyTuple::new(py, p.aliases)?,
        p.source,
        p.r#type,
        p.name_en,
        names,
    )
        .into_pyobject(py)
}

/// The Places of `specs`, named with `prefs` (None: the stored names).
pub fn places<'py>(
    py: Python<'py>,
    e: &Inner,
    specs: Vec<Spec>,
    prefs: Option<&placewise_engine::names::Prefs>,
) -> PyResult<Bound<'py, PyList>> {
    let refs = refs(e, &specs)?;
    let made = py.detach(|| e.places(&refs, prefs)).map_err(py_err)?;
    let out = PyList::empty(py);
    for p in made {
        out.append(tuple(py, p)?)?;
    }
    Ok(out)
}
