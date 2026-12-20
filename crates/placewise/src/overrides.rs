//! Override rules in a [`Session`] (docs/overrides.md): the same engine the Python package runs
//! (`placewise_engine::overrides`), given its documents as JSON, with GeoJSON areas given inline.

use std::sync::Arc;

use placewise_engine::consts::CITIES;
use placewise_engine::overrides::area::read_geojson;
use placewise_engine::overrides::rules::Layer;
use placewise_engine::overrides::state::compose_label;
use placewise_engine::overrides::{Overrides, Shapes};
use placewise_pack::Container;
use placewise_pack::Ordered;
use placewise_search::{CitiesLayer, Context, SearchData};
use serde_json::{Value, json};

use crate::error::Error;
use crate::session::Session;

impl<C: Container> Session<C> {
    /// Apply override rules from now on, after the repo layer's (while it's on). `documents`, JSON: one
    /// overrides document (`{"rename": [...], ...}`, the app layer, cited as "app"), or a list of
    /// `{"layer", "rules", "origin"?}` (layer "repo", "app" or "local"; origin as answers cite it,
    /// default the layer's name). `geojson`, JSON: {path as a rule names it: GeoJSON}, the
    /// polygons of GeoJSON areas ("" for none). "" or an empty list removes every rule but the repo layer's.
    pub fn set_overrides(&mut self, documents: &str, geojson: &str) -> Result<(), Error> {
        let before = std::mem::replace(&mut self.given, (documents.into(), geojson.into()));
        self.apply_overrides().inspect_err(|_| self.given = before)
    }

    /// Whether the rules start with the repo layer the core embeds
    /// (`placewise_engine::overrides::repo`, the rules the Python package ships and reads from
    /// its `repo_dir`); on when the session opens. Off, only the documents given apply.
    pub fn set_repo_layer(&mut self, on: bool) -> Result<(), Error> {
        let before = std::mem::replace(&mut self.repo_layer, on);
        self.apply_overrides().inspect_err(|_| self.repo_layer = before)
    }

    /// Rebuild the rules from the repo layer (if on) and the documents given.
    pub(crate) fn apply_overrides(&mut self) -> Result<(), Error> {
        let (documents, geojson) = &self.given;
        let documents = match documents.as_str() {
            "" => Ordered::Scalar(Value::Null),
            t => Ordered::parse(t.as_bytes()).map_err(|e| format!("overrides: {e}"))?,
        };
        let geojson: Value = match geojson.as_str() {
            "" => Value::Null,
            t => serde_json::from_str(t).map_err(|e| format!("geojson: {e}"))?,
        };
        let given = match &documents {
            Ordered::Array(list) => list
                .iter()
                .map(|d| {
                    let layer = d.get("layer").and_then(Ordered::as_str).unwrap_or("app");
                    let origin = d.get("origin").and_then(Ordered::as_str).unwrap_or(layer);
                    let rules = d.get("rules").cloned().unwrap_or(Ordered::Object(Vec::new()));
                    Ok((Layer::parse(layer)?, rules, Some(origin.to_string()), None))
                })
                .collect::<Result<Vec<_>, String>>()?,
            Ordered::Scalar(Value::Null) => Vec::new(),
            doc => vec![(Layer::App, doc.clone(), Some("app".to_string()), None)],
        };
        let mut docs = if self.repo_layer {
            placewise_engine::overrides::repo::documents()
        } else {
            Vec::new()
        };
        docs.extend(given);
        let mut shapes = Shapes::new();
        for (path, g) in geojson.as_object().into_iter().flatten() {
            shapes.insert((None, path.clone()), read_geojson(g).map(Arc::new));
        }
        let rules = Overrides::from_documents(&docs, shapes)?;
        // a tune rule for a whole kind sets how far the engine looks (placewise.engine.Geocoder):
        // near_km for localities, and every airport's reach
        let mut settings = crate::options::default_settings();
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
        // the Entities' contexts were looked up under the rules before
        self.contexts = placewise_search::entities::Contexts::default();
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

    /// An answer with the rules applied, its label recomposed after a rename. `airborne`: the
    /// point is high enough to be OVER any water, whose surface a rule that adds one doesn't say
    /// (the labels don't name it, so they stay).
    pub(crate) fn overridden(
        &self,
        answer: Value,
        lat: f64,
        lon: f64,
        airborne: bool,
    ) -> Result<Value, Error> {
        let Some(rules) = &self.overrides else {
            return Ok(answer);
        };
        if !rules.changes_answers() {
            return Ok(answer);
        }
        let mut applied = rules.apply(&answer, lat, lon)?;
        applied.relabel(|r| {
            // offshore labels name a reference place, not the answer's fields
            if r["country"].is_null() && r["admin1"].is_null() {
                r["label"].as_str().unwrap_or_default().to_string()
            } else {
                compose_label(&self.settings.label, r)
            }
        });
        let mut out = applied.result;
        let added = out["sources"]["water"]
            .as_str()
            .is_some_and(|s| s.starts_with("override"));
        if airborne && added && out["water"]["relation"] == "on" {
            out["water"]["relation"] = json!("over");
        }
        Ok(out)
    }

    /// An area's answer with the rules applied over the area (docs/area-lookup.md, "Override
    /// rules"): (answer, straddles, distance ranges).
    #[allow(clippy::type_complexity)]
    pub(crate) fn overridden_area(
        &self,
        answer: Value,
        area: &placewise_engine::area::Area,
        straddles: Vec<String>,
        distances: std::collections::BTreeMap<String, [f64; 2]>,
    ) -> Result<(Value, Vec<String>, std::collections::BTreeMap<String, [f64; 2]>), Error> {
        let Some(rules) = self.overrides.as_ref().filter(|r| r.changes_answers()) else {
            return Ok((answer, straddles, distances));
        };
        let limits = placewise_pack::probe::Limits::default();
        let mut found = rules.apply_area(&answer, &area.parts, &limits, &straddles, &distances)?;
        found.applied.relabel(|r| {
            if r["country"].is_null() && r["admin1"].is_null() {
                r["label"].as_str().unwrap_or_default().to_string()
            } else {
                compose_label(&self.settings.label, r)
            }
        });
        Ok((found.applied.result, found.straddles, found.distances))
    }

    /// Search's Entities after those of the places add rules give the text (renamed places are
    /// renamed as the Entities are built), as the Python package's `Search.find`.
    pub(crate) fn with_override_entities(
        &self,
        found: Value,
        text: &str,
        ctx: &Context,
        limit: usize,
    ) -> Value {
        let Some(rules) = &self.overrides else {
            return found;
        };
        let Value::Array(list) = found else {
            return found;
        };
        let raw = placewise_engine::text::squash(text);
        let country = (ctx.countries.len() == 1)
            .then(|| ctx.countries.iter().next().cloned())
            .flatten();
        let mut added: Vec<Value> = Vec::new();
        for id in rules.resolve_name(&raw, country.as_deref(), ctx.near) {
            if let Some((kind, name, (lat, lon), radius_m)) = rules.added(&id) {
                added.push(placewise_search::entities::added(&id, name, kind, lat, lon, radius_m).to_json());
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
