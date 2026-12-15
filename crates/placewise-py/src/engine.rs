//! `placewise._core.Engine`: the reverse-lookup engine (`placewise-engine`) over memory-mapped
//! packs, NumPy arrays in and out, the GIL released while it runs.

use std::sync::Arc;

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_engine::answer::{Admin as AdminAnswer, Rule};
use placewise_engine::naming::{FIELDS, Named, Tables as NamingTables};
use placewise_engine::worldview::{Curated, Order};
use placewise_engine::{Core, Options};
use placewise_pack::DirContainer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

use crate::files::DirFiles;
use crate::nearby;
use crate::pack::{Pack, py_err, same_length, values};
use crate::results;

pub(crate) type Inner = placewise_engine::Engine<DirContainer<DirFiles>>;
type I64s<'py> = PyReadonlyArray1<'py, i64>;
type F64s<'py> = PyReadonlyArray1<'py, f64>;

/// The engine over a set of packs (in the Geocoder's order).
#[pyclass(frozen, module = "placewise._core")]
pub struct Engine {
    inner: Arc<Inner>,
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

type Tables = Vec<(String, Vec<(String, String)>)>;

fn tables(obj: &Bound<'_, PyAny>) -> PyResult<Tables> {
    items(obj)?
        .into_iter()
        .map(|(k, v)| Ok((k.extract()?, pairs(&v)?)))
        .collect()
}

fn curated(obj: &Bound<'_, PyAny>) -> PyResult<Curated> {
    let mut holders: Vec<String> = obj
        .get_item("unflagged_holders")?
        .try_iter()?
        .map(|v| v?.extract())
        .collect::<PyResult<_>>()?;
    holders.sort();
    Ok(Curated {
        de_facto_units: pairs(&obj.get_item("de_facto_units")?)?,
        unflagged_holders: holders,
        view_units: tables(&obj.get_item("view_units")?)?,
        view_admin1: tables(&obj.get_item("view_admin1")?)?,
        view_area_names: tables(&obj.get_item("view_area_names")?)?,
    })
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
        ("naming.USA_STATES", c::USA_STATES),
        ("naming.CAN_PROVINCES", c::CAN_PROVINCES),
        ("worldviews.IND_VIEW_ONLY", c::IND_VIEW_ONLY),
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
    ] {
        d.set_item(k, v)?;
    }
    d.set_item("lookup.VIEW_COLUMN", format!("{}{{view}}", c::VIEW_COLUMN_PREFIX))?;
    for (k, v) in [
        ("lookup.TERRITORIAL_KM", c::TERRITORIAL_KM),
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
    d.set_item("water.THE_TYPES", c::WATER_THE_TYPES)?;
    d.set_item("water.THE_SUFFIXES", c::WATER_THE_SUFFIXES)?;
    d.set_item("water.THE_PREFIXES", c::WATER_THE_PREFIXES)?;
    d.set_item("lookup.NOTABLE_CANDIDATES", c::NOTABLE_CANDIDATES)?;
    d.set_item(
        "lookup.CITY_EXCLUDED_FEATURE_CODES",
        c::CITY_EXCLUDED_FEATURE_CODES.to_vec(),
    )?;
    Ok(d)
}

/// `Curated::default()` as a dict of the shape the Engine takes.
#[pyfunction]
pub fn engine_curated_defaults(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let c = Curated::default();
    let d = PyDict::new(py);
    let table = |t: &Tables| -> PyResult<Bound<'_, PyDict>> {
        let out = PyDict::new(py);
        for (k, v) in t {
            let inner = PyDict::new(py);
            for (a, b) in v {
                inner.set_item(a, b)?;
            }
            out.set_item(k, inner)?;
        }
        Ok(out)
    };
    let units = PyDict::new(py);
    for (a, b) in &c.de_facto_units {
        units.set_item(a, b)?;
    }
    d.set_item("de_facto_units", units)?;
    d.set_item("unflagged_holders", &c.unflagged_holders)?;
    d.set_item("view_units", table(&c.view_units)?)?;
    d.set_item("view_admin1", table(&c.view_admin1)?)?;
    d.set_item("view_area_names", table(&c.view_area_names)?)?;
    Ok(d)
}

