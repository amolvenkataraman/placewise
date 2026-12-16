//! `placewise._core.NamePrefs`: how names are chosen (#14, docs/naming.md "Names in local
//! languages"). Resolution itself runs in the engine; this only carries the settings across.

use placewise_engine::names::Prefs;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// The languages list (the query's, else the setting's; empty: `local`) and the operator's
/// per-region overrides ({region: [tags]}).
#[pyclass(frozen, module = "placewise._core")]
pub struct NamePrefs {
    pub(crate) inner: Prefs,
}

#[pymethods]
impl NamePrefs {
    #[new]
    #[pyo3(signature = (languages=None, regions=None))]
    fn new(languages: Option<Vec<String>>, regions: Option<Vec<(String, Vec<String>)>>) -> PyResult<Self> {
        let inner = Prefs::parse(&languages.unwrap_or_default(), &regions.unwrap_or_default())
            .map_err(PyValueError::new_err)?;
        Ok(Self { inner })
    }

    /// The languages, canonical (`local` or BCP-47 tags).
    #[getter]
    fn languages(&self) -> Vec<String> {
        self.inner
            .languages
            .iter()
            .map(|t| t.as_str().to_string())
            .collect()
    }

    /// The per-region overrides, canonical, sorted by region.
    #[getter]
    fn regions(&self) -> Vec<(String, Vec<String>)> {
        self.inner
            .regions
            .iter()
            .map(|(r, l)| (r.clone(), l.iter().map(|t| t.as_str().to_string()).collect()))
            .collect()
    }

    fn __repr__(&self) -> String {
        format!(
            "NamePrefs(languages={:?}, regions={:?})",
            self.languages(),
            self.regions()
        )
    }
}

/// `local` or a BCP-47 tag in canonical case ("zh_hant_hk" -> "zh-Hant-HK"); ValueError otherwise.
#[pyfunction]
pub fn language_tag(text: &str) -> PyResult<String> {
    placewise_engine::names::Token::parse(text)
        .map(|t| t.as_str().to_string())
        .map_err(PyValueError::new_err)
}
