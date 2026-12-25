//! The answer being rewritten (`placewise.overrides.state`): an answer in `Result.to_dict()` form
//! (as the Python package and the wasm session write it), the fields rules touch held apart,
//! with the helpers rules share for citing themselves and building places.

use std::collections::BTreeSet;

use serde_json::{Map, Value, json};

use crate::results::label::Composed;

/// The admin chain fields.
pub const PLACE_FIELDS: [&str; 8] = [
    "country",
    "admin1",
    "admin2",
    "admin3",
    "city",
    "locality",
    "sublocality",
    "borough",
];
/// Fields holding lists of places.
pub const LIST_FIELDS: [&str; 2] = ["regions", "within"];
/// Fields holding one nearby entry.
pub const NEARBY_FIELDS: [&str; 2] = ["airport", "water"];
/// What answers cite: "override:<origin>".
pub const SOURCE_PREFIX: &str = "override";

/// A Place's fields in `Place.to_dict()` order.
const PLACE_ORDER: [&str; 12] = [
    "id", "name", "kind", "point", "bbox", "tier", "codes", "aliases", "source", "type", "name_en", "names",
];

/// The answer being rewritten.
#[derive(Debug, Clone)]
pub struct State {
    /// label, the admin chain, the nearby fields (Null for none), the list fields and near.
    pub fields: Map<String, Value>,
    pub sources: Map<String, Value>,
    /// A label rule set the label text itself.
    pub label_set: bool,
    /// The origin of the last rule that changed a name.
    pub names_changed: Option<String>,
}

impl State {
    pub fn new(result: &Value) -> Self {
        let mut fields = Map::new();
        let get = |k: &str| result.get(k).cloned().unwrap_or(Value::Null);
        fields.insert(
            "label".into(),
            result.get("label").cloned().unwrap_or_else(|| json!("")),
        );
        for k in PLACE_FIELDS.iter().chain(&NEARBY_FIELDS) {
            fields.insert((*k).into(), get(k));
        }
        for k in LIST_FIELDS.iter().chain(&["near", "label_parts"]) {
            let v = get(k);
            fields.insert((*k).into(), if v.is_array() { v } else { json!([]) });
        }
        let sources = result
            .get("sources")
            .and_then(Value::as_object)
            .cloned()
            .unwrap_or_default();
        Self {
            fields,
            sources,
            label_set: false,
            names_changed: None,
        }
    }

    pub fn mark(&mut self, field: &str, origin: Option<&str>) {
        self.sources.insert(field.into(), json!(tag(origin)));
    }

    /// The answer's country code (`country.codes.iso2`).
    pub fn cc(&self) -> Option<String> {
        self.fields["country"]
            .get("codes")
            .and_then(|c| c.get("iso2"))
            .and_then(Value::as_str)
            .map(str::to_string)
    }

    /// Every id in the admin chain and the list fields.
    pub fn place_ids(&self) -> BTreeSet<String> {
        let mut out = BTreeSet::new();
        for k in PLACE_FIELDS {
            out.extend(id_of(&self.fields[k]).map(str::to_string));
        }
        for k in LIST_FIELDS {
            out.extend(self.list(k).iter().filter_map(id_of).map(str::to_string));
        }
        out
    }

    /// A list field's entries.
    pub fn list(&self, field: &str) -> &Vec<Value> {
        static EMPTY: Vec<Value> = Vec::new();
        self.fields[field].as_array().unwrap_or(&EMPTY)
    }

    pub fn list_mut(&mut self, field: &str) -> &mut Vec<Value> {
        if !self.fields[field].is_array() {
            self.fields.insert(field.into(), json!([]));
        }
        self.fields
            .get_mut(field)
            .and_then(Value::as_array_mut)
            .expect("a list field")
    }