#[pymethods]
impl Engine {
    /// `country_names`: the countries layer's Place names per row (the Results' labels read
    /// them); None: the layer's own.
    #[new]
    #[pyo3(signature = (packs, curated_tables, naming_tables=None, country_names=None))]
    fn new(
        py: Python<'_>,
        packs: Vec<PyRef<'_, Pack>>,
        curated_tables: &Bound<'_, PyAny>,
        naming_tables: Option<&Bound<'_, PyAny>>,
        country_names: Option<Vec<String>>,
    ) -> PyResult<Self> {
        let packs = packs.iter().map(|p| Arc::clone(&p.inner)).collect();
        let curated = curated(curated_tables)?;
        let tables = self::naming_tables(naming_tables)?;
        let mut inner = py
            .detach(|| Inner::new(packs, &curated, tables))
            .map_err(py_err)?;
        inner.country_names = country_names.unwrap_or_default();
        Ok(Self {
            inner: Arc::new(inner),
        })
    }

    /// The worldviews read from the countries layer (None without one): n, code, iso2, names,
    /// claimant_rows, row_of_iso2, row_of_adm0, iso3_to_iso2, available, has_areas.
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
        d.set_item("iso3_to_iso2", &wv.iso3_to_iso2)?;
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
    /// view, applied, aidx, amode, foreign); csrc names the country pack's unit layer that
    /// decided the country (else None).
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

