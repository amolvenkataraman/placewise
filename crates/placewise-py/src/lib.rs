//! `placewise._core`: the compiled half of the Python package, built by maturin as an abi3
//! extension (one wheel per platform serves every CPython from 3.10).
//!
//! Arrays cross the boundary as NumPy arrays, borrowed without copying where the dtype and
//! layout allow.

use numpy::PyReadonlyArray1;
use pyo3::prelude::*;

mod area;
mod engine;
mod entities;
mod files;
mod geo;
mod names;
mod overrides;
mod pack;
mod places;
mod reference;
mod resolver;
mod results;
mod search;
mod store;
mod write;

/// Sum of a float64 array, read in place: a smoke test of the zero-copy NumPy boundary.
#[pyfunction]
fn _sum_f64(values: PyReadonlyArray1<'_, f64>) -> PyResult<f64> {
    match values.as_slice() {
        Ok(slice) => Ok(slice.iter().sum()),
        // strided views can't be borrowed as one slice; walk them in place instead
        Err(_) => Ok(values.as_array().iter().sum()),
    }
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add(
        "POSTAL_TERRITORIES",
        placewise_engine::consts::POSTAL_TERRITORIES.to_vec(),
    )?;
    m.add_function(wrap_pyfunction!(_sum_f64, m)?)?;
    geo::register(m)?;
    search::register(m)?;
    entities::register(m)?;
    reference::register(m)?;
    m.add_class::<area::Area>()?;
    m.add_class::<engine::Engine>()?;
    m.add_function(wrap_pyfunction!(engine::engine_constants, m)?)?;
    m.add_function(wrap_pyfunction!(engine::engine_naming_defaults, m)?)?;
    m.add_class::<names::NamePrefs>()?;
    m.add_function(wrap_pyfunction!(names::language_tag, m)?)?;
    results::register(m)?;
    overrides::register(m)?;
    store::register(m)?;
    resolver::register(m)?;
    m.add_function(wrap_pyfunction!(write::write_pw, m)?)?;
    m.add_function(wrap_pyfunction!(write::add_prebuilt, m)?)?;
    m.add_class::<pack::Pack>()?;
    m.add_class::<pack::PolygonLayer>()?;
    m.add("PackFormatError", m.py().get_type::<pack::PackFormatError>())?;
    m.add(
        "PackIntegrityError",
        m.py().get_type::<pack::PackIntegrityError>(),
    )?;
    Ok(())
}
