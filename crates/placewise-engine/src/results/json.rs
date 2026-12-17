//! A point's answer as JSON in `placewise.model.Result.to_dict()`'s shape (what the override
//! rules read and rewrite, `crate::overrides`), from its [`Point`]: every field's Place (with the
//! layer row it is made from: `layer`, `row`, `make`), time zone, regions, parks, nearby places,
//! disputed, sources and matches. The wasm build answers this; search's Entities read their
//! context from it.

use placewise_pack::{Container, Error};
use serde_json::{Map, Value, json};

use super::label::PLACE_FIELDS;
use super::places::{Facts, PlaceRef};
use super::{ADMIN1, COUNTRY, Nearby, Point};
use crate::Engine;

impl<C: Container> Engine<C> {
    /// The answer of point (`lat`, `lon`), its Places made with `facts`.
    pub fn result_json(
        &self,
        facts: &mut Facts<'_, C>,
        lat: f64,
        lon: f64,
        p: Point,
    ) -> Result<Value, Error> {
        let mut r = Map::new();
        r.insert("lat".into(), json!(lat));
        r.insert("lon".into(), json!(lon));
        r.insert("label".into(), json!(p.label));
        for (k, field) in PLACE_FIELDS.iter().enumerate() {
            let v = match p.fields[k] {
                Some(pr) => self.place_json(facts, pr)?,
                None => Value::Null,
            };
            r.insert((*field).into(), v);
        }
        r.insert("tz".into(), json!(p.tz.as_deref()));
        let places = |facts: &mut Facts<'_, C>, list: &[PlaceRef]| -> Result<Value, Error> {
            list.iter()
                .map(|&pr| self.place_json(facts, pr))
                .collect::<Result<Vec<_>, _>>()
                .map(Value::Array)
        };
        r.insert("regions".into(), places(facts, &p.regions)?);
        r.insert("within".into(), places(facts, &p.within)?);
        let near = p
            .near
            .iter()
            .map(|n| self.nearby_json(facts, n))
            .collect::<Result<Vec<_>, _>>()?;
        r.insert("near".into(), Value::Array(near));
        for (key, n) in [("airport", &p.airport), ("water", &p.water)] {
            let v = match n {
                Some(n) => self.nearby_json(facts, n)?,
                None => Value::Null,
            };
            r.insert(key.into(), v);
        }
        r.insert("disputed".into(), self.disputed_json(facts, &p)?);
        let mut sources = Map::new();
        for (k, v) in &p.sources.0 {
            sources.insert((*k).into(), json!(v));
        }
        r.insert("sources".into(), Value::Object(sources));
        let mut matches = Map::new();
        for &(k, rel, km) in &p.matches {
            let km = if rel.as_str() == "within" { Some(0.0) } else { km };
            matches.insert(
                PLACE_FIELDS[k].into(),
                json!({"distance_km": km, "relation": rel.as_str()}),
            );
        }
        r.insert("matches".into(), Value::Object(matches));
        Ok(Value::Object(r))
    }

    /// A Place as the Python package's `Place.to_dict()` has it (the makers), plus the layer row
    /// it is made from (`layer`, `row`) and how (`make`, when not the layer's own).
    pub fn place_json(&self, facts: &mut Facts<'_, C>, pr: PlaceRef) -> Result<Value, Error> {
        let mut v = facts.place(pr)?.to_json();
        if let Value::Object(m) = &mut v {
            m.insert("layer".into(), json!(self.catalog.key(pr.layer)));
            m.insert("row".into(), json!(pr.row));
            if !pr.make.code().is_empty() {
                m.insert("make".into(), json!(pr.make.code()));
            }
        }
        Ok(v)
    }

    fn nearby_json(&self, facts: &mut Facts<'_, C>, n: &Nearby) -> Result<Value, Error> {
        let mut m = Map::new();
        if let Some(b) = n.bearing {
            m.insert("bearing_deg".into(), json!(b));
        }
        if let Some(c) = n.compass {
            m.insert("compass".into(), json!(c));
        }
        m.insert("distance_km".into(), json!(n.km));
        m.insert("place".into(), self.place_json(facts, n.place)?);
        m.insert("relation".into(), json!(n.relation.as_str()));
        Ok(Value::Object(m))
    }

    fn disputed_json(&self, facts: &mut Facts<'_, C>, p: &Point) -> Result<Value, Error> {
        let Some(d) = &p.disputed else {
            return Ok(Value::Null);
        };
        let admin1 = self.admin.admin1;
        let mut admin1_name = String::new();
        if d.sub >= 0 || d.foreign >= 0 {
            let row = if d.sub >= 0 { d.sub } else { d.aidx };
            // the admin1's stored name, as the Python engine names a disputed area after it (not
            // the name the names tables resolve for the query's languages)
            if let (Some(layer), Ok(row)) = (admin1, usize::try_from(row)) {
                let cat = facts.cat();
                admin1_name = match cat.strs_or_empty(layer, "name")?.get(row) {
                    "" => cat.strs_or_empty(layer, "id")?.get(row).to_string(),
                    n => n.to_string(),
                };
            }
        }
        let found = self
            .admin
            .disputed(d.cidx, d.area, d.sub, d.foreign, &d.applied, || admin1_name);
        Ok(match found {
            Some(mut x) => {
                // the view's name in the query's languages, where the tables have one
                if !x.languages.is_empty() {
                    let anchor = [ADMIN1, COUNTRY]
                        .into_iter()
                        .find_map(|f| p.fields[f])
                        .map(|r| (r.layer, r.row));
                    let over: Vec<(&str, &str)> = x
                        .languages
                        .iter()
                        .map(|(t, s)| (t.as_str(), s.as_str()))
                        .collect();
                    if let Some(n) = facts.over_name(anchor, &over)? {
                        x.name = n;
                    }
                }
                let mut views = Map::new();
                for (k, v) in x.views {
                    views.insert(k, json!(v));
                }
                let mut names = Map::new();
                for (k, v) in x.names {
                    names.insert(k, json!(v));
                }
                let by = (!x.administered_by.is_empty()).then_some(x.administered_by);
                json!({
                    "administered_by": by,
                    "applied_view": d.applied,
                    "claimants": x.claimants.into_iter().collect::<Vec<_>>(),
                    "decision": x.decision,
                    "locked": false,
                    "name": x.name,
                    "names": names,
                    "views": views,
                })
            }
            None => Value::Null,
        })
    }
}
