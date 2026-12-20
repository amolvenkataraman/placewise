//! The rule handlers apply runs (`placewise.overrides.rules`): rename and label (names an answer
//! shows), city and region (the display city, the regions a point is in), hide and add (places
//! out of and into an answer), and the tune rules' retiering and reach, applied once at the end.

use serde_json::{Value, json};

use placewise_pack::sphere::haversine_km;

use super::area::{Area, Probe};
use super::rules::{Rule, TUNE_KNOBS};
use super::state::{
    LIST_FIELDS, NEARBY_FIELDS, PLACE_FIELDS, State, aliases_of, id_of, merge, name_of, new_place,
    synthetic_id, with,
};
use super::{Entry, Overrides, Unreadable};

type Out = Result<(), Unreadable>;

impl Overrides {
    fn in_area(
        &self,
        area: &Area,
        entry: &Entry,
        state: &State,
        lat: f64,
        lon: f64,
    ) -> Result<bool, Unreadable> {
        let ids = matches!(area, Area::Place(_)).then(|| state.place_ids());
        let cc = state.cc();
        let probe = Probe {
            cc: cc.as_deref(),
            place_ids: ids.as_ref(),
        };
        area.matches(lat, lon, &probe, |path| {
            self.shapes(entry.base_dir.as_deref(), path)
        })
        .map_err(|message| Unreadable {
            path: match area {
                Area::GeoJson(p) => p.clone(),
                _ => String::new(),
            },
            base_dir: entry.base_dir.clone(),
            message,
        })
    }

    /// Run one entry's rule on the answer.
    pub(super) fn handle(&self, entry: &Entry, state: &mut State, lat: f64, lon: f64) -> Out {
        let origin = entry.origin.as_deref();
        match &entry.rule {
            Rule::Rename { id, name, aliases } => {
                let changed = state.map_places(|place| {
                    if id_of(place) != Some(id.as_str()) {
                        return None;
                    }
                    let old = if name_of(place) != name {
                        vec![name_of(place).to_string()]
                    } else {
                        vec![]
                    };
                    let a = merge(&[&aliases_of(place), &old, aliases]);
                    let p = with(&with(place, "name", json!(name)), "aliases", json!(a));
                    Some((p, entry.origin.clone()))
                });
                if changed > 0 {
                    state.names_changed = entry.origin.clone();
                }
            }
            Rule::Label { within, fields } => {
                if !self.in_area(within, entry, state, lat, lon)? {
                    return Ok(());
                }
                let mut order: Vec<&(String, String)> = fields.iter().collect();
                order.sort_by_key(|(k, _)| k == "label"); // stable: the label text last
                for (name, value) in order {
                    label_field(state, origin, name, value);
                }
            }
            Rule::City {
                locality,
                city,
                within,
            } => {
                let hit = match within {
                    Some(area) => self.in_area(area, entry, state, lat, lon)?,
                    None => id_of(&state.fields["locality"]).is_some_and(|i| Some(i) == locality.as_deref()),
                };
                if !hit {
                    return Ok(());
                }
                let current = &state.fields["city"];
                if !current.is_null() && name_of(current) == city {
                    return Ok(());
                }
                let kind = current
                    .get("kind")
                    .and_then(Value::as_str)
                    .unwrap_or("locality")
                    .to_string();
                state.fields["city"] = new_place(&synthetic_id(origin, city, None), city, &kind, None, &[]);
                state.mark("city", origin);
                state.names_changed = entry.origin.clone();
            }
            Rule::Region {
                id,
                label,
                aliases,
                remove,
                ..
            } => {
                let at = state
                    .list("regions")
                    .iter()
                    .position(|r| id_of(r) == Some(id.as_str()));
                let member = !remove && self.region_member(entry, state, lat, lon)?;
                if !member {
                    if let Some(i) = at {
                        state.list_mut("regions").remove(i);
                        state.mark("regions", origin);
                    }
                    return Ok(());
                }
                match at {
                    None => {
                        let p = new_place(id, label.as_deref().unwrap_or(id), "region", None, aliases);
                        state.list_mut("regions").push(p);
                    }
                    Some(i) => {
                        let current = state.list("regions")[i].clone();
                        let name = label.clone().unwrap_or_else(|| name_of(&current).to_string());
                        let a = merge(&[&aliases_of(&current), aliases]);
                        let p = with(&with(&current, "name", json!(name)), "aliases", json!(a));
                        if p == current {
                            return Ok(());
                        }
                        state.list_mut("regions")[i] = p;
                    }
                }
                state.mark("regions", origin);
            }
            Rule::Hide { id } => hide(state, origin, id),
            Rule::Add {
                kind,
                name,
                point,
                radius_m,
                id,
                within,
            } => {
                let distance = haversine_km(point.0, point.1, lat, lon);
                let hit = match within {
                    Some(area) => self.in_area(area, entry, state, lat, lon)?,
                    None => distance <= radius_m / 1000.0,
                };
                if hit {
                    add(state, origin, kind, name, *point, id.as_deref(), distance);
                }
            }
            Rule::Alias { .. } | Rule::Tune { .. } => {}
        }
        Ok(())
    }

