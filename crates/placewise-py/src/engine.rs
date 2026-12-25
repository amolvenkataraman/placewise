//! `placewise._core.Engine`: the reverse-lookup engine (`placewise-engine`) over memory-mapped
//! packs, NumPy arrays in and out, the GIL released while it runs.

use std::sync::Arc;

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_engine::answer::{Admin as AdminAnswer, Rule};
use placewise_engine::consts::{DE_FACTO, DISPUTED};
use placewise_engine::naming::Tables as NamingTables;
use placewise_engine::worldview::{Order, order_entries};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

use crate::area::Area;
use crate::names::NamePrefs;
use crate::pack::{Pack, py_err, same_length, values};
use crate::results;
use placewise_engine::names::Prefs;

pub(crate) type Inner = placewise_engine::Engine<crate::files::AnyContainer>;
type I64s<'py> = PyReadonlyArray1<'py, i64>;
type F64s<'py> = PyReadonlyArray1<'py, f64>;

/// The engine over a set of packs (in the Geocoder's order).
#[pyclass(frozen, module = "placewise._core")]
pub struct Engine {
    pub(crate) inner: Arc<Inner>,
}

/// A dict's items as (key, value) pairs, in its order.
fn items<'py>(obj: &Bound<'py, PyAny>) -> PyResult<Vec<(Bound<'py, PyAny>, Bound<'py, PyAny>)>> {
    obj.call_method0("items")?
        .try_iter()?
        .map(|kv| kv?.extract())
        .collect()
}

fn pairs(obj: &Bound<'_, PyAny>) -> PyResult<Vec<(String, String)>> {
    items(obj)?
        .into_iter()
        .map(|(k, v)| Ok((k.extract()?, v.extract()?)))
        .collect()
}

fn strings(obj: &Bound<'_, PyAny>) -> PyResult<Vec<String>> {
    let mut out: Vec<String> = obj.try_iter()?.map(|v| v?.extract()).collect::<PyResult<_>>()?;
    out.sort(); // sets come in any order
    Ok(out)
}

/// The naming tables from placewise.engine.naming.tables() (Rust's defaults where None).
fn naming_tables(obj: Option<&Bound<'_, PyAny>>) -> PyResult<NamingTables> {
    let Some(d) = obj.filter(|o| !o.is_none()) else {
        return Ok(NamingTables::default());
    };
    let f = |k: &str| -> PyResult<f64> { d.get_item(k)?.extract() };
    let u = |k: &str| -> PyResult<usize> { d.get_item(k)?.extract() };
    let v = |k: &str| -> PyResult<Vec<String>> { strings(&d.get_item(k)?) };
    let mut ordered: Vec<String> = d.get_item("office_suffixes")?.extract()?;
    ordered.dedup();
    let aliases = items(&d.get_item("ind_aliases")?)?
        .into_iter()
        .map(|(k, v)| Ok((k.extract()?, v.extract()?)))
        .collect::<PyResult<_>>()?;
    Ok(NamingTables {
        shore_km: f("shore_km")?,
        sublocality_km: f("sublocality_km")?,
        sublocality_scored_km: f("sublocality_scored_km")?,
        rural_place_km: f("rural_place_km")?,
        postal_city_km: f("postal_city_km")?,
        metro_city_km: f("metro_city_km")?,
        cgndb_locality_km: f("cgndb_locality_km")?,
        ind_neighbourhood_km: f("ind_neighbourhood_km")?,
        cgndb_candidates: u("cgndb_candidates")?,
        ind_neighbourhood_candidates: u("ind_neighbourhood_candidates")?,
        cgndb_sublocality_km: d.get_item("cgndb_sublocality_km")?.extract()?,
        city_keep_population: f("city_keep_population")?,
        city_roll_up_ratio: f("city_roll_up_ratio")?,
        cdp_keep_population: f("cdp_keep_population")?,
        sublocality_excluded: v("sublocality_excluded")?,
        city_excluded: v("city_excluded")?,
        csd_unorganized: v("csd_unorganized")?,
        csd_rural: v("csd_rural")?,
        office_suffixes: ordered,
        cgndb_locality_terms: v("cgndb_locality_terms")?,
        cgndb_sublocality_terms: v("cgndb_sublocality_terms")?,
        nyc_boroughs: pairs(&d.get_item("nyc_boroughs")?)?.into_iter().collect(),
        ind_aliases: aliases,
        towns_pack: d.get_item("towns_pack")?.extract()?,
        towns_layer: d.get_item("towns_layer")?.extract()?,
        towns_left_out: v("towns_left_out")?,
    })
}

