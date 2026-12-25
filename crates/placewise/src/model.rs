//! The answers, as types: what the Python package's dataclasses hold, read from the one form every
//! binding answers in (`to_dict()`).

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

/// A WGS84 point, in degrees.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct LatLon {
    pub lat: f64,
    pub lon: f64,
}

/// A box in degrees; `west > east` when it crosses the antimeridian.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct Bbox {
    pub south: f64,
    pub west: f64,
    pub north: f64,
    pub east: f64,
}

/// What a place is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
#[non_exhaustive]
pub enum PlaceKind {
    Country,
    /// A state, province or region.
    Admin1,
    /// A county or district.
    Admin2,
    /// Below admin2: China's counties, India's tehsils (the share-alike packs).
    Admin3,
    /// A municipality.
    Locality,
    /// A neighbourhood or former town.
    Sublocality,
    Borough,
    /// A vernacular region or metro area.
    Region,
    PostalCode,
    Park,
    Water,
    Airport,
    University,
    Building,
    Station,
    Peak,
    Island,
    Beach,
    Trail,
    Highway,
    Landmark,
    SkiArea,
    Viewpoint,
    Timezone,
    /// Added by an override rule.
    Custom,
}

/// How a point relates to a place.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
#[non_exhaustive]
pub enum Relation {
    At,
    Within,
    Near,
    /// Over water, in flight.
    Over,
    Offshore,
    On,
}

/// One name of a place.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Name {
    pub text: String,
    /// BCP-47 ("zh-Hant-HK"), "und" when no source gives one.
    pub tag: String,
    /// official, local, alias, transliteration, former or abbreviation.
    pub kind: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<String>,
}

/// Anything placewise can name.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct Place {
    /// Stable across data releases ("geonames:6167865", "census:0646870").
    pub id: String,
    pub name: String,
    pub kind: PlaceKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub point: Option<LatLon>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bbox: Option<Bbox>,
    /// Parks: 1 national, 2 state or provincial, 3 regional, 4 local.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tier: Option<i64>,
    /// iata, icao, iso2, postal ...
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub codes: BTreeMap<String, String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub aliases: Vec<String>,
    /// The id of the source to credit.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<String>,
    /// What sort of its kind it is, where the data says ("county", "parish", "cma").
    #[serde(rename = "type", default, skip_serializing_if = "Option::is_none")]
    pub subtype: Option<String>,
    /// The English name, when the packs have it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub name_en: Option<String>,
    /// Every name the packs' names tables give, display names first.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub names: Vec<Name>,
}

/// A place near, at, on or over which the point is.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct Nearby {
    pub place: Place,
    pub relation: Relation,
    pub distance_km: f64,
    /// From the point to the place, degrees from north.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bearing_deg: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub compass: Option<String>,
}

/// How a field's place was found for the point: within it, or near it as a fallback.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct Match {
    pub relation: Relation,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub distance_km: Option<f64>,
    /// The place's border was drawn from open addresses and places, not published by its country:
    /// near a border the answer may be its neighbour's.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub derived: bool,
    /// How often borders drawn so were right where they were measured, in percent.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub accuracy: Option<f64>,
}

/// A point in a disputed area: who claims it, who runs it, and what each view calls it.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct Disputed {
    /// In the applied view.
    pub name: String,
    #[serde(default)]
    pub claimants: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub administered_by: Option<String>,
    pub applied_view: String,
    /// View -> the country code it assigns the area to.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub views: BTreeMap<String, String>,
    /// View -> name.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub names: BTreeMap<String, String>,
    #[serde(default)]
    pub locked: bool,
    /// The decision of placewise-data's register that governs the answer.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub decision: Option<String>,
}

/// One name a label is made of, and the [`Answer`] field it is the name of.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct LabelPart {
    /// "city", "admin1", "country", "within", "water", "disputed" ...
    pub field: String,
    pub name: String,
}

