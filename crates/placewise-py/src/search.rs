//! `placewise._core.Search`: forward search (`placewise-search`) over compiled packs, for
//! `placewise.search`. What a text names comes from the core's reference tables; where points
//! are and the override rules from a Python host object the call passes in, whose exceptions
//! come back out unchanged.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::{Arc, Mutex};

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_search::{
    self as search, Answer, CitiesLayer, Context, Error, Found, Host, KeyForm, Query, SearchData, Where,
};
use pyo3::exceptions::{PyKeyError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

use crate::pack::{DirPack, Pack, py_err, same_length, values};

/// Search's [`Host`] over a Python object with the same methods.
struct PyHost {
    host: Py<PyAny>,
    /// the first Python exception a method raised
    failed: Mutex<Option<PyErr>>,
}

impl PyHost {
    fn call<T>(&self, f: impl FnOnce(Python<'_>, &Bound<'_, PyAny>) -> PyResult<T>) -> Result<T, Error> {
        Python::attach(|py| {
            f(py, self.host.bind(py)).map_err(|e| {
                let text = e.to_string();
                if let Ok(mut slot) = self.failed.lock() {
                    slot.get_or_insert(e);
                }
                Error::Host(text)
            })
        })
    }

    fn reraise(&self, e: Error) -> PyErr {
        if let Ok(mut slot) = self.failed.lock() {
            if let Some(err) = slot.take() {
                return err;
            }
        }
        search_err(e)
    }
}

pub(crate) fn search_err(e: Error) -> PyErr {
    match e {
        Error::Pack(e) => py_err(e),
        Error::Value(m) | Error::Host(m) => PyValueError::new_err(m),
        Error::Key(m) => PyKeyError::new_err(m),
    }
}

/// What a text names comes from the core's tables (the trait's defaults); where points are and
/// the override rules from the Python object.
impl Host for PyHost {
    fn locate(&self, lat: &[f64], lon: &[f64]) -> Result<Vec<Where>, Error> {
        self.call(|py, h| {
            let lat = PyArray1::from_slice(py, lat);
            let lon = PyArray1::from_slice(py, lon);
            h.call_method1("locate", (lat, lon))?.extract()
        })
    }

    fn override_ids(
        &self,
        raw: &str,
        country: Option<&str>,
        near: Option<(f64, f64)>,
    ) -> Result<Vec<String>, Error> {
        self.call(|_, h| h.call_method1("override_ids", (raw, country, near))?.extract())
    }
}

/// A place results must lie in (`Search.within`).
#[pyclass(frozen, module = "placewise._core")]
pub struct Within {
    inner: search::Within,
}

/// Forward search over packs (`placewise-search`); `cities` is the (pack position, layer) of the
/// world cities an airport code's served city comes from.
#[pyclass(frozen, module = "placewise._core")]
pub struct Search {
    pub(crate) packs: Vec<Arc<DirPack>>,
    pub(crate) data: SearchData,
}

impl Search {
    fn run<T: Send>(
        &self,
        py: Python<'_>,
        host: &Bound<'_, PyAny>,
        f: impl FnOnce(&search::Search<'_, crate::files::AnyContainer>) -> Result<T, Error> + Send,
    ) -> PyResult<T> {
        let host = PyHost {
            host: host.clone().unbind(),
            failed: Mutex::new(None),
        };
        let found = py.detach(|| {
            let packs: Vec<&DirPack> = self.packs.iter().map(|p| &**p).collect();
            search::Search::new(&packs, &self.data, &host).and_then(|s| f(&s))
        });
        found.map_err(|e| host.reraise(e))
    }
}

#[allow(clippy::too_many_arguments)]
fn context(
    countries: Vec<String>,
    admin1: Vec<(Option<String>, String)>,
    near: Option<(f64, f64)>,
    radius_km: Option<f64>,
    bbox: Option<(f64, f64, f64, f64)>,
    within: Option<&Within>,
    kinds: Option<Vec<u8>>,
    strict: bool,
) -> Context {
    Context {
        countries: countries.into_iter().collect(),
        admin1,
        near,
        radius_km,
        bbox: bbox.map(|(s, w, n, e)| [s, w, n, e]),
        within: within.map(|w| w.inner.clone()),
        kinds: kinds.map(|k| k.into_iter().collect::<BTreeSet<u8>>()),
        strict,
        languages: Vec::new(),
    }
}

fn answer<'py>(py: Python<'py>, a: Answer) -> PyResult<Bound<'py, PyAny>> {
    match a {
        Answer::Point(lat, lon) => Ok((lat, lon).into_pyobject(py)?.into_any()),
        Answer::Found(f) => found(py, f),
    }
}

