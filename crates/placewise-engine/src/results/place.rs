//! The answer as the Python package's model has it (`placewise.model`): [`Place`], [`Nearby`]
//! entries, [`Disputed`] and the whole [`Record`] of a point, with their JSON in
//! `to_dict()`'s shape (None and empty values left out, fields in the dataclasses' order).
//!
//! The engine makes these from its layer rows ([`super::places::Facts::place`]), so every client
//! (Python, the wasm build, a Rust program) gets the same Places. A [`Record`] is plain data that
//! later rules may rewrite: [`Record::map_places`] swaps a place everywhere it appears, and the
//! fields are public.

use serde_json::{Map, Value, json};

/// The kinds of place (`placewise.model.PlaceKind`).
pub mod kind {
    pub const COUNTRY: &str = "country";
    pub const ADMIN1: &str = "admin1";
    pub const ADMIN2: &str = "admin2";
    /// below admin2: the share-alike packs' `admin3` layers
    pub const ADMIN3: &str = "admin3";
    pub const LOCALITY: &str = "locality";
    pub const SUBLOCALITY: &str = "sublocality";
    pub const BOROUGH: &str = "borough";
    pub const REGION: &str = "region";
    pub const POSTAL_CODE: &str = "postal_code";
    pub const PARK: &str = "park";
    pub const WATER: &str = "water";
    pub const AIRPORT: &str = "airport";
    pub const LANDMARK: &str = "landmark";
    pub const CUSTOM: &str = "custom";
}

/// One name of a place (`placewise.model.Name`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Name {
    pub text: String,
    pub tag: String,
    pub kind: String,
    pub source: Option<String>,
}

/// Anything placewise can name (`placewise.model.Place`).
#[derive(Clone, Debug, PartialEq)]
pub struct Place {
    pub id: String,
    pub name: String,
    pub kind: String,
    /// (lat, lon)
    pub point: Option<(f64, f64)>,
    /// (south, west, north, east)
    pub bbox: Option<[f64; 4]>,
    pub tier: Option<i64>,
    /// in the order the maker sets them
    pub codes: Vec<(String, String)>,
    pub aliases: Vec<String>,
    pub source: Option<String>,
    /// Place.type
    pub r#type: Option<String>,
    pub name_en: Option<String>,
    pub names: Vec<Name>,
}

impl Place {
    /// A place with its id, name and kind, nothing else.
    pub fn new(id: impl Into<String>, name: impl Into<String>, kind: impl Into<String>) -> Self {
        Self {
            id: id.into(),
            name: name.into(),
            kind: kind.into(),
            point: None,
            bbox: None,
            tier: None,
            codes: Vec::new(),
            aliases: Vec::new(),
            source: None,
            r#type: None,
            name_en: None,
            names: Vec::new(),
        }
    }

    /// A code's value.
    pub fn code(&self, key: &str) -> Option<&str> {
        self.codes.iter().find(|(k, _)| k == key).map(|(_, v)| v.as_str())
    }

    /// Set a code, in its place if it has one.
    pub fn set_code(&mut self, key: &str, value: impl Into<String>) {
        let value = value.into();
        match self.codes.iter_mut().find(|(k, _)| k == key) {
            Some(e) => e.1 = value,
            None => self.codes.push((key.to_string(), value)),
        }
    }

    /// The names the names tables give the place (placewise.engine._names.Names.place): the
    /// resolved name (the stored one kept when none answers), `name_en` and every name.
    pub fn set_names(&mut self, found: crate::names::PlaceNames) {
        if let Some(n) = found.name.filter(|n| !n.is_empty()) {
            self.name = n;
        }
        self.name_en = found.name_en;
        self.names = found
            .names
            .into_iter()
            .map(|(text, tag, kind, source)| Name {
                text,
                tag,
                kind,
                source: (!source.is_empty()).then_some(source),
            })
            .collect();
    }