/// The place names of a point (Python's `Result`).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct Answer {
    pub lat: f64,
    pub lon: f64,
    /// "Toronto, Ontario, Canada": one line to show, written as its language writes it
    /// ("加拿大安大略省多伦多"). Read [`Answer::label_parts`] instead of splitting it.
    #[serde(default)]
    pub label: String,
    /// The names the label is made of, smallest place first; empty where no field names it
    /// (far offshore, or a text an override rule sets).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub label_parts: Vec<LabelPart>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub country: Option<Place>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub admin1: Option<Place>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub admin2: Option<Place>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub admin3: Option<Place>,
    /// What you'd tell someone far away.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub city: Option<Place>,
    /// The municipality.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub locality: Option<Place>,
    /// What a local adds: the neighbourhood.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sublocality: Option<Place>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub borough: Option<Place>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub postal: Option<Place>,
    /// The IANA time zone.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tz: Option<String>,
    /// Smallest first.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub regions: Vec<Place>,
    /// Parks and the like, most significant first.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub within: Vec<Place>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub near: Vec<Nearby>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub airport: Option<Nearby>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub water: Option<Nearby>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub disputed: Option<Disputed>,
    /// Field -> the layer or rule that set it.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub sources: BTreeMap<String, String>,
    /// Place field -> how it was found.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub matches: BTreeMap<String, Match>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub data_version: Option<String>,
}

impl Answer {
    /// The country's ISO 3166-1 alpha-2 code.
    pub fn country_code(&self) -> Option<&str> {
        self.country.as_ref()?.codes.get("iso2").map(String::as_str)
    }

    /// Whether the point lies inside the city (not a fallback to the nearest).
    pub fn city_within(&self) -> bool {
        self.is_within("city")
    }

    /// Whether the point lies inside the locality.
    pub fn locality_within(&self) -> bool {
        self.is_within("locality")
    }

    /// Kilometres to the city: 0 inside it, None when unknown.
    pub fn city_km(&self) -> Option<f64> {
        self.matches.get("city")?.distance_km
    }

    /// Whether the country and admin1 hold the point, rather than being the nearest.
    pub fn certain(&self) -> bool {
        ["country", "admin1"]
            .iter()
            .filter_map(|f| self.matches.get(*f))
            .all(|m| m.relation == Relation::Within)
    }

    fn is_within(&self, field: &str) -> bool {
        self.matches
            .get(field)
            .is_some_and(|m| m.relation == Relation::Within)
    }
}

/// The place names of an area (Python's `AreaResult`, docs/area-lookup.md).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct AreaAnswer {
    /// The fields that are the same all over the area; the rest are empty. Its `lat` and `lon` are
    /// the point the engine looked up, in the area's first part, not its centre.
    #[serde(rename = "result")]
    pub answer: Answer,
    /// The fields that may differ inside the area.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub straddles: Vec<String>,
    /// "airport", "water" and "near.<k>" -> the least and greatest km from a point of the area.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub distances: BTreeMap<String, (f64, f64)>,
}

impl AreaAnswer {
    /// Whether nothing differs inside the area.
    pub fn uniform(&self) -> bool {
        self.straddles.is_empty()
    }
}

/// An outline: rings of (lat, lon), containment even-odd over them all.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Outline {
    pub rings: Vec<Vec<(f64, f64)>>,
}

/// A place a text names, with a point inside it, its extent and where it is.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[non_exhaustive]
pub struct Entity {
    pub place: Place,
    pub point: LatLon,
    pub bbox: Bbox,
    /// To the farthest vertex of its outline.
    pub radius_km: f64,
    /// Asked for with [`crate::FindOptions::geometry`].
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub outline: Option<Outline>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub city: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub region: Option<String>,
    /// ISO alpha-2.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub country: Option<String>,
    #[serde(default)]
    pub score: Option<f64>,
    /// The same place as other data has it.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub alternates: Vec<Place>,
    /// city, region, country -> how it was found.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub context_matches: BTreeMap<String, Match>,
    /// False near a border, where the country or region isn't guaranteed.
    #[serde(default = "yes")]
    pub context_certain: bool,
    /// Who disputes the ground at `point`, as [`Answer::disputed`] has it there.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub disputed: Option<Disputed>,
    /// The retired id [`crate::Geocoder::get`] was asked for, when it answered that id's
    /// successor (docs/pack-format.md, "Retired ids").
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub redirected_from: Option<String>,
}

fn yes() -> bool {
    true
}

/// An open pack.
#[derive(Debug, Clone, PartialEq, Eq)]
#[non_exhaustive]
pub struct PackInfo {
    pub name: String,
    pub version: String,
    pub layers: Vec<String>,
    /// The ids of the sources to credit (ATTRIBUTION.md).
    pub sources: Vec<String>,
}
