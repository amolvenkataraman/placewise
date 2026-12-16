//! What a text names, by the core's reference tables (`placewise_search::reading`, `coords`,
//! `args`): the functions `placewise.text`, `placewise.geo.coords` and `placewise.search.context`
//! call, so the Python package reads text as every other client does.

use std::collections::BTreeSet;

use placewise_search::args::{self, Arg};
use placewise_search::{coords, reading};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// (country, admin1 or None, by_name, india_code) readings of a location part, likeliest first;
/// `upper`: written in capitals (default: its ASCII letters all upper case).
#[pyfunction]
#[pyo3(signature = (text, upper = None))]
fn readings(text: &str, upper: Option<bool>) -> Vec<(String, Option<String>, bool, bool)> {
    match upper {
        Some(u) => reading::readings_as(text, u),
        None => reading::readings(text),
    }
    .into_iter()
    .map(|r| (r.country, r.admin1, r.by_name, r.india_code))
    .collect()
}

type Alias = (String, Option<String>, String, Option<String>, String, String);

/// Another name of a city: (city, admin1, country, metro key, kind, reads_as), or None.
/// `codes`: codes that keep their own meaning alone ("CAN") count too.
#[pyfunction]
#[pyo3(signature = (text, codes = false))]
fn city_alias(text: &str, codes: bool) -> Option<Alias> {
    let a = if codes {
        reading::any_alias(text)
    } else {
        reading::city_alias(text)
    }?;
    Some((
        a.city.clone(),
        a.admin1.clone(),
        a.country.clone(),
        a.metro.clone(),
        a.kind.clone(),
        a.reads_as.clone(),
    ))
}

/// The alpha-2 code of a country's former name ("Zaire"), or None.
#[pyfunction]
fn country_alias(text: &str) -> Option<&'static str> {
    reading::country_alias(text)
}

/// The short name ("GTA") of the metro a name or alias means, or None.
#[pyfunction]
fn metro_key(text: &str) -> Option<&'static str> {
    reading::metro(text).map(|m| m.key.as_str())
}

/// (lat, lon) from free text or a map URL; ValueError for anything else.
#[pyfunction]
fn parse_coordinates(text: &str) -> PyResult<(f64, f64)> {
    coords::parse(text).map_err(PyValueError::new_err)
}

/// Whether a park's name only says what kind of land it is.
#[pyfunction]
fn generic_park_name(name: &str) -> bool {
    placewise_search::engine::reference::Reference::get().generic_park(name)
}

fn items(values: Vec<(String, String)>) -> Vec<Arg> {
    values
        .into_iter()
        .map(|(text, shown)| Arg { text, shown })
        .collect()
}

/// Alpha-2 codes for a country argument's (text, repr) items; ValueError as the package words it.
#[pyfunction]
fn countries_of(values: Vec<(String, String)>) -> PyResult<BTreeSet<String>> {
    args::countries_of(&items(values)).map_err(PyValueError::new_err)
}

/// (country, code) pairs for an admin1 argument's (text, repr) items.
#[pyfunction]
fn admin1_of(
    values: Vec<(String, String)>,
    countries: BTreeSet<String>,
) -> PyResult<Vec<(Option<String>, String)>> {
    args::admin1_of(&items(values), &countries).map_err(PyValueError::new_err)
}

/// PLACE_KINDS indexes for a kinds argument's (value, repr) items.
#[pyfunction]
fn kinds_of(values: Vec<(String, String)>) -> PyResult<BTreeSet<u8>> {
    args::kinds_of(&items(values)).map_err(PyValueError::new_err)
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(readings, m)?)?;
    m.add_function(wrap_pyfunction!(city_alias, m)?)?;
    m.add_function(wrap_pyfunction!(country_alias, m)?)?;
    m.add_function(wrap_pyfunction!(metro_key, m)?)?;
    m.add_function(wrap_pyfunction!(parse_coordinates, m)?)?;
    m.add_function(wrap_pyfunction!(generic_park_name, m)?)?;
    m.add_function(wrap_pyfunction!(countries_of, m)?)?;
    m.add_function(wrap_pyfunction!(admin1_of, m)?)?;
    m.add_function(wrap_pyfunction!(kinds_of, m)?)?;
    Ok(())
}
