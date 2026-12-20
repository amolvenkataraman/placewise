//! What a caller asks: the options of lookups, searches and Entities, and the lookup defaults.

use placewise_engine::consts::DE_FACTO;
use placewise_engine::results::label::Label;
use placewise_engine::results::{AirportReach, Settings};
use serde_json::Value;

/// The Python package's lookup defaults (placewise.constants.defaults), which the Geocoder hands
/// its engine: label by locality with parks, near 25 km (notable_rural), at most 5 near, the
/// airports' reach 10 km (40 km for large ones) with scheduled service, parks' near distances
/// per tier 25, 10 and 1 km.
pub fn default_settings() -> Settings {
    const MAX_NEAR: usize = 5;
    const NOTABLE_CANDIDATES: usize = 8;
    Settings {
        near: true,
        everything: true,
        near_km: 25.0,
        k_notable: NOTABLE_CANDIDATES.max(MAX_NEAR + 1),
        max_near: MAX_NEAR,
        airports: Some(AirportReach {
            reach_km: 10.0,
            large_km: 40.0,
            scheduled_only: true,
        }),
        parks: true,
        park_tier_km: vec![0.0, 25.0, 10.0, 1.0, 0.0],
        label: Label {
            by_locality: true,
            parks: true,
            template: None,
        },
    }
}

/// What a lookup asks.
#[derive(Clone, Debug)]
pub struct LookupOptions {
    /// Worldview order, e.g. `["IN", "de_facto"]` (as the Python package normalises it).
    pub worldview: Vec<String>,
    /// Notable cities, parks and places near the point.
    pub near: bool,
    /// Metres above mean sea level, one per point or one for them all (NaN: unknown); None:
    /// unknown. It only turns ON water into OVER. Area lookups don't read it.
    pub altitude_m: Option<Vec<f64>>,
    /// How places are named (#14): the languages (`local` or BCP-47 tags; empty: `local`) and
    /// the operator's per-region overrides, resolved by the engine.
    pub languages: Vec<String>,
    pub regions: Vec<(String, Vec<String>)>,
    /// How labels are composed: the locality or the city first, whether a park names them, or a
    /// template; None: as [`default_settings`] has it (the locality, parks).
    pub label: Option<Label>,
}

impl Default for LookupOptions {
    fn default() -> Self {
        Self {
            worldview: vec![DE_FACTO.to_string()],
            near: true,
            altitude_m: None,
            languages: Vec::new(),
            regions: Vec::new(),
            label: None,
        }
    }
}

/// Strings as the builders take them: `["IN", "de_facto"]`.
fn owned<S: Into<String>>(items: impl IntoIterator<Item = S>) -> Vec<String> {
    items.into_iter().map(Into::into).collect()
}

impl LookupOptions {
    /// The worldviews to answer under, in order: country codes, "de_facto" or "disputed".
    #[must_use]
    pub fn worldview<S: Into<String>>(mut self, order: impl IntoIterator<Item = S>) -> Self {
        self.worldview = owned(order);
        self
    }

    /// Whether to name notable places, parks and towns near the point.
    #[must_use]
    pub fn near(mut self, on: bool) -> Self {
        self.near = on;
        self
    }

    /// Metres above mean sea level, of every point: high enough, "On" water reads "Over".
    #[must_use]
    pub fn altitude_m(mut self, metres: f64) -> Self {
        self.altitude_m = Some(vec![metres]);
        self
    }

    /// Metres above mean sea level, one per point (NaN: unknown).
    #[must_use]
    pub fn altitudes_m(mut self, metres: impl IntoIterator<Item = f64>) -> Self {
        self.altitude_m = Some(metres.into_iter().collect());
        self
    }

    /// How places are named: "local" or BCP-47 tags, in order.
    #[must_use]
    pub fn languages<S: Into<String>>(mut self, order: impl IntoIterator<Item = S>) -> Self {
        self.languages = owned(order);
        self
    }

    /// How labels are composed: `Label { by_locality: false, ..Label::default() }` for the city
    /// first, `Label { parks: false, .. }` for none named by a park.
    #[must_use]
    pub fn label(mut self, label: Label) -> Self {
        self.label = Some(label);
        self
    }
}