    /// `Place.to_dict()`.
    pub fn to_json(&self) -> Value {
        let mut m = Map::new();
        m.insert("id".into(), json!(self.id));
        m.insert("name".into(), json!(self.name));
        m.insert("kind".into(), json!(self.kind));
        if let Some((lat, lon)) = self.point {
            m.insert("point".into(), point_json(lat, lon));
        }
        if let Some(b) = self.bbox {
            m.insert("bbox".into(), bbox_json(b));
        }
        if let Some(t) = self.tier {
            m.insert("tier".into(), json!(t));
        }
        if !self.codes.is_empty() {
            let codes: Map<String, Value> = self.codes.iter().map(|(k, v)| (k.clone(), json!(v))).collect();
            m.insert("codes".into(), Value::Object(codes));
        }
        if !self.aliases.is_empty() {
            m.insert("aliases".into(), json!(self.aliases));
        }
        if let Some(s) = &self.source {
            m.insert("source".into(), json!(s));
        }
        if let Some(t) = &self.r#type {
            m.insert("type".into(), json!(t));
        }
        if let Some(n) = &self.name_en {
            m.insert("name_en".into(), json!(n));
        }
        if !self.names.is_empty() {
            let names = self
                .names
                .iter()
                .map(|n| {
                    let mut o = Map::new();
                    o.insert("text".into(), json!(n.text));
                    o.insert("tag".into(), json!(n.tag));
                    o.insert("kind".into(), json!(n.kind));
                    if let Some(s) = &n.source {
                        o.insert("source".into(), json!(s));
                    }
                    Value::Object(o)
                })
                .collect();
            m.insert("names".into(), Value::Array(names));
        }
        Value::Object(m)
    }
}

/// `Point.to_dict()`.
pub fn point_json(lat: f64, lon: f64) -> Value {
    json!({"lat": lat, "lon": lon})
}

/// `BBox.to_dict()` of (south, west, north, east).
pub fn bbox_json([s, w, n, e]: [f64; 4]) -> Value {
    json!({"south": s, "west": w, "north": n, "east": e})
}

/// A place at or near the point (`placewise.model.Nearby`).
#[derive(Clone, Debug, PartialEq)]
pub struct Nearby {
    pub place: Place,
    /// "at", "within", "near", "over", "offshore", "on"
    pub relation: String,
    pub distance_km: f64,
    pub bearing_deg: Option<f64>,
    pub compass: Option<String>,
}

impl Nearby {
    pub fn to_json(&self) -> Value {
        let mut m = Map::new();
        m.insert("place".into(), self.place.to_json());
        m.insert("relation".into(), json!(self.relation));
        m.insert("distance_km".into(), json!(self.distance_km));
        if let Some(b) = self.bearing_deg {
            m.insert("bearing_deg".into(), json!(b));
        }
        if let Some(c) = &self.compass {
            m.insert("compass".into(), json!(c));
        }
        Value::Object(m)
    }
}

/// How a field's place was found (`placewise.model.Match`).
#[derive(Clone, Debug, PartialEq)]
pub struct Match {
    pub relation: String,
    pub distance_km: Option<f64>,
    /// the place's outline was drawn from other data, not published by its country
    pub derived: bool,
    /// how often outlines drawn so were right where they were measured, percent (None: unknown)
    pub accuracy: Option<f64>,
}

impl Match {
    pub fn to_json(&self) -> Value {
        let mut o = Map::new();
        o.insert("relation".into(), json!(self.relation));
        if let Some(km) = self.distance_km {
            o.insert("distance_km".into(), json!(km));
        }
        if self.derived {
            o.insert("derived".into(), json!(true));
        }
        if let Some(percent) = self.accuracy {
            o.insert("accuracy".into(), json!(percent));
        }
        Value::Object(o)
    }
}

