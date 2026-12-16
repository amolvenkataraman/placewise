//! `placewise._core.Entities`: search's Entities built by the core (`placewise_search::entities`)
//! for `placewise.search`, as `Entity.to_dict()` JSON. Full reverse lookups for context come
//! from a Python callable (the Geocoder's, with its override rules); its exceptions come back out
//! unchanged.

use std::collections::BTreeMap;
use std::sync::{Arc, Mutex};

use numpy::PyReadonlyArray1;
use placewise_engine::results::place::Match;
use placewise_search::entities::{self, Builder, Contexts, EngineLookups, Lookups, Pick, Rename, Seen};
use placewise_search::{Error, NoHost, Search as CoreSearch};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::engine::{Engine, Inner};
use crate::names::NamePrefs;
use crate::overrides::Overrides;
use crate::pack::DirPack;
use crate::results::{LookupSettings, ParkNames};
use crate::search::{Search, search_err};

/// [`Lookups`] over a Python callable `(lat, lon, view, everything) -> [seen tuple]`.
struct PyLookups {
    call: Py<PyAny>,
    failed: Mutex<Option<PyErr>>,
}

/// The park layers' names as `Engine.results` takes them: (named, key rows, key ids).
type ParkArrays<'py> = (
    Vec<PyReadonlyArray1<'py, bool>>,
    Vec<PyReadonlyArray1<'py, i64>>,
    Vec<PyReadonlyArray1<'py, i64>>,
);

type PyMatch = Option<(String, Option<f64>)>;
/// (city, its match, region, its match, admin1 code, cc, its match, admin1 source, label)
type PySeen = (
    Option<String>,
    PyMatch,
    Option<String>,
    PyMatch,
    Option<String>,
    Option<String>,
    PyMatch,
    String,
    String,
);

fn seen_of(t: PySeen) -> Seen {
    let m = |m: PyMatch| {
        m.map(|(relation, distance_km)| Match {
            relation,
            distance_km,
        })
    };
    let (city, cm, region, rm, admin1, cc, ccm, admin1_source, label) = t;
    Seen {
        city: city.map(|c| (c, m(cm))),
        region: region.map(|r| (r, m(rm))),
        admin1: admin1.filter(|a| !a.is_empty()),
        country: cc.map(|c| (c, m(ccm))),
        admin1_source,
        label,
    }
}

impl PyLookups {
    /// The callable's own exception for a failure it caused.
    fn reraise_py(&self, e: PyErr) -> PyErr {
        if let Ok(mut slot) = self.failed.lock() {
            if let Some(err) = slot.take() {
                return err;
            }
        }
        e
    }
}

impl Lookups for PyLookups {
    fn seen(&self, lat: &[f64], lon: &[f64], view: &[String], everything: bool) -> Result<Vec<Seen>, Error> {
        Python::attach(|py| {
            let lat = numpy::PyArray1::from_slice(py, lat);
            let lon = numpy::PyArray1::from_slice(py, lon);
            let found: PyResult<Vec<PySeen>> = self
                .call
                .bind(py)
                .call1((lat, lon, view.to_vec(), everything))
                .and_then(|r| r.extract());
            match found {
                Ok(v) => Ok(v.into_iter().map(seen_of).collect()),
                Err(e) => {
                    let text = e.to_string();
                    if let Ok(mut slot) = self.failed.lock() {
                        slot.get_or_insert(e);
                    }
                    Err(Error::Host(text))
                }
            }
        })
    }
}

/// Entities over a Search's packs and the Geocoder's engine (the same packs, in the same order),
/// with the override rules' renames and a cache of points' contexts.
#[pyclass(frozen, module = "placewise._core")]
pub struct Entities {
    packs: Vec<Arc<DirPack>>,
    search: Py<Search>,
    engine: Arc<Inner>,
    renames: BTreeMap<String, Rename>,
    contexts: Contexts,
}

fn json_text(v: serde_json::Value) -> String {
    v.to_string()
}

impl Entities {
    #[allow(clippy::too_many_arguments)]
    fn with_builder<T: Send>(
        &self,
        py: Python<'_>,
        order: Vec<String>,
        languages: Vec<String>,
        prefs: &NamePrefs,
        geometry: bool,
        lookups: &(dyn Lookups + Sync),
        f: impl FnOnce(
            &Builder<'_, crate::files::AnyContainer>,
            &CoreSearch<'_, crate::files::AnyContainer>,
        ) -> Result<T, Error>
        + Send,
    ) -> PyResult<T> {
        let search = self.search.get();
        let found = py.detach(|| {
            let packs: Vec<&DirPack> = self.packs.iter().map(|p| &**p).collect();
            let core = CoreSearch::new(&packs, &search.data, &NoHost)?;
            let b = Builder {
                engine: &self.engine,
                contexts: &self.contexts,
                lookups,
                renames: &self.renames,
                order: &order,
                languages: &languages,
                prefs: &prefs.inner,
                geometry,
            };
            f(&b, &core)
        });
        found.map_err(search_err)
    }
}

fn column<'py, T: numpy::Element + Copy>(pool: &Bound<'py, PyDict>, name: &str) -> PyResult<Vec<T>> {
    let v = pool
        .get_item(name)?
        .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err(name.to_string()))?;
    let a: PyReadonlyArray1<'py, T> = v.extract()?;
    Ok(a.as_array().iter().copied().collect())
}

