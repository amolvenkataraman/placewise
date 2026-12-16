//! Override rules in a [`Session`] (docs/overrides.md): the same engine the Python package runs
//! (`placewise_engine::overrides`), given its documents as JSON, with GeoJSON areas given inline.

use std::sync::Arc;

use placewise_engine::consts::CITIES;
use placewise_engine::overrides::area::read_geojson;
use placewise_engine::overrides::rules::Layer;
use placewise_engine::overrides::state::compose_label;
use placewise_engine::overrides::{Overrides, Shapes};
use placewise_pack::Container;
use placewise_search::{CitiesLayer, Context, SearchData};
use serde_json::{Value, json};

use super::{Failure, Session, fail};

impl<C: Container> Session<C> {
    /// Apply override rules from now on. `documents`: one overrides document (`{"rename": [...],
    /// ...}`, the app layer, cited as "app"), or a list of `{"layer", "rules", "origin"?}` (layer
    /// "repo", "app" or "local"; origin as answers cite it, default the layer's name). `geojson`:
    /// {path as a rule names it: GeoJSON}, the polygons of GeoJSON areas. An empty list removes
    /// every rule.
    pub fn set_overrides(&mut self, documents: &Value, geojson: &Value) -> Result<(), Failure> {
        let docs = match documents {
            Value::Array(list) => list
                .iter()
                .map(|d| {
                    let layer = d.get("layer").and_then(Value::as_str).unwrap_or("app");
                    let origin = d.get("origin").and_then(Value::as_str).unwrap_or(layer);
                    let rules = d.get("rules").cloned().unwrap_or_else(|| json!({}));
                    Ok((Layer::parse(layer)?, rules, Some(origin.to_string()), None))
                })
                .collect::<Result<Vec<_>, String>>()?,
            Value::Null => Vec::new(),
            doc => vec![(Layer::App, doc.clone(), Some("app".to_string()), None)],
        };
        let mut shapes = Shapes::new();
        for (path, g) in geojson.as_object().into_iter().flatten() {
            shapes.insert((None, path.clone()), read_geojson(g).map(Arc::new));
        }
        let rules = Overrides::from_documents(&docs, shapes)?;
        // a tune rule for a whole kind sets how far the engine looks (placewise.engine.Geocoder):
        // near_km for localities, and every airport's reach
        let mut settings = super::default_settings();
        let kind_km = |kind: &str| {
            rules
                .tuning(None, Some(kind))
                .into_iter()
                .find(|(k, _)| *k == "near_km")
                .and_then(|(_, v)| v.as_f64())
        };
        if let Some(km) = kind_km("locality") {
            settings.near_km = km;
        }
        if let (Some(km), Some(a)) = (kind_km("airport"), settings.airports.as_mut()) {
            a.reach_km = km;
            a.large_km = km;
        }
        self.settings = settings;
        let hidden = rules.hidden_ids();
        self.search = SearchData::new(self.packs.len(), hidden, self.cities_layer());
        self.overrides = (!rules.entries().is_empty()).then_some(rules);
        Ok(())
    }

    /// Every rule: `[{"layer", "type", "origin", "rule"}]`.
    pub fn explain_overrides(&self) -> Value {
        Value::Array(
            self.overrides
                .as_ref()
                .map(Overrides::explain)
                .unwrap_or_default(),
        )
    }

    fn cities_layer(&self) -> Option<CitiesLayer> {
        self.packs
            .iter()
            .position(|p| p.manifest().layers.iter().any(|l| l == CITIES))
            .map(|pos| CitiesLayer {
                pack: pos as u32,
                layer: CITIES.to_string(),
            })
    }

    /// An answer with the rules applied, its label recomposed after a rename.
    pub(super) fn overridden(&self, answer: Value, lat: f64, lon: f64) -> Result<Value, Failure> {
        let Some(rules) = &self.overrides else {
            return Ok(answer);
        };
        if !rules.changes_answers() {
            return Ok(answer);
        }
        let mut applied = rules.apply(&answer, lat, lon).map_err(fail)?;
        applied.relabel(|r| {
            // offshore labels name a reference place, not the answer's fields
            if r["country"].is_null() && r["admin1"].is_null() {
                r["label"].as_str().unwrap_or_default().to_string()
            } else {
                compose_label(&self.settings.label, r)
            }
        });
        Ok(applied.result)
    }

    /// Search's entities with renamed places' names, after the places add rules give the text.
    pub(super) fn with_override_entities(
        &self,
        found: Value,
        text: &str,
        ctx: &Context,
        limit: usize,
    ) -> Value {
        let Some(rules) = &self.overrides else {
            return found;
        };
        let Value::Array(mut list) = found else {
            return found;
        };
        for e in &mut list {
            let id = e.get("id").and_then(Value::as_str).map(str::to_string);
            if let Some((name, _)) = id.as_deref().and_then(|i| rules.renamed(i)) {
                e["name"] = json!(name);
            }
        }
        let raw = placewise_engine::text::squash(text);
        let country = (ctx.countries.len() == 1)
            .then(|| ctx.countries.iter().next().cloned())
            .flatten();
        let mut added: Vec<Value> = Vec::new();
        for id in rules.resolve_name(&raw, country.as_deref(), ctx.near) {
            if let Some((kind, name, (lat, lon), radius_m)) = rules.added(&id) {
                added.push(json!({
                    "id": id, "name": name, "kind": kind, "point": {"lat": lat, "lon": lon},
                    "radius_km": radius_m / 1000.0, "score": 1.0,
                }));
            }
        }
        if added.is_empty() {
            return Value::Array(list);
        }
        added.extend(list);
        added.truncate(limit);
        Value::Array(added)
    }
}