/// {"pool": {field: array}, "scores": array, "groups": [[int]]}.
fn found<'py>(py: Python<'py>, f: Found) -> PyResult<Bound<'py, PyAny>> {
    let pool = PyDict::new(py);
    let p = &f.pool;
    macro_rules! column {
        ($name:literal, $t:ty, $get:expr) => {
            pool.set_item(
                $name,
                PyArray1::from_vec(py, p.iter().map($get).collect::<Vec<$t>>()),
            )?;
        };
    }
    column!("pack", i64, |c| i64::from(c.pack));
    column!("entry", i64, |c| c.entry);
    column!("layer", i64, |c| i64::from(c.layer));
    column!("row", i64, |c| c.row);
    column!("kind", i64, |c| i64::from(c.kind));
    column!("rank", f32, |c| c.rank);
    column!("name_kind", i64, |c| i64::from(c.name_kind));
    column!("match_score", f32, |c| c.match_score);
    column!("lat", f64, |c| c.lat);
    column!("lon", f64, |c| c.lon);
    column!("radius_km", f32, |c| c.radius_km);
    column!("fuzzy", bool, |c| c.fuzzy);
    column!("prefix", bool, |c| c.prefix);
    column!("group", i64, |c| c.group);
    column!("factor", f64, |c| c.factor);
    column!("translated", bool, |c| c.translated);
    column!("foreign", bool, |c| c.foreign);
    let out = PyDict::new(py);
    out.set_item("pool", pool)?;
    out.set_item("scores", PyArray1::from_vec(py, f.scores))?;
    out.set_item("groups", PyList::new(py, f.groups)?)?;
    Ok(out.into_any())
}

#[pymethods]
impl Search {
    #[new]
    #[pyo3(signature = (packs, hidden = BTreeSet::new(), cities = None))]
    fn new(packs: Vec<PyRef<'_, Pack>>, hidden: BTreeSet<String>, cities: Option<(u32, String)>) -> Self {
        let packs: Vec<Arc<DirPack>> = packs.iter().map(|p| Arc::clone(&p.inner)).collect();
        let cities = cities.map(|(pack, layer)| CitiesLayer { pack, layer });
        let data = SearchData::new(packs.len(), hidden, cities);
        Self { packs, data }
    }

    /// How many names-pack attachments and fid -> row maps this search has built: once per
    /// session, so a second query adds none.
    fn attach_builds(&self) -> usize {
        self.data.attach_builds()
    }

