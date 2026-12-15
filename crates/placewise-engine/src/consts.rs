//! Fixed values of the lookup rules. They mirror `placewise.constants` (lookup, naming, water,
//! parks, notable, postal, towns); `tests/engine/test_engine_constants.py` checks the two agree.

/// Metres in a nautical mile.
const NMI_M: f64 = 1852.0;

// layers the lookup reads from a pack, by name
pub const COUNTRIES: &str = "countries";
pub const ADMIN1: &str = "admin1";
pub const CITIES: &str = "cities";
pub const AIRPORTS: &str = "airports";
pub const WORLDVIEWS: &str = "worldviews";

/// 12 nautical miles, the territorial sea (UNCLOS art. 3).
pub const TERRITORIAL_KM: f64 = 12.0 * NMI_M / 1000.0;
/// 200 nautical miles, the exclusive economic zone: how far out `water` names the nearest country.
pub const WATER_SEARCH_KM: f64 = 200.0 * NMI_M / 1000.0;
/// A country pack's unit corrects Natural Earth's country only this far inside it.
pub const BORDER_DEPTH_KM: f64 = 0.05;
/// The id prefix of places named by an ISO code ("iso:US-NY").
pub const ISO_ID_PREFIX: &str = "iso:";

// worldviews: Natural Earth's per-view columns
pub const VIEW_COLUMN_PREFIX: &str = "adm0_a3_";
pub const NO_VIEW: &str = "-99";
pub const DE_FACTO: &str = "de_facto";
pub const DISPUTED: &str = "disputed";

// the country packs' layers (placewise.constants.naming)
pub const USA_COUNTIES: &str = "counties";
pub const USA_PLACES: &str = "places";
pub const USA_ZCTA: &str = "zcta";
pub const USA_CBSA: &str = "cbsa";
pub const USA_CSA: &str = "csa";
pub const USA_POSTAL_CITIES: &str = "postal_cities";
pub const USA_STATES: &str = "states";
pub const CAN_PROVINCES: &str = "provinces";
pub const CAN_DIVISIONS: &str = "cd";
pub const CAN_SUBDIVISIONS: &str = "csd";
pub const CAN_METROS: &str = "cma";
pub const CAN_FSA: &str = "fsa";
pub const CAN_NAMED: &str = "populated_places";
pub const IND_PINCODES: &str = "pincodes";
pub const IND_STATES: &str = "states";
pub const IND_DISTRICTS: &str = "districts";
pub const IND_CITIES: &str = "cities";
pub const IND_NEIGHBOURHOODS: &str = "neighbourhoods";
pub const REGIONS: &str = "regions";
/// The India pack's column flagging ground only India's view puts in India.
pub const IND_VIEW_ONLY: &str = "india_view_only";

/// Which country packs a pack is: the layers that mark it.
pub fn is_usa_pack<C: placewise_pack::Container>(cat: &crate::catalog::Catalog<C>, p: usize) -> bool {
    cat.has(p, USA_COUNTIES) && cat.has(p, USA_PLACES)
}

pub fn is_can_pack<C: placewise_pack::Container>(cat: &crate::catalog::Catalog<C>, p: usize) -> bool {
    cat.has(p, CAN_SUBDIVISIONS)
}

pub fn is_ind_pack<C: placewise_pack::Container>(cat: &crate::catalog::Catalog<C>, p: usize) -> bool {
    cat.has(p, IND_PINCODES)
}

// time zones (placewise.constants.lookup)
pub const TIMEZONES: &str = "timezones";
/// The zone column of the admin layers: "" no entry, TZ_NONE no zone, else zones joined by
/// TZ_SEPARATOR (the first is the default).
pub const TZ_FIELD: &str = "tz";
pub const TZ_NONE: &str = "-";
pub const TZ_SEPARATOR: &str = "|";
/// How far the nearest-city time-zone searches reach.
pub const TZ_SEARCH_KM: f64 = 3_000.0;

// the provisional city score and notable cities (placewise.constants.lookup)
pub const CITY_RADIUS_KM: f64 = 30.0;
pub const CITY_SCORE_ALPHA: f64 = 0.3;
pub const CITY_SCORE_D0_KM: f64 = 2.0;
pub const CITY_MIN_POPULATION: f64 = 1_000.0;
pub const CITY_OTHER_ADMIN1_FACTOR: f64 = 0.5;
pub const CITY_CANDIDATES: usize = 16;
/// GeoNames feature codes that are not towns of their own.
pub const CITY_EXCLUDED_FEATURE_CODES: [&str; 5] = ["PPLCH", "PPLH", "PPLQ", "PPLW", "PPLX"];
pub const NOTABLE_POPULATION: f64 = 50_000.0;
pub const NOTABLE_CANDIDATES: usize = 8;
/// Far offshore, the label names the best city within this.
pub const OFFSHORE_LABEL_KM: f64 = 100.0;