/// A point inside a disputed area (`placewise.model.Disputed`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Disputed {
    pub name: String,
    pub claimants: Vec<String>,
    pub administered_by: Option<String>,
    pub applied_view: String,
    /// view -> country code, in order
    pub views: Vec<(String, String)>,
    pub locked: bool,
    /// view -> name, in order
    pub names: Vec<(String, String)>,
    pub decision: Option<String>,
}

impl Disputed {
    pub fn to_json(&self) -> Value {
        let mut m = Map::new();
        m.insert("name".into(), json!(self.name));
        if !self.claimants.is_empty() {
            m.insert("claimants".into(), json!(self.claimants));
        }
        if let Some(b) = &self.administered_by {
            m.insert("administered_by".into(), json!(b));
        }
        m.insert("applied_view".into(), json!(self.applied_view));
        if !self.views.is_empty() {
            m.insert("views".into(), pairs_json(&self.views));
        }
        m.insert("locked".into(), json!(self.locked));
        if !self.names.is_empty() {
            m.insert("names".into(), pairs_json(&self.names));
        }
        if let Some(d) = &self.decision {
            m.insert("decision".into(), json!(d));
        }
        Value::Object(m)
    }
}

fn pairs_json(pairs: &[(String, String)]) -> Value {
    Value::Object(pairs.iter().map(|(k, v)| (k.clone(), json!(v))).collect())
}

/// The place fields of a [`Record`], in `Result`'s order.
pub const FIELDS: [&str; 9] = [
    "country",
    "admin1",
    "admin2",
    "admin3",
    "city",
    "locality",
    "sublocality",
    "borough",
    "postal",
];

/// What a lookup answers for a point (`placewise.model.Result`).
#[derive(Clone, Debug, PartialEq)]
pub struct Record {
    pub lat: f64,
    pub lon: f64,
    pub label: String,
    /// per [`FIELDS`]
    pub fields: [Option<Place>; 9],
    pub tz: Option<String>,
    pub regions: Vec<Place>,
    pub within: Vec<Place>,
    pub near: Vec<Nearby>,
    pub airport: Option<Nearby>,
    pub water: Option<Nearby>,
    pub disputed: Option<Disputed>,
    /// field -> source, in order
    pub sources: Vec<(String, String)>,
    /// field -> how it was found, in order
    pub matches: Vec<(String, Match)>,
    pub data_version: Option<String>,
}

impl Record {
    /// A field's place by name ("country", "admin1" ...).
    pub fn field(&self, name: &str) -> Option<&Place> {
        FIELDS
            .iter()
            .position(|f| *f == name)
            .and_then(|k| self.fields[k].as_ref())
    }

    /// A field's slot by name, to set or clear it.
    pub fn field_mut(&mut self, name: &str) -> Option<&mut Option<Place>> {
        FIELDS
            .iter()
            .position(|f| *f == name)
            .map(|k| &mut self.fields[k])
    }

    /// The ISO alpha-2 code of the country, if known (`Result.cc`).
    pub fn cc(&self) -> Option<&str> {
        self.fields[0].as_ref().and_then(|c| c.code("iso2"))
    }

    /// Set a field's source, in its place if it has one.
    pub fn set_source(&mut self, field: &str, source: impl Into<String>) {
        let source = source.into();
        match self.sources.iter_mut().find(|(k, _)| k == field) {
            Some(e) => e.1 = source,
            None => self.sources.push((field.to_string(), source)),
        }
    }