    /// The places `text` names: (lat, lon) for coordinates, else {"pool", "scores", "groups"}.
    /// `languages`: the languages the query wants names in (`local` or BCP-47 tags; None:
    /// `local`); names in others rank below the place's own (placewise_search::Languages).
    #[pyo3(signature = (text, host, limit, prefix, countries, admin1, near, radius_km, bbox, within, kinds, strict, languages = None))]
    #[allow(clippy::too_many_arguments)]
    fn find<'py>(
        &self,
        py: Python<'py>,
        text: &str,
        host: &Bound<'py, PyAny>,
        limit: usize,
        prefix: bool,
        countries: Vec<String>,
        admin1: Vec<(Option<String>, String)>,
        near: Option<(f64, f64)>,
        radius_km: Option<f64>,
        bbox: Option<(f64, f64, f64, f64)>,
        within: Option<PyRef<'py, Within>>,
        kinds: Option<Vec<u8>>,
        strict: bool,
        languages: Option<Vec<String>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let mut ctx = context(
            countries,
            admin1,
            near,
            radius_km,
            bbox,
            within.as_deref(),
            kinds,
            strict,
        );
        ctx.languages = languages.unwrap_or_default();
        let a = self.run(py, host, |s| s.find(text, &ctx, limit, prefix))?;
        answer(py, a)
    }

    /// (the id, normalised, the successor's when a retired id was redirected; (lat, lon) for a
    /// geo: URI, else {"pool", "scores", "groups"}; None, or (the retired id asked for, its
    /// successor or None, the table's note)).
    #[allow(clippy::type_complexity)]
    fn get<'py>(
        &self,
        py: Python<'py>,
        ident: &str,
        host: &Bound<'py, PyAny>,
    ) -> PyResult<(
        String,
        Bound<'py, PyAny>,
        Option<(String, Option<String>, String)>,
    )> {
        let got = self.run(py, host, |s| s.get(ident))?;
        let redirect = got.redirect.map(|r| (r.from, r.to, r.note));
        Ok((got.ident, answer(py, got.answer)?, redirect))
    }

    /// The place `text` (an id or a name) names, for `within=`; ValueError when none.
    fn within(&self, py: Python<'_>, text: &str, host: &Bound<'_, PyAny>) -> PyResult<Within> {
        let inner = self.run(py, host, |s| s.within(text))?;
        Ok(Within { inner })
    }

    /// Whether each point is inside `within`.
    fn inside<'py>(
        &self,
        py: Python<'py>,
        within: PyRef<'py, Within>,
        lat: PyReadonlyArray1<'py, f64>,
        lon: PyReadonlyArray1<'py, f64>,
        host: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyArray1<bool>>> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let w = within.inner.clone();
        let out = self.run(py, host, |s| s.inside(&w, &lat, &lon))?;
        Ok(PyArray1::from_vec(py, out))
    }

    /// The key `entry` of the pack at `pack` matched on.
    fn entry_key(&self, py: Python<'_>, pack: u32, entry: i64, host: &Bound<'_, PyAny>) -> PyResult<String> {
        self.run(py, host, |s| {
            Ok(s.index(pack).map(|x| x.key(entry)).unwrap_or_default())
        })
    }

    /// (BCP-47 tags, ISO 15924 script) of `entry` of the pack at `pack`, an attached names pack's
    /// included; None when its index records neither.
    fn entry_languages(
        &self,
        py: Python<'_>,
        pack: u32,
        entry: i64,
        host: &Bound<'_, PyAny>,
    ) -> PyResult<Option<(Vec<String>, String)>> {
        self.run(py, host, |s| match s.index(pack) {
            Some(x) => Ok(x.languages(entry)?),
            None => Ok(None),
        })
    }
}

/// One pack's name index (`placewise.packs.NameIndex`), read by `placewise-search`'s lookups.
#[pyclass(frozen, module = "placewise._core")]
pub struct NameIndex {
    pack: Arc<DirPack>,
    cache: search::IndexCache,
}

impl NameIndex {
    fn with<T: Send>(
        &self,
        py: Python<'_>,
        f: impl FnOnce(&search::PackIndex<'_, crate::files::AnyContainer>) -> Result<T, placewise_pack::Error>
        + Send,
    ) -> PyResult<T> {
        py.detach(|| {
            let index = search::PackIndex::open(&self.pack, &self.cache, 0)?.ok_or_else(|| {
                placewise_pack::Error::NotFound(format!(
                    "pack {:?} has no name index",
                    self.pack.manifest().name
                ))
            })?;
            f(&index)
        })
        .map_err(py_err)
    }
}

/// Candidates as placewise.packs.Candidates takes them: one array per field.
fn candidates<'py>(py: Python<'py>, found: &[search::Cand]) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    macro_rules! field {
        ($name:literal, $t:ty, $f:expr) => {
            d.set_item(
                $name,
                PyArray1::from_vec(py, found.iter().map($f).collect::<Vec<$t>>()),
            )?;
        };
    }
    field!("entry", i64, |c| c.entry);
    field!("layer", i16, |c| c.layer as i16);
    field!("row", i64, |c| c.row);
    field!("kind", u8, |c| c.kind);
    field!("rank", f32, |c| c.rank);
    field!("name_kind", u8, |c| c.name_kind);
    field!("match_score", f32, |c| c.match_score);
    field!("lat", f64, |c| c.lat);
    field!("lon", f64, |c| c.lon);
    field!("radius_km", f32, |c| c.radius_km);
    Ok(d)
}

#[pymethods]
impl NameIndex {
    #[new]
    fn new(py: Python<'_>, pack: PyRef<'_, Pack>) -> PyResult<Self> {
        let out = Self {
            pack: Arc::clone(&pack.inner),
            cache: search::IndexCache::default(),
        };
        out.with(py, |_| Ok(()))?;
        Ok(out)
    }