    /// Every step of a lookup up to the names (crates/placewise-engine, Engine::lookup): a dict
    /// of "admin" (as admin_answer), "tz_zone" and "tz_source" (with `everything` and zones),
    /// the cities' arrays (as `cities`), the towns' ("town", "town_place", "town_city",
    /// "town_locality") and "named" (see `named_dict`).
    #[allow(clippy::too_many_arguments)]
    fn lookup<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        order: Vec<String>,
        near: bool,
        near_km: f64,
        k_notable: usize,
        everything: bool,
    ) -> PyResult<Bound<'py, PyDict>> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let order = Order::new(&order);
        let e = &self.inner;
        let opt = Options {
            near,
            near_km,
            k_notable,
            everything,
        };
        let core: Core = py.detach(|| e.lookup(&order, &lat, &lon, opt)).map_err(py_err)?;
        let d = PyDict::new(py);
        d.set_item("admin", admin_tuple(py, e, &order, core.admin)?)?;
        if let Some(z) = core.zones {
            let zone: Vec<Option<String>> = z.zone.into_iter().map(|z| z.map(|z| z.to_string())).collect();
            let source: Vec<Option<String>> = z.source.into_iter().map(|s| s.map(|s| s.text())).collect();
            d.set_item("tz_zone", zone)?;
            d.set_item("tz_source", source)?;
        }
        if let Some(c) = core.cities {
            d.set_item("city", arr(py, c.city))?;
            d.set_item("city_km", arr(py, c.city_km))?;
            d.set_item("tz", arr(py, c.tz))?;
            d.set_item("local", arr(py, c.local))?;
            d.set_item("local_km", arr(py, c.local_km))?;
            d.set_item("notable", arr(py, c.notable))?;
            d.set_item("notable_km", arr(py, c.notable_km))?;
        }
        if let Some(t) = core.towns {
            d.set_item("town", arr(py, t.town))?;
            d.set_item("town_place", arr(py, t.place))?;
            d.set_item("town_city", arr(py, t.city))?;
            d.set_item("town_locality", arr(py, t.locality))?;
        }
        if let Some(named) = core.named {
            d.set_item("named", named_dict(py, e, named)?)?;
        }
        Ok(d)
    }

    /// The Results of a batch of distinct points (crates/placewise-engine, Engine::results):
    /// (places, fields, regions, within, near, airport, water, tz, disputed, sources, labels,
    /// matches). `places`: the Places to make, [(layer key, row, make)], make "" (the layer's
    /// Place), "sublocality", "borough" or "office"; then per point: `fields` the place index of
    /// each of country, admin1, admin2, city, locality, sublocality, borough, postal (-1: none);
    /// `regions` and `within` tuples of place indexes; `near` a tuple of (place, relation, km,
    /// bearing or None, compass or None), `airport` and `water` one or None; `tz` a zone or None;
    /// `disputed` (cidx, area, aidx, foreign, applied) on land, else None; `sources` a dict;
    /// `labels` a str; `matches` a tuple of (field, relation, km or None). `altitude`: metres
    /// above mean sea level per point (NaN: unknown); `park_names` (named, key_rows, key_ids) as
    /// `parks` takes them, needed for parks.
    #[pyo3(signature = (lat, lon, altitude, order, near, everything, parks, settings, park_names=None))]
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
        park_names: Option<(Vec<PyReadonlyArray1<'py, bool>>, Vec<I64s<'py>>, Vec<I64s<'py>>)>,
    ) -> PyResult<Bound<'py, PyTuple>> {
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
            park_names,
        )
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

    /// The world-postal pack's `postal` layer key, or None.
    fn postal_layer(&self) -> PyResult<Option<String>> {
        nearby::postal_layer(&self.inner)
    }

    /// World postcodes: (row, km) per point, -1 and inf where none or not `todo`; None without
    /// the layer. `iso2`: the country each point is reported in.
    fn postal<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        iso2: Vec<String>,
        todo: PyReadonlyArray1<'py, bool>,
    ) -> PyResult<Option<Bound<'py, PyTuple>>> {
        nearby::postal(py, &self.inner, lat, lon, iso2, todo)
    }

    /// The airport of each point: (row, km, at), -1 and inf where none; None without airports.
    fn airports<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        reach_km: f64,
        large_km: f64,
        scheduled_only: bool,
    ) -> PyResult<Option<Bound<'py, PyTuple>>> {
        nearby::airports(py, &self.inner, lat, lon, reach_km, large_km, scheduled_only)
    }

    /// The park layers: [(key, is a point layer)], in the order parks() indexes them.
    fn park_layers(&self) -> PyResult<Vec<(String, bool)>> {
        nearby::park_layers(&self.inner)
    }

    /// Parks within and near each point (crates/placewise-engine, parks.rs): ((count, layer,
    /// row), (count, layer, row, km)), flat; None without park layers. Per park layer: `named`,
    /// one flag per row; (`key_rows`, `key_ids`), the folded names each row goes by.
    #[allow(clippy::too_many_arguments)]
    fn parks<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        near: bool,
        tier_km: Vec<f64>,
        named: Vec<PyReadonlyArray1<'py, bool>>,
        key_rows: Vec<I64s<'py>>,
        key_ids: Vec<I64s<'py>>,
    ) -> PyResult<Option<Bound<'py, PyTuple>>> {
        nearby::parks(py, &self.inner, lat, lon, near, tier_km, named, key_rows, key_ids)
    }

    /// The water layers' keys by name ({} without any).
    fn water_layers<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        nearby::water_layers(py, &self.inner)
    }

    /// The water each point is on and beside (crates/placewise-engine, water.rs), or None
    /// without water layers. `water_km`, `at_lat`, `at_lon`: offshore()'s answer.
    #[allow(clippy::too_many_arguments)]
    fn water<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        cmode: &Bound<'py, PyAny>,
        water_km: F64s<'py>,
        at_lat: F64s<'py>,
        at_lon: F64s<'py>,
    ) -> PyResult<Option<Bound<'py, PyDict>>> {
        nearby::water(py, &self.inner, lat, lon, cmode, water_km, at_lat, at_lon)
    }

    /// Whether some pack has notable places (the world-notable pack's layer).
    fn has_notable(&self) -> PyResult<bool> {
        Ok(self.inner.notable().map_err(py_err)?.is_some())
    }

    /// Notable places near each point: (count, key, row, km), flat, nearest first; None
    /// without a notable layer.
    fn notable<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
    ) -> PyResult<Option<Bound<'py, PyTuple>>> {
        nearby::notable(py, &self.inner, lat, lon)
    }

    /// Per country polygon, the row the order reports it as (-1: none).
    fn resolve<'py>(&self, py: Python<'py>, order: Vec<String>) -> Option<Bound<'py, PyArray1<i64>>> {
        let wv = self.inner.admin.worldviews.as_ref()?;
        Some(arr(py, wv.resolve(&Order::new(&order))))
    }

    /// Far offshore, the nearest country's boundary: (row, km, lat, lon) per point.
    #[allow(clippy::type_complexity)]
    fn offshore<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        cidx: I64s<'py>,
    ) -> PyResult<(
        Bound<'py, PyArray1<i64>>,
        Bound<'py, PyArray1<f64>>,
        Bound<'py, PyArray1<f64>>,
        Bound<'py, PyArray1<f64>>,
    )> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let mut a = AdminAnswer::new(lat.len());
        a.cidx = values(&cidx).into_owned();
        same_length(lat.len(), a.cidx.len())?;
        let e = &self.inner;
        let o = py
            .detach(|| e.admin.offshore(&e.catalog, &a, &lat, &lon))
            .map_err(py_err)?;
        let (at_lat, at_lon) = o.water_at.into_iter().unzip();
        Ok((
            arr(py, o.water),
            arr(py, o.water_km),
            arr(py, at_lat),
            arr(py, at_lon),
        ))
    }

    /// What a point's Disputed says: (name, claimants sorted, administered_by, [(view, code)]),
    /// or None. `admin1_name` names admin1 `ai` when the dispute is an admin1's foreign code.
    #[allow(clippy::type_complexity)]
    fn disputed(
        &self,
        ci: i64,
        area: i64,
        foreign: i64,
        applied: &str,
        admin1_name: String,
    ) -> Option<(String, Vec<String>, String, Vec<(String, String)>)> {
        let d = self
            .inner
            .admin
            .disputed(ci, area, foreign, applied, || admin1_name)?;
        Some((
            d.name,
            d.claimants.into_iter().collect(),
            d.administered_by,
            d.views,
        ))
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
    )
        .into_pyobject(py)
}

