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
/// The metro areas of any pack (naming::regions; placewise.constants.naming.METROS_LAYER)
pub const METROS_LAYER: &str = "metros";
/// The India pack's column flagging ground only India's view puts in India.
pub const IND_VIEW_ONLY: &str = "india_view_only";

/// The official admin 1 layer of any country's pack (states): a `country` column per row
/// (placewise.constants.naming.STATES_LAYER). The usa and ind packs' own `states` have none and go
/// by their packs' rules.
pub const STATES_LAYER: &str = "states";
/// How far from the official states a point still takes the nearest of them where the world pack's
/// admin 1 is one they replaced (a `replaces` column): the strips where Natural Earth's border runs
/// outside the country's own (placewise.constants.naming.REPLACED_KM).
pub const REPLACED_KM: f64 = 10.0;
/// The admin 2 layer of the country packs #25 and #24 add (naming::admin2): any pack, a `country`
/// column per row (placewise.constants.naming.ADMIN2_LAYER)
pub const ADMIN2_LAYER: &str = "admin2";
/// The admin 3 layer of the share-alike packs (naming::admin2, the same rules): any pack, a
/// `country` column per row (placewise.constants.naming.ADMIN3_LAYER)
pub const ADMIN3_LAYER: &str = "admin3";
/// The layer below admin 3, which only names the town (naming::municipal;
/// placewise.constants.naming.ADMIN4_LAYER)
pub const ADMIN4_LAYER: &str = "admin4";
/// The layer of towns drawn where a country publishes no borders (naming::municipal;
/// placewise.constants.naming.MUNICIPALITIES_LAYER)
pub const MUNICIPALITIES_LAYER: &str = "municipalities";
/// "1": the unit is the municipality people call their town.
pub const MUNICIPAL_FIELD: &str = "municipal";
/// How a unit's outline was made: METHOD_DERIVED, drawn from other data; else an official one.
pub const METHOD_FIELD: &str = "method";
pub const METHOD_DERIVED: &str = "derived";
/// The id of the world cities' row a municipal unit is, and of the city it is part of.
pub const GEONAMES_FIELD: &str = "geonames";
pub const CITY_GEONAMES_FIELD: &str = "city_geonames";
/// The id of another unit of the packs that is the city a municipal unit is part of, where the
/// world cities have no such place (Badung, for Kuta).
pub const CITY_UNIT_FIELD: &str = "city_unit";
/// The ids of the world cities' rows inside a municipal unit that are towns of their own, with a
/// government of their own (Pattaya in Bang Lamung), LIST_SEPARATOR between them.
pub const OWN_TOWNS_FIELD: &str = "own_towns";
/// The tags, LIST_SEPARATOR between them, of a unit's `name_<tag>` names that are its town's official
/// names, shown before the world pack's; "1": all of them.
pub const TOWN_NAMES_FIELD: &str = "town_names";
/// Between the values of a column that holds several.
pub const LIST_SEPARATOR: char = '|';
/// How often a derived unit was right where it was measured, in percent (`Place.codes`).
pub const ACCURACY_FIELD: &str = "accuracy";
/// A share-alike pack's name ends so (placewise.constants.packs.SHARE_ALIKE_SUFFIX): its admin 2
/// answers before a country pack's own, and a Result using it names its licence in `sources`
pub const SHARE_ALIKE_SUFFIX: &str = "-sa";
/// `Result.sources` key naming the licence(s) of the share-alike packs a Result used
pub const LICENCE_SOURCE: &str = "licence";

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

// airports (placewise.constants.lookup), by OurAirports `type`
pub const LARGE_AIRPORT: &str = "large_airport";
pub const MEDIUM_AIRPORT: &str = "medium_airport";
pub const SMALL_AIRPORT: &str = "small_airport";
/// The size a missing or unknown `type` reads as.
pub const AIRPORT_DEFAULT_TYPE: &str = MEDIUM_AIRPORT;
/// Within this of an airport's point, a point is AT it.
pub const AIRPORT_AT_KM: [(&str, f64); 3] =
    [(LARGE_AIRPORT, 2.5), (MEDIUM_AIRPORT, 1.0), (SMALL_AIRPORT, 0.5)];
/// NEAR: the smallest distance times its size's weight wins.
pub const AIRPORT_WEIGHT: [(&str, f64); 3] =
    [(LARGE_AIRPORT, 1.0), (MEDIUM_AIRPORT, 3.0), (SMALL_AIRPORT, 6.0)];
pub const AIRPORT_CANDIDATES: usize = 8;

// world postcodes (placewise.constants.postal)
pub const POSTAL: &str = "postal";
/// The layer of postcode areas (postal_areas.rs; placewise.constants.postal.AREAS_LAYER)
pub const POSTAL_AREAS_LAYER: &str = "postal_areas";
pub const POSTAL_NEIGHBOURS: usize = 8;

// notable places (placewise.constants.notable)
pub const NOTABLE: &str = "notable";
pub const NOTABLE_MAX_NEAR: usize = 3;
/// (lowest fame, km): the reach of each fame band, farthest first.
pub const NOTABLE_NEAR_KM_BY_FAME: [(f64, f64); 3] = [(0.99, 2.0), (0.9, 1.0), (0.0, 0.3)];
pub const NOTABLE_NEIGHBOURS: usize = 8;
/// Kinds never listed near (Result.airport names the airport).
pub const NOTABLE_NOT_NEAR: [&str; 1] = ["airport"];

// parks (placewise.constants.parks)
pub const PARKS_POLYGON_PREFIX: &str = "parks";
pub const PARK_POINTS: &str = "park_points";
pub const PARK_POINT_NEIGHBOURS: usize = 8;
pub const PARKS_MAX_NEAR: usize = 3;