/// Rust's own naming tables, as `naming_tables` reads them (the drift test compares them with
/// placewise.engine.naming.tables()).
#[pyfunction]
pub fn engine_naming_defaults(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let t = NamingTables::default();
    let d = PyDict::new(py);
    for (k, v) in [
        ("shore_km", t.shore_km),
        ("sublocality_km", t.sublocality_km),
        ("sublocality_scored_km", t.sublocality_scored_km),
        ("rural_place_km", t.rural_place_km),
        ("postal_city_km", t.postal_city_km),
        ("metro_city_km", t.metro_city_km),
        ("cgndb_locality_km", t.cgndb_locality_km),
        ("ind_neighbourhood_km", t.ind_neighbourhood_km),
        ("city_keep_population", t.city_keep_population),
        ("city_roll_up_ratio", t.city_roll_up_ratio),
        ("cdp_keep_population", t.cdp_keep_population),
    ] {
        d.set_item(k, v)?;
    }
    d.set_item("cgndb_candidates", t.cgndb_candidates)?;
    d.set_item("ind_neighbourhood_candidates", t.ind_neighbourhood_candidates)?;
    d.set_item("cgndb_sublocality_km", t.cgndb_sublocality_km)?;
    for (k, v) in [
        ("sublocality_excluded", &t.sublocality_excluded),
        ("city_excluded", &t.city_excluded),
        ("csd_unorganized", &t.csd_unorganized),
        ("csd_rural", &t.csd_rural),
        ("office_suffixes", &t.office_suffixes),
        ("cgndb_locality_terms", &t.cgndb_locality_terms),
        ("cgndb_sublocality_terms", &t.cgndb_sublocality_terms),
        ("towns_left_out", &t.towns_left_out),
    ] {
        d.set_item(k, v)?;
    }
    d.set_item("nyc_boroughs", t.nyc_boroughs)?;
    d.set_item("ind_aliases", t.ind_aliases)?;
    d.set_item("towns_pack", t.towns_pack)?;
    d.set_item("towns_layer", t.towns_layer)?;
    Ok(d)
}

pub(crate) fn rules(list: &Bound<'_, PyAny>) -> PyResult<Vec<Rule>> {
    list.try_iter()?
        .map(|v| {
            let s: String = v?.extract()?;
            Rule::parse(&s).ok_or_else(|| PyValueError::new_err(format!("unknown rule {s:?}")))
        })
        .collect()
}

fn rule_names(rules: &[Rule]) -> Vec<&'static str> {
    rules.iter().map(|r| r.as_str()).collect()
}

pub(crate) fn arr<'py, T: numpy::Element>(py: Python<'py>, v: Vec<T>) -> Bound<'py, PyArray1<T>> {
    PyArray1::from_vec(py, v)
}