    /// Entries whose name key equals the text's, highest rank first.
    fn exact<'py>(&self, py: Python<'py>, text: &str) -> PyResult<Bound<'py, PyDict>> {
        let found = self.with(py, |x| x.exact(text))?;
        candidates(py, &found)
    }

    /// Up to `limit` features with a name key starting with the text's, one per feature.
    fn prefix<'py>(&self, py: Python<'py>, text: &str, limit: usize) -> PyResult<Bound<'py, PyDict>> {
        let found = self.with(py, |x| x.prefix(text, limit))?;
        candidates(py, &found)
    }

    /// Up to `limit` features whose name key is near the text's, one per feature.
    fn fuzzy<'py>(&self, py: Python<'py>, text: &str, limit: usize) -> PyResult<Bound<'py, PyDict>> {
        let found = self.with(py, |x| x.fuzzy(text, limit))?;
        candidates(py, &found)
    }

    /// Entries whose code is the text, and rows whose id is.
    fn codes<'py>(&self, py: Python<'py>, text: &str) -> PyResult<Bound<'py, PyDict>> {
        let found = self.with(py, |x| x.codes(text))?;
        candidates(py, &found)
    }

    /// The key an entry matched on.
    fn key(&self, py: Python<'_>, entry: i64) -> PyResult<String> {
        self.with(py, |x| Ok(x.key(entry)))
    }

    /// (BCP-47 tags, ISO 15924 script) of an entry, None when its index records neither.
    fn languages(&self, py: Python<'_>, entry: i64) -> PyResult<Option<(Vec<String>, String)>> {
        self.with(py, |x| x.languages(entry))
    }

    /// (lat, lon, radius_km) of a feature: a point inside it and its size around that point.
    fn locate(&self, py: Python<'_>, layer: u16, row: usize) -> PyResult<(f64, f64, f32)> {
        self.with(py, |x| x.locate(layer, row))
    }
}

/// The query `text` read (placewise.search.parse_query's fields), by the core's tables.
#[pyfunction]
fn read_query<'py>(py: Python<'py>, text: &str) -> PyResult<Bound<'py, PyDict>> {
    let q = Query::read(text, &search::TablesHost).map_err(search_err)?;
    query_dict(py, &q)
}

fn query_dict<'py>(py: Python<'py>, q: &Query) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("raw", &q.raw)?;
    d.set_item("name", &q.name)?;
    d.set_item("key", &q.key)?;
    d.set_item("context", q.context.clone())?;
    d.set_item("context_place", &q.context_place)?;
    d.set_item("point", q.point)?;
    d.set_item("id", &q.id)?;
    d.set_item("code_like", q.code_like)?;
    d.set_item("aliases", q.aliases.clone())?;
    d.set_item("region_ids", q.region_ids.clone())?;
    d.set_item("fallback_keys", q.fallback_keys.clone())?;
    d.set_item("water_keys", q.water_keys.clone())?;
    let trailing = q.trailing.as_deref().map(|t| query_dict(py, t)).transpose()?;
    d.set_item("trailing", trailing)?;
    d.set_item("code", &q.code)?;
    d.set_item("code_head", &q.code_head)?;
    d.set_item("airport", q.airport)?;
    Ok(d)
}

/// A name's key, as the packs' name indexes have them ("St. Paul" -> "saint paul").
#[pyfunction]
fn city_key(text: &str) -> String {
    KeyForm::default().city_key(text)
}

/// The keys an index written with key form `form` ("latin1", "nfkc1") stores for `text`: a
/// name's (`code` False) or a code's; distinct, non-empty (docs/search.md, "Keys").
#[pyfunction]
#[pyo3(signature = (form, text, code = false))]
fn search_keys(form: &str, text: &str, code: bool) -> PyResult<Vec<String>> {
    let f = KeyForm::from_name(form)
        .ok_or_else(|| pyo3::exceptions::PyValueError::new_err(format!("unknown key form {form:?}")))?;
    Ok(f.index_keys(text, code))
}

