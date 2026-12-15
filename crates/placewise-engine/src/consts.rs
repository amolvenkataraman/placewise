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