/// What a search asks.
#[derive(Clone, Debug)]
pub struct FindOptions {
    pub limit: usize,
    /// Type-ahead: the last word may be unfinished (suggest).
    pub prefix: bool,
    /// ISO alpha-2 codes results must be in (with `strict`) or are favoured in.
    pub countries: Vec<String>,
    /// Favour places near this point.
    pub near: Option<(f64, f64)>,
    pub strict: bool,
    /// States, provinces or regions ("TX", "Ontario", "US-TX"), read as the Python package reads
    /// `admin1=`.
    pub admin1: Vec<String>,
    /// Kinds of place ("city", "park", "water" ...), as `kinds=`.
    pub kinds: Vec<String>,
    /// Only places within this many km of `near`.
    pub radius_km: Option<f64>,
    /// (south, west, north, east).
    pub bbox: Option<[f64; 4]>,
    /// A place id or name results must lie in ("GTA", "iso:CA-ON").
    pub within: Option<String>,
    /// The languages the query wants names in (`local` or BCP-47 tags; empty: `local`): names
    /// in other languages rank below the places' own (docs/search.md, "Every name").
    pub languages: Vec<String>,
    /// How the Entities found are made.
    pub entities: EntityOptions,
}

impl Default for FindOptions {
    fn default() -> Self {
        Self {
            limit: 10,
            prefix: false,
            countries: Vec::new(),
            near: None,
            strict: true,
            admin1: Vec::new(),
            kinds: Vec::new(),
            radius_km: None,
            bbox: None,
            within: None,
            languages: Vec::new(),
            entities: EntityOptions::default(),
        }
    }
}

impl FindOptions {
    /// At most this many places.
    #[must_use]
    pub fn limit(mut self, n: usize) -> Self {
        self.limit = n;
        self
    }

    /// Whether the last word may be unfinished.
    #[must_use]
    pub fn prefix(mut self, on: bool) -> Self {
        self.prefix = on;
        self
    }

    /// Countries the places are in: any code or name.
    #[must_use]
    pub fn countries<S: Into<String>>(mut self, any: impl IntoIterator<Item = S>) -> Self {
        self.countries = owned(any);
        self
    }

    /// States, provinces or regions the places are in ("TX", "Ontario", "US-TX").
    #[must_use]
    pub fn admin1<S: Into<String>>(mut self, any: impl IntoIterator<Item = S>) -> Self {
        self.admin1 = owned(any);
        self
    }

    /// Kinds of place ("city", "park", "water").
    #[must_use]
    pub fn kinds<S: Into<String>>(mut self, any: impl IntoIterator<Item = S>) -> Self {
        self.kinds = owned(any);
        self
    }

    /// Favour places near this point.
    #[must_use]
    pub fn near(mut self, lat: f64, lon: f64) -> Self {
        self.near = Some((lat, lon));
        self
    }

    /// Only places within this many km of [`FindOptions::near`].
    #[must_use]
    pub fn radius_km(mut self, km: f64) -> Self {
        self.radius_km = Some(km);
        self
    }

    /// Only places in this box.
    #[must_use]
    pub fn bbox(mut self, south: f64, west: f64, north: f64, east: f64) -> Self {
        self.bbox = Some([south, west, north, east]);
        self
    }

    /// Only places in the place with this id or name ("GTA", "iso:CA-ON").
    #[must_use]
    pub fn within(mut self, place: impl Into<String>) -> Self {
        self.within = Some(place.into());
        self
    }

    /// Whether the countries and admin1 leave places out (true), or only rank them lower.
    #[must_use]
    pub fn strict(mut self, on: bool) -> Self {
        self.strict = on;
        self
    }

    /// The languages names are searched and answered in: "local" or BCP-47 tags, in order.
    #[must_use]
    pub fn languages<S: Into<String>>(mut self, order: impl IntoIterator<Item = S>) -> Self {
        self.languages = owned(order);
        self.entities.languages = self.languages.clone();
        self
    }

    /// The worldviews the places' countries are told under, in order.
    #[must_use]
    pub fn worldview<S: Into<String>>(mut self, order: impl IntoIterator<Item = S>) -> Self {
        self.entities.worldview = owned(order);
        self
    }