    fn region_member(&self, entry: &Entry, state: &State, lat: f64, lon: f64) -> Result<bool, Unreadable> {
        let Rule::Region { members, polygon, .. } = &entry.rule else {
            return Ok(false);
        };
        let places: Vec<&Value> = PLACE_FIELDS
            .iter()
            .map(|k| &state.fields[*k])
            .filter(|p| !p.is_null())
            .collect();
        for (key, codes) in members {
            for place in &places {
                let value = if key == "id" {
                    place.get("id")
                } else {
                    place.get("codes").and_then(|c| c.get(key))
                };
                if let Some(v) = value.filter(|v| !v.is_null())
                    && codes.iter().any(|c| py_eq(c, v))
                {
                    return Ok(true);
                }
            }
        }
        match polygon {
            Some(p) => self.in_area(&Area::GeoJson(p.clone()), entry, state, lat, lon),
            None => Ok(false),
        }
    }

    /// The tune rules' merged knobs for a place: {knob: (value, origin)}, later rules winning.
    pub fn place_knobs(&self, place: &Value) -> Vec<(&'static str, Value, Option<String>)> {
        let mut hits: Vec<usize> = Vec::new();
        if let Some(id) = id_of(place) {
            hits.extend(self.tune_by_id.get(id).into_iter().flatten());
        }
        if let Some(kind) = place.get("kind").and_then(Value::as_str) {
            hits.extend(self.tune_by_kind.get(kind).into_iter().flatten());
        }
        hits.sort_unstable();
        let mut out: Vec<(&'static str, Value, Option<String>)> = Vec::new();
        for i in hits {
            let entry = &self.entries[i];
            if let Rule::Tune { knobs, .. } = &entry.rule {
                for (k, v) in knobs {
                    out.retain(|(o, _, _)| o != k);
                    out.push((k, v.clone(), entry.origin.clone()));
                }
            }
        }
        out.sort_by_key(|(k, _, _)| TUNE_KNOBS.iter().position(|t| t == k));
        out
    }

    /// Retier places and drop near entries beyond their near_km, citing the rule that did it.
    pub(super) fn apply_tuning(&self, state: &mut State) {
        if self.tune_by_id.is_empty() && self.tune_by_kind.is_empty() {
            return;
        }
        let knob = |place: &Value, name: &str| {
            self.place_knobs(place)
                .into_iter()
                .find(|(k, _, _)| *k == name)
                .map(|(_, v, o)| (v, o))
        };
        state.map_places(|place| {
            let (tier, origin) = knob(place, "tier")?;
            let same = place.get("tier").and_then(Value::as_f64) == tier.as_f64();
            (!same).then(|| (with(place, "tier", tier), origin))
        });
        let too_far = |n: &Value| -> Option<Option<String>> {
            let (limit, origin) = knob(n.get("place")?, "near_km")?;
            let near = n.get("relation").and_then(Value::as_str) == Some("near");
            let km = n.get("distance_km").and_then(Value::as_f64)?;
            (near && km > limit.as_f64()?).then_some(origin)
        };
        let near = std::mem::take(state.list_mut("near"));
        let mut kept = Vec::new();
        for n in near {
            match too_far(&n) {
                Some(origin) => state.mark("near", origin.as_deref()),
                None => kept.push(n),
            }
        }
        state.fields["near"] = Value::Array(kept);
        for k in NEARBY_FIELDS {
            if let Some(origin) = too_far(&state.fields[k]) {
                state.fields[k] = Value::Null;
                state.mark(k, origin.as_deref());
            }
        }
    }
}

/// Python's `==` on two values: numbers by value, everything else as JSON.
fn py_eq(a: &Value, b: &Value) -> bool {
    match (a.as_f64(), b.as_f64()) {
        (Some(x), Some(y)) if a.is_number() && b.is_number() => x == y,
        _ => a == b,
    }
}

/// The kind of place a label rule creates in an empty field.
fn field_kind(field: &str) -> &'static str {
    match field {
        "city" | "locality" => "locality",
        "sublocality" => "sublocality",
        "borough" => "borough",
        "admin1" => "admin1",
        _ => "admin2",
    }
}