/// The engine's fixed values by name (`placewise_engine::consts`), for the test that keeps them
/// equal to `placewise.constants`.
#[pyfunction]
pub fn engine_constants(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    use placewise_engine::consts as c;
    let d = PyDict::new(py);
    for (k, v) in [
        ("lookup.COUNTRIES", c::COUNTRIES),
        ("lookup.ADMIN1", c::ADMIN1),
        ("lookup.CITIES", c::CITIES),
        ("lookup.AIRPORTS", c::AIRPORTS),
        ("worldviews.WORLDVIEWS", c::WORLDVIEWS),
        ("lookup.ISO_ID_PREFIX", c::ISO_ID_PREFIX),
        ("lookup.NO_VIEW", c::NO_VIEW),
        ("lookup.DE_FACTO", c::DE_FACTO),
        ("lookup.DISPUTED", c::DISPUTED),
        ("lookup.TIMEZONES", c::TIMEZONES),
        ("lookup.TZ_FIELD", c::TZ_FIELD),
        ("lookup.TZ_NONE", c::TZ_NONE),
        ("lookup.TZ_SEPARATOR", c::TZ_SEPARATOR),
        ("naming.REGIONS", c::REGIONS),
        ("naming.STATES_LAYER", c::STATES_LAYER),
        ("naming.USA_STATES", c::USA_STATES),
        ("naming.CAN_PROVINCES", c::CAN_PROVINCES),
        ("worldviews.IND_VIEW_ONLY", c::IND_VIEW_ONLY),
        ("naming.MUNICIPAL_FIELD", c::MUNICIPAL_FIELD),
        ("naming.METHOD_FIELD", c::METHOD_FIELD),
        ("naming.METHOD_DERIVED", c::METHOD_DERIVED),
        ("naming.GEONAMES_FIELD", c::GEONAMES_FIELD),
        ("naming.CITY_GEONAMES_FIELD", c::CITY_GEONAMES_FIELD),
        ("naming.CITY_UNIT_FIELD", c::CITY_UNIT_FIELD),
        ("naming.OWN_TOWNS_FIELD", c::OWN_TOWNS_FIELD),
        ("naming.TOWN_NAMES_FIELD", c::TOWN_NAMES_FIELD),
        ("naming.ACCURACY_FIELD", c::ACCURACY_FIELD),
        ("naming.USA_LAYERS[county]", c::USA_COUNTIES),
        ("naming.USA_LAYERS[place]", c::USA_PLACES),
        ("naming.USA_LAYERS[postal]", c::USA_ZCTA),
        ("naming.USA_LAYERS[cbsa]", c::USA_CBSA),
        ("naming.USA_LAYERS[csa]", c::USA_CSA),
        ("naming.USA_LAYERS[postal_cities]", c::USA_POSTAL_CITIES),
        ("naming.CAN_LAYERS[division]", c::CAN_DIVISIONS),
        ("naming.CAN_LAYERS[subdivision]", c::CAN_SUBDIVISIONS),
        ("naming.CAN_LAYERS[metro]", c::CAN_METROS),
        ("naming.CAN_LAYERS[postal]", c::CAN_FSA),
        ("naming.CAN_LAYERS[named]", c::CAN_NAMED),
        ("naming.IND_LAYERS[postal]", c::IND_PINCODES),
        ("naming.IND_LAYERS[state]", c::IND_STATES),
        ("naming.IND_LAYERS[district]", c::IND_DISTRICTS),
        ("naming.IND_LAYERS[city]", c::IND_CITIES),
        ("naming.IND_LAYERS[neighbourhood]", c::IND_NEIGHBOURHOODS),
        ("lookup.LARGE_AIRPORT", c::LARGE_AIRPORT),
        ("lookup.MEDIUM_AIRPORT", c::MEDIUM_AIRPORT),
        ("lookup.SMALL_AIRPORT", c::SMALL_AIRPORT),
        ("lookup.AIRPORT_DEFAULT_TYPE", c::AIRPORT_DEFAULT_TYPE),
        ("postal.LAYER", c::POSTAL),
        ("notable.LAYER", c::NOTABLE),
        ("parks.POLYGON_PREFIX", c::PARKS_POLYGON_PREFIX),
        ("parks.POINTS", c::PARK_POINTS),
        ("water.MARINE", c::MARINE),
        ("water.LAKES", c::LAKES),
        ("water.RESERVOIRS", c::RESERVOIRS),
        ("water.RIVERS", c::RIVERS),
        ("water.ELEVATION", c::ELEVATION),
        ("lookup.OFFSHORE_LABEL", c::OFFSHORE_LABEL),
        ("lookup.TZ_NAUTICAL", c::TZ_NAUTICAL),
        ("water.ON_WORD", c::WATER_ON_WORD),
        ("water.OVER_WORD", c::WATER_OVER_WORD),
        ("water.THE", c::WATER_THE),
        ("naming.IND_PINCODE_NAME", c::IND_PINCODE_NAME),
        ("naming.ADMIN2_LAYER", c::ADMIN2_LAYER),
        ("naming.METROS_LAYER", c::METROS_LAYER),
    ] {
        d.set_item(k, v)?;
    }
    d.set_item("lookup.VIEW_COLUMN", format!("{}{{view}}", c::VIEW_COLUMN_PREFIX))?;
    for (k, v) in [
        ("lookup.TERRITORIAL_KM", c::TERRITORIAL_KM),
        ("naming.REPLACED_KM", c::REPLACED_KM),
        ("lookup.WATER_SEARCH_KM", c::WATER_SEARCH_KM),
        ("lookup.BORDER_DEPTH_KM", c::BORDER_DEPTH_KM),
        ("lookup.TZ_SEARCH_KM", c::TZ_SEARCH_KM),
        ("lookup.CITY_RADIUS_KM", c::CITY_RADIUS_KM),
        ("lookup.CITY_SCORE_ALPHA", c::CITY_SCORE_ALPHA),
        ("lookup.CITY_SCORE_D0_KM", c::CITY_SCORE_D0_KM),
        ("lookup.CITY_MIN_POPULATION", c::CITY_MIN_POPULATION),
        ("lookup.CITY_OTHER_ADMIN1_FACTOR", c::CITY_OTHER_ADMIN1_FACTOR),
        ("lookup.NOTABLE_POPULATION", c::NOTABLE_POPULATION),
        ("lookup.OFFSHORE_LABEL_KM", c::OFFSHORE_LABEL_KM),
        ("water.SEA_SHORE_MARGIN_KM", c::SEA_SHORE_MARGIN_KM),
        (
            "water.LAKE_SHORE_MARGIN_DEFAULT_KM",
            c::LAKE_SHORE_MARGIN_DEFAULT_KM,
        ),
        ("water.MARINE_SNAP_KM", c::MARINE_SNAP_KM),
        ("water.SEA_NEAR_KM", c::SEA_NEAR_KM),
        ("water.RIVER_NEAR_KM", c::RIVER_NEAR_KM),
        ("water.SEA_SURFACE_M", c::SEA_SURFACE_M),
        ("water.ELEVATION_NULL_BELOW_M", c::ELEVATION_NULL_BELOW_M),
        ("water.OVER_HEIGHT_M", c::WATER_OVER_HEIGHT_M),
        ("water.AIRBORNE_M", c::WATER_AIRBORNE_M),
    ] {
        d.set_item(k, v)?;
    }
    for (k, v) in [
        ("lookup.AIRPORT_CANDIDATES", c::AIRPORT_CANDIDATES),
        ("postal.NEIGHBOURS", c::POSTAL_NEIGHBOURS),
        ("notable.MAX_NEAR", c::NOTABLE_MAX_NEAR),
        ("notable.NEIGHBOURS", c::NOTABLE_NEIGHBOURS),
        ("parks.POINT_NEIGHBOURS", c::PARK_POINT_NEIGHBOURS),
        ("parks.MAX_NEAR", c::PARKS_MAX_NEAR),
    ] {
        d.set_item(k, v)?;
    }
    for (k, v) in [
        ("lookup.AIRPORT_AT_KM", &c::AIRPORT_AT_KM),
        ("lookup.AIRPORT_WEIGHT", &c::AIRPORT_WEIGHT),
        ("water.LAKE_SHORE_MARGIN_KM", &c::LAKE_SHORE_MARGIN_KM),
    ] {
        d.set_item(k, v.iter().copied().collect::<std::collections::BTreeMap<_, _>>())?;
    }
    d.set_item(
        "notable.NEAR_KM_BY_FAME",
        c::NOTABLE_NEAR_KM_BY_FAME.map(|(a, b)| vec![a, b]),
    )?;
    d.set_item("water.LAKE_NEAR_KM", c::LAKE_NEAR_KM.map(|(a, b)| vec![a, b]))?;
    d.set_item("notable.NOT_NEAR", c::NOTABLE_NOT_NEAR)?;
    d.set_item("water.LAKE_LAYERS", c::LAKE_LAYERS)?;
    d.set_item("lookup.CITY_CANDIDATES", c::CITY_CANDIDATES)?;
    d.set_item("lookup.COMPASS_POINTS", c::COMPASS_POINTS)?;
    d.set_item("lookup.MATCH_WITHIN_RULES", c::MATCH_WITHIN_RULES)?;
    d.set_item("parks.LABEL_MAX_TIER", c::PARK_LABEL_MAX_TIER)?;
    d.set_item("parks.LABEL_SKIP_DESIGNATIONS", c::PARK_LABEL_SKIP_DESIGNATIONS)?;
    d.set_item("parks.LABEL_LOCAL_KM", c::PARK_LABEL_LOCAL_KM)?;
    d.set_item("water.THE_TYPES", c::WATER_THE_TYPES)?;
    d.set_item("naming.OFFICE_SOURCES", c::OFFICE_SOURCES)?;
    d.set_item("water.THE_SUFFIXES", c::WATER_THE_SUFFIXES)?;
    d.set_item("water.THE_PREFIXES", c::WATER_THE_PREFIXES)?;
    d.set_item("lookup.NOTABLE_CANDIDATES", c::NOTABLE_CANDIDATES)?;
    d.set_item(
        "lookup.CITY_EXCLUDED_FEATURE_CODES",
        c::CITY_EXCLUDED_FEATURE_CODES.to_vec(),
    )?;
    Ok(d)
}

