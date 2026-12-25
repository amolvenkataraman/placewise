//! The constants of forward search: `placewise.constants.search` and the name index's in
//! `placewise.constants.names` (tests/search/test_search_core.py holds the two sides equal).

/// `PlaceKind` values in name index order (an entry's kind indexes this).
pub const PLACE_KINDS: [&str; 25] = [
    "country",
    "admin1",
    "admin2",
    "locality",
    "sublocality",
    "borough",
    "region",
    "postal_code",
    "park",
    "water",
    "airport",
    "university",
    "building",
    "station",
    "peak",
    "island",
    "beach",
    "trail",
    "highway",
    "landmark",
    "ski_area",
    "viewpoint",
    "timezone",
    "custom",
    "admin3",
];

/// What an entry's text is to its feature.
pub const NAME_KINDS: [&str; 5] = ["official", "alias", "former", "abbreviation", "code"];
pub const OFFICIAL: u8 = 0;
pub const ALIAS: u8 = 1;
pub const FORMER: u8 = 2;
pub const ABBREVIATION: u8 = 3;
pub const CODE: u8 = 4;
/// How much each name kind is worth as a match, by [`NAME_KINDS`].
pub const NAME_KIND_WORTH: [f64; 5] = [1.0, 0.97, 0.95, 0.95, 1.0];

/// The index of a place kind in [`PLACE_KINDS`].
pub const fn kind(name: &str) -> u8 {
    let mut i = 0;
    while i < PLACE_KINDS.len() {
        if eq(PLACE_KINDS[i].as_bytes(), name.as_bytes()) {
            return i as u8;
        }
        i += 1;
    }
    panic!("not a place kind")
}

const fn eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut i = 0;
    while i < a.len() {
        if a[i] != b[i] {
            return false;
        }
        i += 1;
    }
    true
}

pub const COUNTRY: u8 = kind("country");
pub const ADMIN1: u8 = kind("admin1");
pub const LOCALITY: u8 = kind("locality");
pub const POSTAL: u8 = kind("postal_code");
pub const PARK: u8 = kind("park");
pub const WATER: u8 = kind("water");
pub const AIRPORT: u8 = kind("airport");

// -- reading the query --------------------------------------------------------------------------

pub const GENERIC_SUFFIXES: [&str; 5] = [
    "regional municipality",
    "region",
    "municipality",
    "district",
    "city",
];
pub const GENERIC_PREFIXES: [&str; 4] = ["city of", "town of", "region of", "municipality of"];
pub const CODE_MAX_CHARS: usize = 16;
pub const SPACED_CODE_LETTERS: usize = 3;
pub const ID_SEPARATOR: char = ':';
pub const GEO_SCHEME: &str = "geo";
pub const AIRPORT_WORDS: [&str; 4] = ["airport", "airports", "intl", "international"];
/// A state's other or former name that is also a city's name is the city's when the city has this
/// rank or more ("Mysore": Mysuru before Karnataka, once Mysore State).
pub const CITY_BEFORE_STATE_RANK: f64 = 0.5;
pub const WATER_WORDS: [&str; 1] = ["river"];

// -- gathering ----------------------------------------------------------------------------------

pub const CANDIDATES_PER_PACK: usize = 200;
pub const FUZZY_BELOW_PRIOR: f64 = 0.35;
pub const POOL_FACTOR: usize = 4;
pub const TWIN_KINDS: [u8; 3] = [kind("country"), kind("admin1"), kind("admin2")];
pub const TWIN_NAME_KINDS: [u8; 1] = [ABBREVIATION];
pub const TWIN_CANDIDATES: usize = 3;
pub const AIRPORT_TAILS: [&str; 2] = ["international airport", "airport"];
pub const AIRPORT_TAIL_FACTOR: f64 = 0.97;
pub const PREFIX_FILTERED_LIMIT: usize = 20_000;

// -- ranking ------------------------------------------------------------------------------------