    /// Replace places everywhere they appear: `f(place)` gives (new place, origin) or None. The
    /// number of places changed.
    pub fn map_places(&mut self, mut f: impl FnMut(&Value) -> Option<(Value, Option<String>)>) -> usize {
        let mut used = 0;
        let mut marks: Vec<(&'static str, Option<String>)> = Vec::new();
        let mut swap = |place: &mut Value, field: &'static str| {
            if place.is_null() {
                return;
            }
            if let Some((new, origin)) = f(place)
                && new != *place
            {
                *place = new;
                marks.push((field, origin));
                used += 1;
            }
        };
        for k in PLACE_FIELDS {
            swap(self.fields.get_mut(k).expect("a place field"), k);
        }
        for k in LIST_FIELDS {
            for p in self
                .fields
                .get_mut(k)
                .and_then(Value::as_array_mut)
                .into_iter()
                .flatten()
            {
                swap(p, k);
            }
        }
        for n in self
            .fields
            .get_mut("near")
            .and_then(Value::as_array_mut)
            .into_iter()
            .flatten()
        {
            if let Some(p) = n.get_mut("place") {
                swap(p, "near");
            }
        }
        for k in NEARBY_FIELDS {
            if let Some(p) = self.fields.get_mut(k).and_then(|n| n.get_mut("place")) {
                swap(p, k);
            }
        }
        for (field, origin) in marks {
            self.mark(field, origin.as_deref());
        }
        used
    }

    /// The rewritten answer: `result` with the fields, the sources and the matches still holding
    /// the same place. A field the answer left out stays out while it is empty.
    pub fn finish(self, result: &Value) -> Value {
        let mut out = result.as_object().cloned().unwrap_or_default();
        let before = out.clone();
        for (k, v) in &self.fields {
            let empty = v.is_null() || v.as_array().is_some_and(Vec::is_empty);
            if out.contains_key(k) || !empty {
                out.insert(k.clone(), v.clone());
            }
        }
        if out.contains_key("sources") || !self.sources.is_empty() {
            out.insert("sources".into(), Value::Object(self.sources));
        }
        if let Some(Value::Object(matches)) = before.get("matches") {
            let kept: Map<String, Value> = matches
                .iter()
                .filter(|(k, _)| match self.fields.get(*k) {
                    None => true,
                    Some(new) => same(before.get(*k).unwrap_or(&Value::Null), new),
                })
                .map(|(k, v)| (k.clone(), v.clone()))
                .collect();
            out.insert("matches".into(), Value::Object(kept));
        }
        Value::Object(out)
    }
}

/// Whether two fields hold the same place (by id).
fn same(a: &Value, b: &Value) -> bool {
    a == b || (!a.is_null() && !b.is_null() && id_of(a).is_some() && id_of(a) == id_of(b))
}

/// A place's id.
pub fn id_of(place: &Value) -> Option<&str> {
    place.get("id").and_then(Value::as_str)
}

/// A place's name.
pub fn name_of(place: &Value) -> &str {
    place.get("name").and_then(Value::as_str).unwrap_or_default()
}

/// A place's aliases.
pub fn aliases_of(place: &Value) -> Vec<String> {
    place
        .get("aliases")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
        .unwrap_or_default()
}

/// "override:<origin>", or "override" for a rule without one.
pub fn tag(origin: Option<&str>) -> String {
    match origin {
        Some(o) if !o.is_empty() => format!("{SOURCE_PREFIX}:{o}"),
        _ => SOURCE_PREFIX.to_string(),
    }
}

/// The id of a place a rule creates: it cites the rule, so apps grouping by id can trace it.
pub fn synthetic_id(origin: Option<&str>, name: &str, field: Option<&str>) -> String {
    let base = match origin {
        Some(o) if !o.is_empty() => o.to_string(),
        _ => crate::text::words(&crate::casefold::casefold(name))
            .collect::<Vec<_>>()
            .join("-"),
    };
    match field {
        Some(f) => format!("{SOURCE_PREFIX}:{base}/{f}"),
        None => format!("{SOURCE_PREFIX}:{base}"),
    }
}

/// The names of several groups, each once, in order.
pub fn merge(groups: &[&[String]]) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for g in groups {
        for n in *g {
            if !out.contains(n) {
                out.push(n.clone());
            }
        }
    }
    out
}