#[pymethods]
impl Engine {
    /// `country_names`: the countries layer's Place names per row (the Results' labels read
    /// them); None: the engine's own (`country_names()`, the ISO short names).
    #[new]
    /// The worldviews come from the packs' worldview tables, else the built-in ones.
    #[pyo3(signature = (packs, naming_tables=None, country_names=None))]
    fn new(
        py: Python<'_>,
        packs: Vec<PyRef<'_, Pack>>,
        naming_tables: Option<&Bound<'_, PyAny>>,
        country_names: Option<Vec<String>>,
    ) -> PyResult<Self> {
        let packs = packs.iter().map(|p| Arc::clone(&p.inner)).collect();
        let tables = self::naming_tables(naming_tables)?;
        let mut inner = py.detach(|| Inner::new(packs, tables)).map_err(py_err)?;
        inner.country_names = country_names.unwrap_or_default();
        Ok(Self {
            inner: Arc::new(inner),
        })
    }

    /// A worldview order's entries, normalised ("ind" -> "IN"), and those that name a view the
    /// packs don't have (a lookup skips them).
    fn worldview_order(&self, order: Vec<String>) -> PyResult<(Vec<String>, Vec<String>)> {
        let views = self.inner.admin.worldviews.as_ref();
        let out = order_entries(views, &order).map_err(PyValueError::new_err)?;
        let missing = |v: &&String| {
            let special = [DE_FACTO, DISPUTED].contains(&v.as_str());
            !special && views.is_some_and(|w| !w.available.contains(&v.to_lowercase()))
        };
        let unknown = out.iter().filter(missing).cloned().collect();
        Ok((out, unknown))
    }