pub const MATCH_POWER: f64 = 3.0;
pub const PRIOR_FLOOR: f64 = 0.15;
pub const PREFIX_FLOOR: f64 = 0.6;
pub const FUZZY_FACTOR: f64 = 0.85;
pub const FUZZY_ALIAS_FACTOR: f64 = 0.85;
pub const CONTEXT_MISS_FACTOR: f64 = 0.2;
pub const CONTEXT_LATER_READING: f64 = 0.9;
pub const CITY_ALIAS_FACTOR: f64 = 0.98;
pub const NEAR_SCALE_KM: f64 = 250.0;
pub const NEAR_FLOOR: f64 = 0.25;
pub const NEAR_FULL_REACH_RANK: f64 = 0.8;
pub const NEAR_MIN_SCALE_KM: f64 = 5.0;
pub const OVERRIDE_BOOST: f64 = 2.0;
pub const SHADOWING_KINDS: [u8; 8] = [
    kind("country"),
    kind("admin1"),
    kind("admin2"),
    kind("locality"),
    kind("borough"),
    kind("sublocality"),
    kind("region"),
    kind("admin3"),
];
pub const FACILITY_KINDS: [u8; 5] = [
    kind("airport"),
    kind("station"),
    kind("university"),
    kind("building"),
    kind("landmark"),
];
/// A match by a foreign name (an attached names pack's, in a language outside the query's
/// `languages`, docs/search.md "Every name") is worth this much of one by the place's own names or
/// a name in a wanted language: "Atlánta", the Atlantic in Northern Sami, keys as "atlanta" and
/// must not outrank Atlanta.
pub const TRANSLATION_FACTOR: f64 = 0.7;
/// A foreign match ranks after every other match that scores (rank::foreign_last): a long-tail
/// language's name never beats a place's own name or code, however short the prefix typed ("Poo"
/// is not the United States by its Vai name); below the least other match, it scores at most this
/// share of it.
pub const FOREIGN_BELOW: f64 = 0.5;
pub const SHADOW_MIN_RANK: f64 = 0.3;
/// An admin 2 unit shadows its namesakes only from this rank: the admin 2 packs rank every unit
/// 0.45, not knowing its size, so a small unit called "Gran" leaves Gran Paradiso alone, while a
/// county ranked by its population still can.
pub const SHADOW_MIN_RANK_ADMIN2: f64 = 0.5;
pub const ADMIN2: u8 = kind("admin2");
/// Admin 3 units (the share-alike packs') rank like admin 2's, so they shadow as admin 2 does.
pub const ADMIN3: u8 = kind("admin3");
pub const SHADOW_FACTOR: f64 = 0.7;
pub const SHADOW_CANDIDATES: usize = 64;
pub const TYPING_FACILITY_FACTOR: f64 = 0.85;
pub const CODE_AFTER_POSTAL: f64 = 0.99;
pub const WATER_WORD_FACTOR: f64 = 0.97;

// -- merging ------------------------------------------------------------------------------------

pub const DEDUPE_POINT_KM: f64 = 15.0;
pub const DEDUPE_PARK_KM: f64 = 5.0;
/// Settlement kinds and how strongly each is preferred as a merged group's answer.
pub const SETTLEMENT_PREFERENCE: [(u8, u8); 6] = [
    (kind("locality"), 4),
    (kind("borough"), 3),
    (kind("sublocality"), 3),
    (kind("admin2"), 2),
    (kind("region"), 1),
    (kind("admin3"), 2),
];
/// The pack whose outlines are the coarse ones (a country pack's are "detailed").
pub const DEFAULT_PACK: &str = "world";

// -- codes --------------------------------------------------------------------------------------