fn label_field(state: &mut State, origin: Option<&str>, name: &str, value: &str) {
    if name == "label" {
        state.fields["label"] = json!(value);
        state.fields["label_parts"] = json!([]); // the rule's own text, made of no names
        state.label_set = true;
        state.mark("label", origin);
        return;
    }
    if name == "region" {
        let region = new_place(
            &synthetic_id(origin, value, Some("region")),
            value,
            "region",
            None,
            &[],
        );
        let rid = id_of(&region).map(str::to_string);
        let regions = state.list_mut("regions");
        regions.retain(|r| id_of(r).map(str::to_string) != rid);
        regions.insert(0, region);
        state.mark("regions", origin);
        return;
    }
    let current = state.fields[name].clone();
    if current.is_null() {
        state.fields[name] = new_place(
            &synthetic_id(origin, value, Some(name)),
            value,
            field_kind(name),
            None,
            &[],
        );
    } else if name_of(&current) != value {
        let a = merge(&[&aliases_of(&current), &[name_of(&current).to_string()]]);
        state.fields[name] = with(&with(&current, "name", json!(value)), "aliases", json!(a));
    } else {
        return;
    }
    state.mark(name, origin);
    state.names_changed = origin.map(str::to_string);
}

fn hide(state: &mut State, origin: Option<&str>, id: &str) {
    for k in LIST_FIELDS.iter().chain(&["near"]) {
        let list = state.list_mut(k);
        let before = list.len();
        if *k == "near" {
            list.retain(|n| n.get("place").and_then(id_of) != Some(id));
        } else {
            list.retain(|p| id_of(p) != Some(id));
        }
        if list.len() != before {
            state.mark(k, origin);
        }
    }
    for k in NEARBY_FIELDS {
        if state.fields[k].get("place").and_then(id_of) == Some(id) {
            state.fields[k] = Value::Null;
            state.mark(k, origin);
        }
    }
}

fn add(
    state: &mut State,
    origin: Option<&str>,
    kind: &str,
    name: &str,
    point: (f64, f64),
    id: Option<&str>,
    km: f64,
) {
    let pid = id.map_or_else(|| synthetic_id(origin, name, None), str::to_string);
    let place = new_place(&pid, name, kind, Some(point), &[]);
    let field = match kind {
        "airport" | "water" => {
            // water ON: placewise.engine.geocoder turns it OVER in flight
            let relation = if kind == "airport" { "at" } else { "on" };
            state.fields[kind] = json!({"place": place, "relation": relation, "distance_km": km});
            kind
        }
        _ => {
            let field = if kind == "region" { "regions" } else { "within" };
            let list = state.list_mut(field);
            list.retain(|p| id_of(p) != Some(pid.as_str()));
            list.insert(0, place);
            field
        }
    };
    state.mark(field, origin);
    let near = state.list_mut("near");
    let before = near.len();
    near.retain(|n| n.get("place").and_then(id_of) != Some(pid.as_str()));
    if near.len() != before {
        state.mark("near", origin);
    }
}