    /// Replace places everywhere they appear: `f(field, place)` returns the new place, or None
    /// to keep it. Returns the fields (as Result names them: "country", "regions", "near" ...)
    /// whose place changed, in the order met.
    pub fn map_places(&mut self, mut f: impl FnMut(&str, &Place) -> Option<Place>) -> Vec<&'static str> {
        let mut changed = Vec::new();
        let mut swap = |field: &'static str, p: &mut Place, changed: &mut Vec<&'static str>| {
            if let Some(new) = f(field, p)
                && new != *p
            {
                *p = new;
                changed.push(field);
            }
        };
        for (k, field) in FIELDS.iter().enumerate() {
            if let Some(p) = self.fields[k].as_mut() {
                swap(field, p, &mut changed);
            }
        }
        for p in &mut self.regions {
            swap("regions", p, &mut changed);
        }
        for p in &mut self.within {
            swap("within", p, &mut changed);
        }
        for n in &mut self.near {
            swap("near", &mut n.place, &mut changed);
        }
        if let Some(n) = self.airport.as_mut() {
            swap("airport", &mut n.place, &mut changed);
        }
        if let Some(n) = self.water.as_mut() {
            swap("water", &mut n.place, &mut changed);
        }
        changed
    }

    /// `Result.to_dict()`.
    pub fn to_json(&self) -> Value {
        let mut m = Map::new();
        m.insert("lat".into(), json!(self.lat));
        m.insert("lon".into(), json!(self.lon));
        m.insert("label".into(), json!(self.label));
        for (k, field) in FIELDS.iter().enumerate() {
            if let Some(p) = &self.fields[k] {
                m.insert((*field).into(), p.to_json());
            }
        }
        if let Some(tz) = &self.tz {
            m.insert("tz".into(), json!(tz));
        }
        for (key, list) in [("regions", &self.regions), ("within", &self.within)] {
            if !list.is_empty() {
                m.insert(
                    key.into(),
                    Value::Array(list.iter().map(Place::to_json).collect()),
                );
            }
        }
        if !self.near.is_empty() {
            m.insert(
                "near".into(),
                Value::Array(self.near.iter().map(Nearby::to_json).collect()),
            );
        }
        for (key, n) in [("airport", &self.airport), ("water", &self.water)] {
            if let Some(n) = n {
                m.insert(key.into(), n.to_json());
            }
        }
        if let Some(d) = &self.disputed {
            m.insert("disputed".into(), d.to_json());
        }
        if !self.sources.is_empty() {
            m.insert("sources".into(), pairs_json(&self.sources));
        }
        if !self.matches.is_empty() {
            let matches = self
                .matches
                .iter()
                .map(|(k, x)| (k.clone(), x.to_json()))
                .collect();
            m.insert("matches".into(), Value::Object(matches));
        }
        if let Some(v) = &self.data_version {
            m.insert("data_version".into(), json!(v));
        }
        Value::Object(m)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn places_serialise_as_to_dict() {
        let mut p = Place::new("iso:CA", "Canada", kind::COUNTRY);
        p.set_code("iso2", "CA");
        p.set_code("iso3", "CAN");
        p.bbox = Some([41.7, -141.0, 83.1, -52.6]);
        assert_eq!(
            p.to_json(),
            json!({"id": "iso:CA", "name": "Canada", "kind": "country",
                   "bbox": {"south": 41.7, "west": -141.0, "north": 83.1, "east": -52.6},
                   "codes": {"iso2": "CA", "iso3": "CAN"}})
        );
        assert_eq!(p.code("iso3"), Some("CAN"));
    }

    #[test]
    fn map_places_swaps_everywhere() {
        let p = Place::new("x", "X", kind::LOCALITY);
        let mut r = Record {
            lat: 0.0,
            lon: 0.0,
            label: String::new(),
            fields: Default::default(),
            tz: None,
            regions: vec![p.clone()],
            within: Vec::new(),
            near: Vec::new(),
            airport: None,
            water: None,
            disputed: None,
            sources: Vec::new(),
            matches: Vec::new(),
            data_version: None,
        };
        r.fields[4] = Some(p.clone()); // city
        let changed = r.map_places(|_, q| (q.id == "x").then(|| Place::new("x", "Y", kind::LOCALITY)));
        assert_eq!(changed, ["city", "regions"]);
        assert_eq!(r.field("city").unwrap().name, "Y");
    }
}
