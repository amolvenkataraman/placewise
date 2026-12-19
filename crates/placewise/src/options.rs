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
}

impl Default for LookupOptions {
    fn default() -> Self {
        Self {
            worldview: vec![DE_FACTO.to_string()],
            near: true,
            altitude_m: None,
            languages: Vec::new(),
            regions: Vec::new(),
        }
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
    /// `admin1=` / `state=`.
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
        }
    }
}

impl FindOptions {
    /// Options from JSON as the bindings and `placewise-canon` take them: `{"limit", "prefix",
    /// "strict", "near": [lat, lon], "countries" (or "country"), "admin1" (or "state"), "kinds",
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
        if !(v["admin1"].is_null() && v["state"].is_null()) {
            self.admin1 = either("admin1", "state");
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