// water (placewise.constants.water)
pub const MARINE: &str = "marine";
pub const LAKES: &str = "lakes";
pub const RESERVOIRS: &str = "reservoirs";
pub const RIVERS: &str = "rivers";
/// On or near a lake: lakes first, so a lake answers before a reservoir.
pub const LAKE_LAYERS: [&str; 2] = [LAKES, RESERVOIRS];
pub const SEA_SHORE_MARGIN_KM: f64 = 1.0;
/// On a lake: at least this far from its shore, by the row's `source`.
pub const LAKE_SHORE_MARGIN_KM: [(&str, f64); 3] = [("hydrolakes", 0.1), ("gdw", 0.1), ("naturalearth", 0.5)];
pub const LAKE_SHORE_MARGIN_DEFAULT_KM: f64 = 0.5;
pub const MARINE_SNAP_KM: f64 = 25.0;
pub const SEA_NEAR_KM: f64 = 5.0;
pub const RIVER_NEAR_KM: f64 = 2.0;
/// (smallest area km², km): how close a lake's shore must be to count as near.
pub const LAKE_NEAR_KM: [(f64, f64); 4] = [(10_000.0, 5.0), (100.0, 2.0), (10.0, 1.0), (0.0, 0.3)];
pub const SEA_SURFACE_M: f64 = 0.0;
/// The lakes' and reservoirs' surface column, and the sources' null below it.
pub const ELEVATION: &str = "elevation_m";
pub const ELEVATION_NULL_BELOW_M: f64 = -1_000.0;

// the Results (placewise.constants.lookup, .parks, .water, .worldviews)
/// The label far offshore, before its reference ("Offshore, 15 km S of Toronto").
pub const OFFSHORE_LABEL: &str = "Offshore";
/// The compass rose of bearings' words: "NE", not "ENE".
pub const COMPASS_POINTS: usize = 8;
/// `Result.sources["tz"]` beyond every territorial sea: the nautical zone of the longitude.
pub const TZ_NAUTICAL: &str = "nautical:longitude";
/// The rules that put a point inside its field's place (`Result.matches`: within).
pub const MATCH_WITHIN_RULES: [&str; 5] = ["derived", "name", "polygon", "state", "worldview"];
/// The label names a park the point is in of this tier or a more significant one.
pub const PARK_LABEL_MAX_TIER: i64 = 2;
/// A park label leads with a town the point is in, or within this many km of (a town known only by
/// its point); a town farther away would name a place the point is not in.
pub const PARK_LABEL_LOCAL_KM: f64 = 5.0;
/// Park designations that take in whole towns (lived-in landscapes): the label names one only
/// where the point is in no town ("Eldorado National Forest, California, United States").
pub const PARK_LABEL_SKIP_DESIGNATIONS: [&str; 7] = [
    "Biosphere Reserve",
    "Landscape Park",
    "National Forest",
    "National Grassland",
    "Nature Park",
    "Protected Landscape Area",
    "Regional Park",
];
/// On water: "<On|Over> [the] <name>".
pub const WATER_ON_WORD: &str = "On";
pub const WATER_OVER_WORD: &str = "Over";
pub const WATER_THE: &str = "the";
/// OVER from this far above the water's surface; over water of unknown surface, from AIRBORNE_M.
pub const WATER_OVER_HEIGHT_M: f64 = 100.0;
pub const WATER_AIRBORNE_M: f64 = 9_000.0;
/// Water types English puts "the" before, and the name forms that take it.
pub const WATER_THE_TYPES: [&str; 8] = [
    "canal", "channel", "fjord", "ocean", "reef", "river", "sea", "strait",
];
pub const WATER_THE_SUFFIXES: [&str; 13] = [
    " Ocean",
    " Sea",
    " Gulf",
    " Channel",
    " Strait",
    " Straits",
    " Passage",
    " Bight",
    " Reef",
    " Reservoir",
    " River",
    " Canal",
    " Lagoon",
];
pub const WATER_THE_PREFIXES: [&str; 7] = [
    "Gulf of ",
    "Gulf ",
    "Bay of ",
    "Sea of ",
    "Strait of ",
    "Straits of ",
    "Bight of ",
];
/// The India pack's PIN areas are named by their code, not their head post office.
pub const IND_PINCODE_NAME: &str = "pincode";
/// The sources whose places are named for a post office (naming.OFFICE_SOURCES): named for the
/// office's area (rules::office_area_name), the office's own name kept as an alias.
pub const OFFICE_SOURCES: [&str; 2] = ["indiapost-pincode-boundary", "indiapost-pincode-directory"];

/// ISO 3166-1 codes of a disputed territory rather than of a state. The cities of such a territory
/// carry its code whoever holds the ground, so they are cities of that ground under every view:
/// Laayoune (EH) is a city of the part Morocco administers (#35). No other claimant's cities are:
/// on Woody Island that would put Vietnam's name over Sansha.
pub const TERRITORY_CODES: [&str; 1] = ["EH"];

/// Territories with an ISO 3166-1 code, and postcodes under it, of their own that the country they
/// belong to answers as one of its admin1 units: (the country, the unit's id, the code).
pub const POSTAL_TERRITORIES: [(&str, &str, &str); 8] = [
    ("AU", "ne:IOA-1928", "CC"),
    ("AU", "ne:IOA-2652", "CX"),
    ("FR", "iso:FR-GF", "GF"),
    ("FR", "iso:FR-GP", "GP"),
    ("FR", "iso:FR-MQ", "MQ"),
    ("FR", "iso:FR-RE", "RE"),
    ("FR", "iso:FR-YT", "YT"),
    ("NO", "iso:NO-21", "SJ"),
];