/// The script a text is written in, as the name index records it: an ISO 15924 code ("Latn",
/// "Hani", "Jpan" ...), or "" for no letters, several scripts, or one it names no block for
/// (placewise_search::script).
#[pyfunction]
fn text_script(text: &str) -> &'static str {
    search::script::script(text)
}

/// A code's or any text's key ("N.Y." -> "ny").
#[pyfunction]
fn key(text: &str) -> String {
    KeyForm::default().key(text)
}

/// Damerau-Levenshtein distance (optimal string alignment), or limit + 1 past `limit`.
#[pyfunction]
fn edit_distance(a: &str, b: &str, limit: usize) -> usize {
    let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    search::edit_distance(&a, &b, limit)
}

/// The constants search ranks by, for the tests that keep Python's in step.
#[pyfunction]
fn search_constants(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    use search::consts as c;
    let d = PyDict::new(py);
    let numbers: BTreeMap<&str, f64> = BTreeMap::from([
        ("FUZZY_BELOW_PRIOR", c::FUZZY_BELOW_PRIOR),
        ("AIRPORT_TAIL_FACTOR", c::AIRPORT_TAIL_FACTOR),
        ("MATCH_POWER", c::MATCH_POWER),
        ("PRIOR_FLOOR", c::PRIOR_FLOOR),
        ("PREFIX_FLOOR", c::PREFIX_FLOOR),
        ("FUZZY_FACTOR", c::FUZZY_FACTOR),
        ("FUZZY_ALIAS_FACTOR", c::FUZZY_ALIAS_FACTOR),
        ("CONTEXT_MISS_FACTOR", c::CONTEXT_MISS_FACTOR),
        ("CONTEXT_LATER_READING", c::CONTEXT_LATER_READING),
        ("CITY_ALIAS_FACTOR", c::CITY_ALIAS_FACTOR),
        ("NEAR_SCALE_KM", c::NEAR_SCALE_KM),
        ("NEAR_FLOOR", c::NEAR_FLOOR),
        ("NEAR_FULL_REACH_RANK", c::NEAR_FULL_REACH_RANK),
        ("NEAR_MIN_SCALE_KM", c::NEAR_MIN_SCALE_KM),
        ("OVERRIDE_BOOST", c::OVERRIDE_BOOST),
        ("SHADOW_MIN_RANK", c::SHADOW_MIN_RANK),
        ("SHADOW_FACTOR", c::SHADOW_FACTOR),
        ("TYPING_FACILITY_FACTOR", c::TYPING_FACILITY_FACTOR),
        ("CODE_AFTER_POSTAL", c::CODE_AFTER_POSTAL),
        ("WATER_WORD_FACTOR", c::WATER_WORD_FACTOR),
        ("DEDUPE_POINT_KM", c::DEDUPE_POINT_KM),
        ("DEDUPE_PARK_KM", c::DEDUPE_PARK_KM),
        ("SERVED_CITY_KM", c::SERVED_CITY_KM),
        ("SERVED_CITY_FACTOR", c::SERVED_CITY_FACTOR),
        ("SERVED_CITY_D0_KM", c::SERVED_CITY_D0_KM),
        ("AIRPORT_AFTER_CITY", c::AIRPORT_AFTER_CITY),
        ("COUNTRY_CODE_BELOW_AIRPORT", c::COUNTRY_CODE_BELOW_AIRPORT),
        ("FUZZY_MIN_SHARED", c::FUZZY_MIN_SHARED),
        ("FUZZY_MAX_EDIT_RATIO", c::FUZZY_MAX_EDIT_RATIO),
        ("POINT_DENSITY_PER_KM2", c::POINT_DENSITY_PER_KM2),
        ("POINT_MIN_RADIUS_KM", c::POINT_MIN_RADIUS_KM),
        ("POINT_MAX_RADIUS_KM", c::POINT_MAX_RADIUS_KM),
        ("POINT_DEFAULT_RADIUS_KM", c::POINT_DEFAULT_RADIUS_KM),
    ]);
    for (k, v) in numbers {
        d.set_item(k, v)?;
    }
    let counts: BTreeMap<&str, usize> = BTreeMap::from([
        ("CODE_MAX_CHARS", c::CODE_MAX_CHARS),
        ("SPACED_CODE_LETTERS", c::SPACED_CODE_LETTERS),
        ("CANDIDATES_PER_PACK", c::CANDIDATES_PER_PACK),
        ("POOL_FACTOR", c::POOL_FACTOR),
        ("TWIN_CANDIDATES", c::TWIN_CANDIDATES),
        ("PREFIX_FILTERED_LIMIT", c::PREFIX_FILTERED_LIMIT),
        ("SHADOW_CANDIDATES", c::SHADOW_CANDIDATES),
        ("FUZZY_EDIT_POOL", c::FUZZY_EDIT_POOL),
        ("TRIGRAM_KEEP_MIN", c::TRIGRAM_KEEP_MIN),
        ("TRIGRAM_KEEP_TOTAL", c::TRIGRAM_KEEP_TOTAL),
    ]);
    for (k, v) in counts {
        d.set_item(k, v)?;
    }
    let kinds = |ks: &[u8]| ks.iter().map(|&k| c::PLACE_KINDS[k as usize]).collect::<Vec<_>>();
    d.set_item("PLACE_KINDS", c::PLACE_KINDS.to_vec())?;
    d.set_item("NAME_KINDS", c::NAME_KINDS.to_vec())?;
    d.set_item("NAME_KIND_FACTOR", c::NAME_KIND_WORTH.to_vec())?;
    d.set_item("GENERIC_SUFFIXES", c::GENERIC_SUFFIXES.to_vec())?;
    d.set_item("GENERIC_PREFIXES", c::GENERIC_PREFIXES.to_vec())?;
    d.set_item("AIRPORT_WORDS", c::AIRPORT_WORDS.to_vec())?;
    d.set_item("WATER_WORDS", c::WATER_WORDS.to_vec())?;
    d.set_item("AIRPORT_TAILS", c::AIRPORT_TAILS.to_vec())?;
    d.set_item("TWIN_KINDS", kinds(&c::TWIN_KINDS))?;
    d.set_item(
        "TWIN_NAME_KINDS",
        c::TWIN_NAME_KINDS
            .iter()
            .map(|&k| c::NAME_KINDS[k as usize])
            .collect::<Vec<_>>(),
    )?;
    d.set_item("SHADOWING_KINDS", kinds(&c::SHADOWING_KINDS))?;
    d.set_item("FACILITY_KINDS", kinds(&c::FACILITY_KINDS))?;
    let settlements: Vec<(&str, u8)> = c::SETTLEMENT_PREFERENCE
        .iter()
        .map(|&(k, p)| (c::PLACE_KINDS[k as usize], p))
        .collect();
    d.set_item("SETTLEMENT_PREFERENCE", settlements)?;
    d.set_item(
        "CITY_EXCLUDED_FEATURE_CODES",
        c::CITY_EXCLUDED_FEATURE_CODES.to_vec(),
    )?;
    d.set_item("ALPHA3_ANY_CASE", c::ALPHA3_ANY_CASE.to_vec())?;
    d.set_item("SERVED_COLUMN", c::SERVED_COLUMN)?;
    d.set_item("DEFAULT_PACK", c::DEFAULT_PACK)?;
    d.set_item("GEO_SCHEME", c::GEO_SCHEME)?;
    d.set_item("CONTEXT_BORDER_KM", c::CONTEXT_BORDER_KM)?;
    d.set_item("REVERSE_CACHE_SIZE", c::REVERSE_CACHE_SIZE)?;
    d.set_item("CODE_COLUMNS", c::CODE_COLUMNS.to_vec())?;
    d.set_item("CONTEXT_LEVEL", c::CONTEXT_LEVEL.to_vec())?;
    d.set_item("CONTEXT_LEVEL_DEFAULT", c::CONTEXT_LEVEL_DEFAULT)?;
    Ok(d)
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Search>()?;
    m.add_class::<Within>()?;
    m.add_class::<NameIndex>()?;
    m.add_function(wrap_pyfunction!(read_query, m)?)?;
    m.add_function(wrap_pyfunction!(city_key, m)?)?;
    m.add_function(wrap_pyfunction!(search_keys, m)?)?;
    m.add_function(wrap_pyfunction!(key, m)?)?;
    m.add_function(wrap_pyfunction!(text_script, m)?)?;
    m.add_function(wrap_pyfunction!(edit_distance, m)?)?;
    m.add_function(wrap_pyfunction!(search_constants, m)?)?;
    Ok(())
}