/// The naming rules' answer: per field (FIELDS), a list per point of None or (layer key, row,
/// make, rule) — make "" (the layer's Place), "sublocality", "borough" or "office"; "answered"
/// (bool per point), "admin1" (the corrected admin1's source or None), "regions" (a list of
/// (key, row) per point, unsorted, or None) and "city_km" (NaN for none).
fn named_dict<'py>(py: Python<'py>, e: &Inner, named: Named) -> PyResult<Bound<'py, PyDict>> {
    let key = |id| e.catalog.key(id);
    let d = PyDict::new(py);
    for (f, picks) in FIELDS.iter().zip(named.fields) {
        let list: Vec<Option<(&str, usize, &str, &str)>> = picks
            .iter()
            .map(|p| {
                p.as_ref()
                    .map(|p| (key(p.layer), p.row, p.make.as_str(), p.rule.as_str()))
            })
            .collect();
        d.set_item(*f, list)?;
    }
    d.set_item("answered", arr(py, named.answered))?;
    let admin1: Vec<Option<String>> = named
        .admin1
        .iter()
        .map(|s| s.map(|(id, rule)| format!("{}:{}", key(id), rule.as_str())))
        .collect();
    d.set_item("admin1", admin1)?;
    let regions: Vec<Option<Vec<(&str, usize)>>> = named
        .regions
        .iter()
        .map(|r| (!r.is_empty()).then(|| r.iter().map(|&(id, row)| (key(id), row)).collect()))
        .collect();
    d.set_item("regions", regions)?;
    d.set_item(
        "city_km",
        arr(py, named.city_km.iter().map(|k| k.unwrap_or(f64::NAN)).collect()),
    )?;
    Ok(d)
}