    /// Whether the places carry their outlines.
    #[must_use]
    pub fn geometry(mut self, on: bool) -> Self {
        self.entities.geometry = on;
        self
    }

    /// Options from JSON as the bindings and `placewise-canon` take them: `{"limit", "prefix",
    /// "strict", "near": [lat, lon], "countries" (or "country"), "admin1", "kinds",
    /// "radius_km", "bbox": [s, w, n, e], "within"}`, the Python package's `find` keywords; a
    /// lone string stands for a list of one. Keys absent keep `self`'s values.
    pub fn read(mut self, v: &Value) -> Self {
        if let Some(n) = v["limit"].as_u64() {
            self.limit = usize::try_from(n).unwrap_or(usize::MAX);
        }
        if let Some(p) = v["prefix"].as_bool() {
            self.prefix = p;
        }
        if let Some(s) = v["strict"].as_bool() {
            self.strict = s;
        }
        if let (Some(la), Some(lo)) = (v["near"][0].as_f64(), v["near"][1].as_f64()) {
            self.near = Some((la, lo));
        }
        let either = |a: &str, b: &str| {
            if v[a].is_null() {
                strings(&v[b])
            } else {
                strings(&v[a])
            }
        };
        if !(v["countries"].is_null() && v["country"].is_null()) {
            self.countries = either("countries", "country");
        }
        if !v["admin1"].is_null() {
            self.admin1 = strings(&v["admin1"]);
        }
        if !v["kinds"].is_null() {
            self.kinds = strings(&v["kinds"]);
        }
        if let Some(r) = v["radius_km"].as_f64() {
            self.radius_km = Some(r);
        }
        if let Some([s, w, n, e]) = v["bbox"].as_array().map(Vec::as_slice)
            && let (Some(s), Some(w), Some(n), Some(e)) = (s.as_f64(), w.as_f64(), n.as_f64(), e.as_f64())
        {
            self.bbox = Some([s, w, n, e]);
        }
        if let Some(w) = v["within"].as_str() {
            self.within = Some(w.to_string());
        }
        if !v["languages"].is_null() {
            self.languages = strings(&v["languages"]);
        }
        self
    }
}

/// A JSON string, or list of strings, as a list (numbers as their text: `country=124`).
fn strings(v: &Value) -> Vec<String> {
    let one = |x: &Value| match x {
        Value::String(s) => Some(s.clone()),
        Value::Number(n) => Some(n.to_string()),
        _ => None,
    };
    match v {
        Value::Array(a) => a.iter().filter_map(one).collect(),
        other => one(other).into_iter().collect(),
    }
}

/// How a search's Entities are made: the worldview their context is looked up under, how places
/// are named (as [`LookupOptions`]), and whether they carry their outlines.
#[derive(Clone, Debug)]
pub struct EntityOptions {
    pub worldview: Vec<String>,
    pub languages: Vec<String>,
    pub regions: Vec<(String, Vec<String>)>,
    /// the places' outlines (`Entity.outline`), as `find(geometry=True)`
    pub geometry: bool,
}

impl EntityOptions {
    /// The worldviews the place's country is told under, in order.
    #[must_use]
    pub fn worldview<S: Into<String>>(mut self, order: impl IntoIterator<Item = S>) -> Self {
        self.worldview = owned(order);
        self
    }

    /// How places are named: "local" or BCP-47 tags, in order.
    #[must_use]
    pub fn languages<S: Into<String>>(mut self, order: impl IntoIterator<Item = S>) -> Self {
        self.languages = owned(order);
        self
    }

    /// Whether the place carries its outline.
    #[must_use]
    pub fn geometry(mut self, on: bool) -> Self {
        self.geometry = on;
        self
    }
}

impl Default for EntityOptions {
    fn default() -> Self {
        Self {
            worldview: vec![DE_FACTO.to_string()],
            languages: Vec::new(),
            regions: Vec::new(),
            geometry: false,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn defaults_follow_the_python_package() {
        let s = default_settings();
        assert_eq!(s.k_notable, 8);
        assert_eq!(s.park_tier_km, [0.0, 25.0, 10.0, 1.0, 0.0]);
    }
}