#[pymethods]
impl Entities {
    /// `renames`: the override rules' (id, name, aliases); `cache_size`: points whose contexts
    /// are kept.
    #[new]
    #[pyo3(signature = (search, engine, renames = Vec::new(), cache_size = placewise_search::consts::REVERSE_CACHE_SIZE))]
    fn new(
        search: Bound<'_, Search>,
        engine: PyRef<'_, Engine>,
        renames: Vec<(String, String, Vec<String>)>,
        cache_size: usize,
    ) -> Self {
        let packs = search.get().packs.clone();
        Self {
            packs,
            search: search.unbind(),
            engine: Arc::clone(&engine.inner),
            renames: renames
                .into_iter()
                .map(|(id, name, aliases)| (id, Rename { name, aliases }))
                .collect(),
            contexts: Contexts::new(cache_size),
        }
    }

    /// The Entities of a search's answer (`Search.find`'s {"pool", "scores", "groups"}), best
    /// first, as a JSON array of `Entity.to_dict()`. `order`: the worldview order ("locked"
    /// after it when an operator locked it); `languages` and `prefs`: how places are named.
    /// The contexts' full reverse lookups are the core's, by the Geocoder's `settings` with its
    /// compiled `overrides` applied (`park_names` as `Engine.results` takes them, for rules that
    /// read parks); or, given `lookup(lat, lon, view, everything)`, that callable's seen tuples
    /// (override hooks the core can't run).
    #[pyo3(signature = (found, order, languages, prefs, geometry, settings, overrides=None, park_names=None, lookup=None))]
    #[allow(clippy::too_many_arguments)]
    fn build<'py>(
        &self,
        py: Python<'py>,
        found: &Bound<'py, PyDict>,
        order: Vec<String>,
        languages: Vec<String>,
        prefs: PyRef<'py, NamePrefs>,
        geometry: bool,
        settings: PyRef<'py, LookupSettings>,
        overrides: Option<PyRef<'py, Overrides>>,
        park_names: Option<ParkArrays<'py>>,
        lookup: Option<Bound<'py, PyAny>>,
    ) -> PyResult<String> {
        let pool = found
            .get_item("pool")?
            .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err("pool"))?;
        let pool = pool.cast::<PyDict>()?;
        let (pack, layer, row, kind) = (
            column::<i64>(pool, "pack")?,
            column::<i64>(pool, "layer")?,
            column::<i64>(pool, "row")?,
            column::<i64>(pool, "kind")?,
        );
        let (lat, lon) = (column::<f64>(pool, "lat")?, column::<f64>(pool, "lon")?);
        let picks: Vec<Pick> = (0..pack.len())
            .map(|i| Pick {
                pack: pack[i] as u32,
                layer: layer[i] as u16,
                row: row[i] as usize,
                kind: kind[i] as u8,
                lat: lat[i],
                lon: lon[i],
            })
            .collect();
        let scores: PyReadonlyArray1<'_, f64> = found
            .get_item("scores")?
            .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err("scores"))?
            .extract()?;
        let scores: Vec<f64> = scores.as_array().to_vec();
        let groups: Vec<Vec<usize>> = found
            .get_item("groups")?
            .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err("groups"))?
            .extract()?;
        let run = |lookups: &(dyn Lookups + Sync)| {
            self.with_builder(py, order, languages, &prefs, geometry, lookups, |b, s| {
                b.entities(s, &picks, &scores, &groups)
            })
        };
        let out = if let Some(call) = lookup {
            let lookups = PyLookups {
                call: call.unbind(),
                failed: Mutex::new(None),
            };
            run(&lookups).map_err(|e| lookups.reraise_py(e))?
        } else {
            let rules = overrides.as_ref().map(|o| o.read());
            let rules = rules.as_deref();
            let names = match &park_names {
                Some((named, rows, ids)) => ParkNames::read(&self.engine, named, rows, ids)?,
                None => None,
            };
            let names = names.as_ref().map(ParkNames::names);
            let lookups = EngineLookups {
                engine: &self.engine,
                settings: &settings.inner,
                park_names: names.as_ref(),
                prefs: &prefs.inner,
                overrides: rules,
                rules_read_parks: entities::rules_read_parks(rules),
            };
            run(&lookups)?
        };
        Ok(json_text(serde_json::Value::Array(
            out.iter().map(entities::Entity::to_json).collect(),
        )))
    }

    /// The Entity of coordinates typed as text, from the point's reverse lookup (its seen
    /// tuple), as `Entity.to_dict()` JSON.
    fn point(&self, py: Python<'_>, lat: f64, lon: f64, seen: PySeen) -> PyResult<String> {
        let seen = seen_of(seen);
        let e = &self.engine;
        let found = py.detach(|| {
            let near = entities::near_border(e, &[lat], &[lon])?[0];
            let w = entities::Whereabouts::of_seen(&seen, near, &entities::world_admin1(e));
            Ok::<_, Error>(entities::point_entity(lat, lon, &seen, &w))
        });
        Ok(json_text(found.map_err(search_err)?.to_json()))
    }

    /// The Entity of a place an override rule adds, as `Entity.to_dict()` JSON.
    #[staticmethod]
    fn added(id: &str, name: &str, kind: &str, lat: f64, lon: f64, radius_m: f64) -> String {
        json_text(entities::added(id, name, kind, lat, lon, radius_m).to_json())
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Entities>()
}