    /// The worldviews read from the countries layer (None without one): n, code, iso2, names,
    /// claimant_rows, row_of_iso2, row_of_adm0, available, has_areas.
    fn worldviews<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyDict>>> {
        let Some(wv) = &self.inner.admin.worldviews else {
            return Ok(None);
        };
        let d = PyDict::new(py);
        d.set_item("n", wv.n)?;
        d.set_item("code", &wv.code)?;
        d.set_item("iso2", &wv.iso2)?;
        d.set_item("names", &wv.names)?;
        d.set_item("claimant_rows", &wv.claimant_rows)?;
        d.set_item("row_of_iso2", &wv.row_of_iso2)?;
        d.set_item("row_of_adm0", &wv.row_of_adm0)?;
        d.set_item("available", &wv.available)?;
        d.set_item("has_areas", wv.areas.is_some())?;
        d.set_item("de_facto_row", arr(py, wv.de_facto_row.clone()))?;
        Ok(Some(d))
    }

    /// Per admin1 feature: its unit's countries row, the foreign country its ISO code names,
    /// whether it is never answered as it stands.
    fn admin1_tables<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let a = &self.inner.admin;
        let d = PyDict::new(py);
        d.set_item("country", arr(py, a.admin1_country.clone()))?;
        d.set_item("foreign", arr(py, a.admin1_foreign.clone()))?;
        d.set_item("unanswered", arr(py, a.admin1_unanswered.clone()))?;
        d.set_item("row_of_id", &a.admin1_row_of_id)?;
        Ok(d)
    }

    /// Country, disputed area, worldview and admin1 of each point: (cidx, cmode, area, csrc,
    /// view, applied, aidx, amode, foreign, own); csrc names the country pack's unit layer that
    /// decided the country (else None); own is {point: (code, stored name)} of the points whose
    /// admin1 is an official state the world pack doesn't have.
    fn admin_answer<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        order: Vec<String>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let order = Order::new(&order);
        let e = &self.inner;
        let a = py.detach(|| e.admin_answer(&order, &lat, &lon)).map_err(py_err)?;
        admin_tuple(py, e, &order, a)
    }

    /// The Results of a batch of distinct points (crates/placewise-engine, Engine::results):
    /// (places, fields, regions, within, near, airport, water, tz, disputed, sources, labels,
    /// matches). `places`: the Places to make, [(layer key, row, make)], make "" (the layer's
    /// Place), "sublocality", "borough" or "office"; then per point: `fields` the place index of
    /// each of country, admin1, admin2, city, locality, sublocality, borough, postal (-1: none);
    /// `regions` and `within` tuples of place indexes; `near` a tuple of (place, relation, km,
    /// bearing or None, compass or None), `airport` and `water` one or None; `tz` a zone or None;
    /// `disputed` (cidx, area, aidx, foreign, applied) on land, else None; `sources` a dict;
    /// `labels` a str; `matches` a tuple of (field, relation, km or None, derived, accuracy or None). `altitude`: metres
    /// above mean sea level per point (NaN: unknown); `names`: how Places are named (None: `local`).
    #[pyo3(signature = (lat, lon, altitude, order, near, everything, parks, settings, names=None))]
    #[allow(clippy::too_many_arguments, clippy::type_complexity)]
    fn results<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        altitude: Option<F64s<'py>>,
        order: Vec<String>,
        near: bool,
        everything: bool,
        parks: bool,
        settings: PyRef<'py, results::LookupSettings>,
        names: Option<PyRef<'py, NamePrefs>>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let default = Prefs::default();
        let prefs = names.as_ref().map_or(&default, |n| &n.inner);
        results::results(
            py,
            &self.inner,
            lat,
            lon,
            altitude,
            order,
            near,
            everything,
            parks,
            &settings,
            prefs,
        )
    }

    /// The answers of areas, (answer, straddles, distances, at, why), the answer as
    /// `results` gives it for one point per area (the uniform fields only), `straddles` a tuple of
    /// field names per area, `distances` per area a dict of "airport", "water", "near.<k>" to
    /// (least, greatest) km, `at` the points looked up per area, `why` per part of each area the
    /// (stage, reason) of each stage that could not be proven (docs/area-lookup.md). `effects`:
    /// the (fields, Area) an override hook may change, None for every field or anywhere, which
    /// straddle.
    #[pyo3(signature = (areas, order, near, parks, settings, names=None, effects=Vec::new()))]
    #[allow(clippy::too_many_arguments, clippy::type_complexity)]
    fn results_area<'py>(
        &self,
        py: Python<'py>,
        areas: Vec<PyRef<'py, Area>>,
        order: Vec<String>,
        near: bool,
        parks: bool,
        settings: PyRef<'py, results::LookupSettings>,
        names: Option<PyRef<'py, NamePrefs>>,
        effects: Vec<results::DeclaredEffect<'py>>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let default = Prefs::default();
        let prefs = names.as_ref().map_or(&default, |n| &n.inner);
        results::results_area(
            py,
            &self.inner,
            areas,
            order,
            near,
            parks,
            &settings,
            prefs,
            effects,
        )
    }

    /// The Places of (layer key, row, make, at) specs, made by the engine's makers and named
    /// with `prefs` (None: the stored names) in the languages of `at`, the (layer key, row) of
    /// the point's admin 1 or country (None: the row's own): (id, name, kind, point, bbox, tier,
    /// codes, aliases, source, type, name_en, names) each.
    #[pyo3(signature = (specs, prefs=None))]
    fn places<'py>(
        &self,
        py: Python<'py>,
        specs: Vec<crate::places::Spec>,
        prefs: Option<PyRef<'py, NamePrefs>>,
    ) -> PyResult<Bound<'py, PyList>> {
        crate::places::places(py, &self.inner, specs, prefs.as_ref().map(|p| &p.inner))
    }

    /// The countries layer's Place names per row ([] without the layer).
    fn country_names(&self, py: Python<'_>) -> PyResult<Vec<String>> {
        py.detach(|| self.inner.country_names()).map_err(py_err)
    }

    /// Whether any pack has names tables (#14).
    fn has_names(&self) -> bool {
        self.inner.names.any()
    }

    /// The names of rows of layer `layer_key` ("<pack>/<layer>") resolved with `prefs`: per row
    /// (name or None for the stored name, name_en or None, [(text, tag, kind, source)]); None
    /// when the layer has no names table or no such layer is open.
    #[pyo3(signature = (layer_key, rows, prefs=None))]
    #[allow(clippy::type_complexity)]
    fn place_names(
        &self,
        py: Python<'_>,
        layer_key: &str,
        rows: Vec<usize>,
        prefs: Option<PyRef<'_, NamePrefs>>,
    ) -> PyResult<
        Option<
            Vec<(
                Option<String>,
                Option<String>,
                Vec<(String, String, String, String)>,
            )>,
        >,
    > {
        let default = Prefs::default();
        let prefs = prefs.as_ref().map_or(&default, |n| &n.inner);
        let e = &self.inner;
        let Some(id) = e.catalog.by_key(layer_key) else {
            return Ok(None);
        };
        py.detach(|| {
            if !e.names.has(&e.catalog, id)? {
                return Ok(None);
            }
            let count = e.catalog.count(id);
            let mut out = Vec::with_capacity(rows.len());
            for r in rows {
                if r >= count {
                    return Err(placewise_pack::Error::NotFound(format!(
                        "{layer_key}: no row {r}"
                    )));
                }
                let n = e
                    .place_names(id, r, prefs)?
                    .unwrap_or(placewise_engine::names::PlaceNames {
                        name: None,
                        name_en: None,
                        names: Vec::new(),
                    });
                out.push((n.name, n.name_en, n.names));
            }
            Ok(Some(out))
        })
        .map_err(py_err)
    }

    /// Whether any country pack's units can correct the country (crates/placewise-engine,
    /// borders.rs).
    fn has_borders(&self) -> bool {
        !self.inner.borders.is_empty()
    }

    /// The country packs' units applied to a handmade answer (cidx, cmode, area per point):
    /// (cidx, cmode, csrc). For tests of the rule's edges.
    #[allow(clippy::type_complexity)]
    fn borders_answer<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        cidx: I64s<'py>,
        cmode: &Bound<'py, PyAny>,
        area: I64s<'py>,
    ) -> PyResult<(Bound<'py, PyArray1<i64>>, Bound<'py, PyList>, Bound<'py, PyList>)> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let mut a = AdminAnswer::new(lat.len());
        a.cidx = values(&cidx).into_owned();
        a.cmode = rules(cmode)?;
        a.area = values(&area).into_owned();
        for n in [a.cidx.len(), a.cmode.len(), a.area.len()] {
            same_length(lat.len(), n)?;
        }
        let e = &self.inner;
        py.detach(|| e.borders.answer(&e.catalog, &e.admin, &mut a, &lat, &lon))
            .map_err(py_err)?;
        let csrc: Vec<Option<&str>> = a.csrc.iter().map(|s| s.map(|id| e.catalog.key(id))).collect();
        Ok((
            arr(py, a.cidx),
            PyList::new(py, rule_names(&a.cmode))?,
            PyList::new(py, csrc)?,
        ))
    }

    #[allow(clippy::type_complexity)]
    /// Per point (country polygon, disputed area or -1, admin1 row or -1): the row the order
    /// reports it as (-1: none) and the order entry that decided.
    #[pyo3(signature = (order, cidx, area, aidx=None))]
    fn worldview_answer<'py>(
        &self,
        py: Python<'py>,
        order: Vec<String>,
        cidx: I64s<'py>,
        area: I64s<'py>,
        aidx: Option<I64s<'py>>,
    ) -> PyResult<Option<(Bound<'py, PyArray1<i64>>, Bound<'py, PyList>)>> {
        let admin = &self.inner.admin;
        let Some(wv) = admin.worldviews.as_ref() else {
            return Ok(None);
        };
        let (cidx, area) = (values(&cidx), values(&area));
        same_length(cidx.len(), area.len())?;
        let aidx: Vec<i64> = match &aidx {
            Some(a) => values(a).to_vec(),
            None => vec![-1; cidx.len()],
        };
        same_length(cidx.len(), aidx.len())?;
        let subs: Vec<_> = aidx
            .iter()
            .map(|&a| {
                usize::try_from(a)
                    .ok()
                    .and_then(|r| admin.subs.get(&r).map(|f| (r, f)))
            })
            .collect();
        let order = Order::new(&order);
        let (rows, applied) = wv.answer(&order, &cidx, &area, &subs);
        let applied: Vec<&str> = applied.iter().map(|&k| order.label(k)).collect();
        Ok(Some((arr(py, rows), PyList::new(py, applied)?)))
    }

    /// The keys of the `postal` layers the engine answers from (world-postal's, or the regional
    /// postal packs'), in catalogue order; empty when there is none.
    fn postal_layers(&self) -> PyResult<Vec<String>> {
        let e = &self.inner;
        Ok(e.postal().map_err(py_err)?.map_or_else(Vec::new, |p| {
            p.parts
                .iter()
                .map(|part| e.catalog.key(part.layer).to_string())
                .collect()
        }))
    }

    /// The park layers: [(key, is a point layer)], in the engine's order.
    fn park_layers(&self) -> PyResult<Vec<(String, bool)>> {
        let e = &self.inner;
        Ok(match e.parks().map_err(py_err)? {
            Some(p) => p
                .layers
                .iter()
                .map(|l| (e.catalog.key(l.layer).to_string(), l.point))
                .collect(),
            None => Vec::new(),
        })
    }

    /// The water layers' keys by name ({} without any).
    fn water_layers<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        use placewise_engine::consts::{LAKES, MARINE, RESERVOIRS, RIVERS};
        let e = &self.inner;
        let d = PyDict::new(py);
        if e.water().map_err(py_err)?.is_some() {
            for name in [MARINE, LAKES, RESERVOIRS, RIVERS] {
                if let Some(id) = e.catalog.first(name) {
                    d.set_item(name, e.catalog.key(id))?;
                }
            }
        }
        Ok(d)
    }

    /// Whether some pack has notable places (the world-notable pack's layer).
    fn has_notable(&self) -> PyResult<bool> {
        Ok(self.inner.notable().map_err(py_err)?.is_some())
    }

    /// Per country polygon, the row the order reports it as (-1: none).
    fn resolve<'py>(&self, py: Python<'py>, order: Vec<String>) -> Option<Bound<'py, PyArray1<i64>>> {
        let wv = self.inner.admin.worldviews.as_ref()?;
        Some(arr(py, wv.resolve(&Order::new(&order))))
    }

    /// What a point's Disputed says: (name, claimants sorted, administered_by or "",
    /// [(view, code)], [(view, name)], decision or None), or None. `sub`: the admin1 row whose
    /// worldview entries decide (-1: none); `admin1_name` names it (else admin1 `ai` when the
    /// dispute is an admin1's foreign code). With `prefs` and names tables, `name` is the view's
    /// name in the languages they list where the worldview tables have one ("藏南" under CN for
    /// zh-Hans), `local` those of admin1 row `ai` (else countries row `ci`); else its English.
    #[allow(clippy::type_complexity, clippy::too_many_arguments)]
    #[pyo3(signature = (ci, area, sub, foreign, applied, admin1_name, ai=-1, prefs=None))]
    fn disputed(
        &self,
        ci: i64,
        area: i64,
        sub: i64,
        foreign: i64,
        applied: &str,
        admin1_name: String,
        ai: i64,
        prefs: Option<PyRef<'_, NamePrefs>>,
    ) -> PyResult<
        Option<(
            String,
            Vec<String>,
            String,
            Vec<(String, String)>,
            Vec<(String, String)>,
            Option<String>,
        )>,
    > {
        let e = &self.inner;
        let Some(mut d) = e.admin.disputed(ci, area, sub, foreign, applied, || admin1_name) else {
            return Ok(None);
        };
        if let (Some(prefs), false) = (prefs, d.languages.is_empty()) {
            let row = |layer: Option<placewise_engine::catalog::LayerId>, r: i64| {
                layer.zip(usize::try_from(r).ok())
            };
            let anchor = row(e.admin.admin1, ai).or_else(|| row(e.admin.countries, ci));
            let over: Vec<(&str, &str)> = d
                .languages
                .iter()
                .map(|(t, s)| (t.as_str(), s.as_str()))
                .collect();
            if let Some(n) = e
                .names
                .resolve_over(&e.catalog, anchor, &prefs.inner, &over)
                .map_err(py_err)?
            {
                d.name = n;
            }
        }
        Ok(Some((
            d.name,
            d.claimants.into_iter().collect(),
            d.administered_by,
            d.views,
            d.names,
            d.decision,
        )))
    }

    /// View-only admin-1 unit `k` of the worldview tables (a Place made "unit:<k>"): (id, name,
    /// the countries row id of its country).
    fn view_unit(&self, k: usize) -> Option<(String, String, String)> {
        let wv = self.inner.admin.worldviews.as_ref()?;
        let u = wv.tables.units.get(k)?;
        Some((u.id.clone(), u.name.clone(), u.country.clone()))
    }

    /// Name entry `k` of the worldview tables (a Place made "name:<k>"): (text, view, decision).
    fn view_name(&self, k: usize) -> Option<(String, String, String)> {
        let wv = self.inner.admin.worldviews.as_ref()?;
        let n = wv.tables.names.get(k)?;
        let view = wv.tables.views.get(n.view as usize).cloned().unwrap_or_default();
        Some((n.text.clone(), view, wv.tables.decision(n.decision).to_string()))
    }

    /// The worldview tables in force: {"builtin": bool, "views": [...], "decisions": [...],
    /// "units": [(id, name, country)]}.
    fn worldview_tables<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyDict>>> {
        let Some(wv) = self.inner.admin.worldviews.as_ref() else {
            return Ok(None);
        };
        let t = &wv.tables;
        let d = PyDict::new(py);
        d.set_item("builtin", t.builtin)?;
        d.set_item("views", t.view_codes())?;
        d.set_item("decisions", &t.decisions)?;
        let units: Vec<(String, String, String)> = t
            .units
            .iter()
            .map(|u| (u.id.clone(), u.name.clone(), u.country.clone()))
            .collect();
        d.set_item("units", units)?;
        Ok(Some(d))
    }
}

/// The admin answer as admin_answer returns it.
fn admin_tuple<'py>(
    py: Python<'py>,
    e: &Inner,
    order: &Order,
    a: AdminAnswer,
) -> PyResult<Bound<'py, PyTuple>> {
    let csrc: Vec<Option<&str>> = a.csrc.iter().map(|s| s.map(|id| e.catalog.key(id))).collect();
    let applied: Vec<&str> = a.applied.iter().map(|&k| order.label(k)).collect();
    let own = PyDict::new(py);
    if (0..a.len()).any(|i| a.own_state(i).is_some()) {
        let named = e.admin1_named(&a).map_err(py_err)?;
        for (i, s) in named.into_iter().enumerate() {
            if a.own_state(i).is_some() {
                own.set_item(i, (s.code, s.name))?;
            }
        }
    }
    (
        arr(py, a.cidx),
        PyList::new(py, rule_names(&a.cmode))?,
        arr(py, a.area),
        PyList::new(py, csrc)?,
        arr(py, a.view),
        PyList::new(py, applied)?,
        arr(py, a.aidx),
        PyList::new(py, rule_names(&a.amode))?,
        arr(py, a.foreign),
        own,
    )
        .into_pyobject(py)
}