/// A new place: id, name, kind, and optionally its point and aliases.
pub fn new_place(id: &str, name: &str, kind: &str, point: Option<(f64, f64)>, aliases: &[String]) -> Value {
    let mut m = Map::new();
    m.insert("id".into(), json!(id));
    m.insert("name".into(), json!(name));
    m.insert("kind".into(), json!(kind));
    if let Some((lat, lon)) = point {
        m.insert("point".into(), json!({"lat": lat, "lon": lon}));
    }
    if !aliases.is_empty() {
        m.insert("aliases".into(), json!(aliases));
    }
    Value::Object(m)
}

/// `place` with a field set (None or an empty list removes it), fields kept in `Place` order.
pub fn with(place: &Value, key: &str, value: Value) -> Value {
    let mut m = place.as_object().cloned().unwrap_or_default();
    if value.is_null() || value.as_array().is_some_and(Vec::is_empty) {
        m.remove(key);
    } else {
        m.insert(key.into(), value);
    }
    let mut out = Map::new();
    for k in PLACE_ORDER {
        if let Some(v) = m.remove(k) {
            out.insert(k.into(), v);
        }
    }
    out.extend(m);
    Value::Object(out)
}

/// The label of an answer in `Result.to_dict()` form after a rule renamed something in it: a label
/// naming the water the point is on still does; an offshore label names a reference place, not the
/// answer's fields, and stays; any other is composed anew ([`compose_label`]).
pub fn relabelled(settings: &crate::results::label::Label, result: &Value) -> Composed {
    let label = result.get("label").and_then(Value::as_str).unwrap_or_default();
    let on_water = |name: &str, text: String| Composed {
        text,
        ..Composed::one("water", name)
    };
    let water = result.get("water").and_then(|w| w.get("place"));
    if let Some(w) = water
        && let Some(text) = crate::results::label::rephrase(label, name_of(w), &aliases_of(w))
    {
        return on_water(name_of(w), text);
    }
    let none = |k: &str| result.get(k).is_none_or(Value::is_null);
    if none("country") && none("admin1") {
        return Composed::text(label.to_string());
    }
    compose_label(settings, result)
}

/// The label of an answer in `Result.to_dict()` form, by the engine's rule
/// ([`crate::results::label::compose`]): what a rename recomposes it from.
pub fn compose_label(settings: &crate::results::label::Label, result: &Value) -> Composed {
    use crate::results::label::{
        Fields, Named, PLACE_FIELDS as LABEL_FIELDS, Park, compose, sublocality_leads,
    };
    let point = |p: &Value| {
        let pt = p.get("point")?;
        Some((pt.get("lat")?.as_f64()?, pt.get("lon")?.as_f64()?))
    };
    let mut f = Fields::default();
    for (k, field) in LABEL_FIELDS.iter().enumerate() {
        f.places[k] = result.get(*field).filter(|p| p.is_object()).map(|p| Named {
            name: name_of(p),
            point: point(p),
            km: result
                .get("matches")
                .and_then(|m| m.get(*field))
                .and_then(|m| m.get("distance_km"))
                .and_then(Value::as_f64),
        });
    }
    let sources = result.get("sources");
    let source = sources.and_then(|s| s.get("sublocality"));
    // a rename cites its rule as the source: then the label as it was tells
    let first = result.get("label_parts").and_then(|p| p.get(0)?.get("field"));
    f.sublocality_leads = sublocality_leads(source.and_then(Value::as_str))
        || first.and_then(Value::as_str) == Some("sublocality");
    f.country_en = result
        .get("country")
        .and_then(|c| c.get("name_en"))
        .and_then(Value::as_str);
    f.region = result.get("regions").and_then(|r| r.get(0)).map(name_of);
    for p in result
        .get("within")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
    {
        let bbox = p.get("bbox").and_then(|b| {
            Some([
                b.get("south")?.as_f64()?,
                b.get("west")?.as_f64()?,
                b.get("north")?.as_f64()?,
                b.get("east")?.as_f64()?,
            ])
        });
        f.within.push(Park {
            name: name_of(p),
            tier: p.get("tier").and_then(Value::as_i64),
            designation: p
                .get("codes")
                .and_then(|c| c.get("designation"))
                .and_then(Value::as_str),
            bbox,
        });
    }
    let nearby = |k: &str| result.get(k).and_then(|n| n.get("place")).map(name_of);
    f.airport = nearby("airport");
    f.water = nearby("water");
    compose(settings, &f)
}