pub const SERVED_CITY_KM: f64 = 60.0;
pub const SERVED_COLUMN: &str = "served";
pub const SERVED_CITY_FACTOR: f64 = 1.05;
pub const SERVED_CITY_D0_KM: f64 = 2.0;
pub const AIRPORT_AFTER_CITY: f64 = 0.999;
pub const COUNTRY_CODE_BELOW_AIRPORT: f64 = 0.99;
/// GeoNames feature codes that are no city (`placewise.constants.lookup`).
pub const CITY_EXCLUDED_FEATURE_CODES: [&str; 5] = ["PPLCH", "PPLH", "PPLQ", "PPLW", "PPLX"];
/// Alpha-3 codes people write for the country, never an airport's city
/// (`placewise.constants.countries.conventions.ALPHA3_ANY_CASE`).
pub const ALPHA3_ANY_CASE: [&str; 26] = [
    "AUS", "BRA", "CAN", "CHE", "CHN", "CRI", "DEU", "ESP", "FRA", "GBR", "HKG", "IND", "IRL", "ISR", "ITA",
    "JPN", "KOR", "MEX", "MYS", "NLD", "PHL", "POL", "ROU", "SGP", "TWN", "USA",
];

// -- the name index -----------------------------------------------------------------------------

pub const FUZZY_MIN_SHARED: f64 = 0.4;
pub const FUZZY_EDIT_POOL: usize = 64;
pub const FUZZY_MAX_EDIT_RATIO: f64 = 0.34;
pub const TRIGRAM_KEEP_MIN: usize = 2_000;
pub const TRIGRAM_KEEP_TOTAL: usize = 500_000;
/// Prefix lookups over many entries rank only the best `limit` x this by rank.
pub const PREFIX_POOL: usize = 8;
pub const POINT_DENSITY_PER_KM2: f64 = 2_000.0;
pub const POINT_MIN_RADIUS_KM: f64 = 0.5;
pub const POINT_MAX_RADIUS_KM: f64 = 40.0;
pub const POINT_DEFAULT_RADIUS_KM: f64 = 1.0;

/// A kind's family: every settlement kind shares one (they may describe one place).
pub fn family(kind: u8) -> u8 {
    if settlement(kind).is_some() { u8::MAX } else { kind }
}

/// A settlement kind's preference, None for other kinds.
pub fn settlement(kind: u8) -> Option<u8> {
    SETTLEMENT_PREFERENCE
        .iter()
        .find(|(k, _)| *k == kind)
        .map(|&(_, p)| p)
}

// -- entities (placewise.constants.search) -----------------------------------------------------------

/// The columns whose values an Entity's place carries as codes, in this order.
pub const CODE_COLUMNS: [&str; 10] = [
    "iata",
    "icao",
    "iso2",
    "iso3",
    "usps",
    "code",
    "pincode",
    "wikidata",
    "state_code",
    "accuracy", // of a drawn unit, percent: no code, but a lookup's Place says it here
];
/// Entity contexts (city, region, country) kept per worldview.
pub const REVERSE_CACHE_SIZE: usize = 4096;
/// Entity.context_certain is False within this of another country's or region's outline (the
/// world pack's Natural Earth 1:10m borders).
pub const CONTEXT_BORDER_KM: f64 = 5.0;
/// Which context an Entity carries, by its kind's level: country (level >= 0), region (>= 2),
/// city (>= 4).
pub const CONTEXT_LEVEL: [(&str, u8); 14] = [
    ("country", 0),
    ("admin1", 1),
    ("admin2", 2),
    ("admin3", 2),
    ("region", 2),
    ("park", 2),
    ("water", 2),
    ("island", 2),
    ("peak", 2),
    ("trail", 2),
    ("highway", 2),
    ("ski_area", 2),
    ("timezone", 1),
    ("locality", 3),
];
/// Neighbourhoods, postal codes, airports, landmarks ... carry a city.
pub const CONTEXT_LEVEL_DEFAULT: u8 = 4;

/// The context level of a kind.
pub fn context_level(kind: &str) -> u8 {
    CONTEXT_LEVEL
        .iter()
        .find(|(k, _)| *k == kind)
        .map_or(CONTEXT_LEVEL_DEFAULT, |&(_, l)| l)
}
