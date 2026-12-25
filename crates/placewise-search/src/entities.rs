//! Entities from ranked candidates (`placewise.model.Entity`): the place (id, name, kind, codes,
//! aliases, names), its point, box, radius and (on request) outline, and where it is (city,
//! region, country), looked up for all results at once and cached ([`Contexts`]).
//!
//! Context comes from reverse lookup's country and admin1 rules on the de facto view, and from a
//! full reverse lookup ([`Lookups`]) when another worldview applies or a city is wanted
//! (neighbourhoods, postal codes, airports, landmarks). Either way it carries how each part was
//! found (`Result.matches`) and which of country and region are unsure: not inside the polygon,
//! or near another one's coarse border ([`near_border`]).
//!
//! Every client builds its Entities here: the Python package (whose full lookups apply its
//! override rules, so it answers [`Lookups`] itself) and the wasm build ([`EngineLookups`]).

use std::collections::BTreeMap;
use std::sync::Mutex;

use placewise_engine::Engine;
use placewise_engine::catalog::LayerId;
use placewise_engine::consts::{DE_FACTO, OFFICE_SOURCES};
use placewise_engine::names::Prefs;
use placewise_engine::naming::rules::office_area_name;
use placewise_engine::overrides::Overrides;
use placewise_engine::overrides::rules::Rule as OverrideRule;
use placewise_engine::overrides::state::compose_label;
use placewise_engine::results::label::{ADMIN1, COUNTRY, Composed, PLACE_FIELDS};
use placewise_engine::results::place::{Match, Place, bbox_json, point_json};
use placewise_engine::results::places::PlaceRef;
use placewise_engine::results::{Relation, Settings, Sources, matches};
use placewise_engine::worldview::Order;
use placewise_pack::sphere::MEAN_RADIUS_KM;
use placewise_pack::{Container, Dtype, FieldType};
use serde_json::{Map, Value, json};

use crate::Error;
use crate::consts::{
    CODE_COLUMNS, CONTEXT_BORDER_KM, CONTEXT_LEVEL_DEFAULT, GEO_SCHEME, PLACE_KINDS, REVERSE_CACHE_SIZE,
    context_level,
};
use crate::search::Search;

/// The worldview order entry an operator lock adds (`placewise.search.entities.Contexts`): it
/// keys the cache but is no worldview.
pub const LOCKED: &str = "locked";

/// What `find` returns (`placewise.model.Entity`).
#[derive(Clone, Debug, PartialEq)]
pub struct Entity {
    pub place: Place,
    /// (lat, lon), inside the place
    pub point: (f64, f64),
    /// (south, west, north, east)
    pub bbox: [f64; 4],
    pub radius_km: f64,
    /// rings of (lat, lon), every polygon's (asked for with `geometry`)
    pub outline: Option<Vec<Vec<(f64, f64)>>>,
    pub city: Option<String>,
    pub region: Option<String>,
    pub country: Option<String>,
    pub score: f64,
    pub alternates: Vec<Place>,
    /// "city" | "region" | "country" -> how it was found
    pub context_matches: Vec<(&'static str, Match)>,
    pub context_certain: bool,
    /// `Result.disputed` of a lookup at `point` (null: nobody disputes it)
    pub disputed: Value,
}

impl Entity {
    /// `Entity.to_dict()`: fields in order, None and empty values left out.
    pub fn to_json(&self) -> Value {
        let mut m = Map::new();
        m.insert("place".into(), self.place.to_json());
        m.insert("point".into(), point_json(self.point.0, self.point.1));
        m.insert("bbox".into(), bbox_json(self.bbox));
        m.insert("radius_km".into(), json!(self.radius_km));
        if let Some(rings) = &self.outline {
            let rings: Vec<Value> = rings
                .iter()
                .map(|r| Value::Array(r.iter().map(|&(a, b)| json!([a, b])).collect()))
                .collect();
            m.insert("outline".into(), json!({ "rings": rings }));
        }
        for (k, v) in [
            ("city", &self.city),
            ("region", &self.region),
            ("country", &self.country),
        ] {
            if let Some(v) = v {
                m.insert(k.into(), json!(v));
            }
        }
        m.insert("score".into(), json!(self.score));
        if !self.alternates.is_empty() {
            let alts = self.alternates.iter().map(Place::to_json).collect();
            m.insert("alternates".into(), Value::Array(alts));
        }
        if !self.context_matches.is_empty() {
            let ms = self
                .context_matches
                .iter()
                .map(|(k, v)| ((*k).to_string(), v.to_json()))
                .collect();
            m.insert("context_matches".into(), Value::Object(ms));
        }
        m.insert("context_certain".into(), json!(self.context_certain));
        if let Some(d) = self.disputed.as_object() {
            // `to_dict()` form: None and empty values left out
            let empty = |v: &Value| {
                v.is_null()
                    || v.as_array().is_some_and(Vec::is_empty)
                    || v.as_object().is_some_and(Map::is_empty)
            };
            let kept = d.iter().filter(|(_, v)| !empty(v));
            let kept = kept.map(|(k, v)| (k.clone(), v.clone())).collect();
            m.insert("disputed".into(), Value::Object(kept));
        }
        Value::Object(m)
    }
}

/// Where a point is, as an Entity's context reads it.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Whereabouts {
    pub city: Option<String>,
    /// the admin1's name
    pub region: Option<String>,
    /// ISO alpha-2
    pub country: Option<String>,
    /// the admin1's code ("CA" of US-CA)
    pub admin1: Option<String>,
    /// "city" | "region" | "country" -> how each was found
    pub matches: Vec<(&'static str, Match)>,
    /// whether the country, the region aren't guaranteed
    pub unsure: (bool, bool),
    /// `Result.disputed` of the point (null: none)
    pub disputed: Value,
}

/// What a full reverse lookup (`Result`) says of a point, for its [`Whereabouts`]: each part's
/// name (the city, else the locality) and match, the admin1's code (after "XX-" in its `iso`
/// code), the admin1's source and the label.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Seen {
    pub city: Option<(String, Option<Match>)>,
    pub region: Option<(String, Option<Match>)>,
    pub admin1: Option<String>,
    /// ISO alpha-2 (`Result.cc`)
    pub country: Option<(String, Option<Match>)>,
    /// `Result.sources["admin1"]` ("" for none)
    pub admin1_source: String,
    pub label: String,
    /// `Result.disputed` (null: none)
    pub disputed: Value,
}

/// Full reverse lookups for context: the application's (the Python package applies its
/// override rules to them), or the engine's own ([`EngineLookups`]).
pub trait Lookups {
    /// What reverse lookup (`near` off; `everything` the whole Result, else only the places the
    /// points are in) says of each point under worldview order `view` (empty: the default).
    fn seen(&self, lat: &[f64], lon: &[f64], view: &[String], everything: bool) -> Result<Vec<Seen>, Error>;
}

/// [`Lookups`] by the core: the engine's answers (`Result.to_dict()` JSON) with the override
/// rules applied (the label recomposed after a rename), naming places with `prefs`.
pub struct EngineLookups<'a, C: Container> {
    pub engine: &'a Engine<C>,
    /// the lookup settings (`near`, `everything` and the parks are set per call)
    pub settings: &'a Settings,
    pub prefs: &'a Prefs,
    pub overrides: Option<&'a Overrides>,
    /// whether a rule could set the city from the parks a point is in (a city rule)
    pub rules_read_parks: bool,
}

/// Whether any rule could set a city from the parks a point is in (a city rule; the Python
/// package's `Geocoder._rules_read_parks`).
pub fn rules_read_parks(o: Option<&Overrides>) -> bool {
    o.is_some_and(|o| {
        o.entries()
            .iter()
            .any(|e| matches!(e.rule, OverrideRule::City { .. }))
    })
}

/// The override rules' renames, by place id (a later rule wins).
pub fn renames(o: Option<&Overrides>) -> BTreeMap<String, Rename> {
    let mut out = BTreeMap::new();
    for e in o.map(Overrides::entries).unwrap_or_default() {
        if let OverrideRule::Rename { id, name, aliases } = &e.rule {
            out.insert(
                id.clone(),
                Rename {
                    name: name.clone(),
                    aliases: aliases.clone(),
                },
            );
        }
    }
    out
}

fn json_match(v: &Value) -> Option<Match> {
    Some(Match {
        relation: v.get("relation")?.as_str()?.to_string(),
        distance_km: v.get("distance_km").and_then(Value::as_f64),
        derived: v.get("derived").and_then(Value::as_bool).unwrap_or(false),
        accuracy: v.get("accuracy").and_then(Value::as_f64),
    })
}

impl Seen {
    /// What an answer (`Result.to_dict()` JSON) says of its point.
    pub fn of_result(r: &Value) -> Self {
        let place = |f: &str| r.get(f).filter(|p| p.is_object());
        let name = |p: &Value| p.get("name").and_then(Value::as_str).unwrap_or("").to_string();
        let found = |f: &str| r.get("matches").and_then(|m| m.get(f)).and_then(json_match);
        let mut seen = Seen {
            label: r.get("label").and_then(Value::as_str).unwrap_or("").to_string(),
            admin1_source: r
                .get("sources")
                .and_then(|s| s.get("admin1"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string(),
            disputed: r.get("disputed").cloned().unwrap_or_default(),
            ..Seen::default()
        };
        let city = if place("city").is_some() {
            "city"
        } else {
            "locality"
        };
        if let Some(p) = place(city) {
            seen.city = Some((name(p), found(city)));
        }
        if let Some(p) = place("admin1") {
            let iso = p
                .get("codes")
                .and_then(|c| c.get("iso"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let code = iso.split_once('-').map_or("", |(_, t)| t);
            seen.admin1 = (!code.is_empty()).then(|| code.to_string());
            seen.region = Some((name(p), found("admin1")));
        }
        if let Some(cc) = place("country")
            .and_then(|p| p.get("codes"))
            .and_then(|c| c.get("iso2"))
            .and_then(Value::as_str)
        {
            seen.country = Some((cc.to_string(), found("country")));
        }
        seen
    }
}

impl<C: Container> Lookups for EngineLookups<'_, C> {
    fn seen(&self, lat: &[f64], lon: &[f64], view: &[String], everything: bool) -> Result<Vec<Seen>, Error> {
        let view: Vec<String> = if view.is_empty() {
            vec![DE_FACTO.to_string()]
        } else {
            view.to_vec()
        };
        let order = Order::new(&view);
        let mut s = self.settings.clone();
        s.near = false;
        s.everything = everything;
        s.parks = everything || self.rules_read_parks;
        if !everything {
            s.airports = None;
        }
        let points = self.engine.results(&order, lat, lon, None, &s, self.prefs)?;
        let mut facts = self.engine.facts(Some(self.prefs))?;
        let mut out = Vec::with_capacity(points.len());
        for (i, p) in points.into_iter().enumerate() {
            let mut r = self.engine.result_json(&mut facts, lat[i], lon[i], p)?;
            if let Some(o) = self.overrides.filter(|o| o.changes_answers()) {
                let mut applied = o
                    .apply(&r, lat[i], lon[i])
                    .map_err(|e| Error::Host(format!("{}: {}", e.path, e.message)))?;
                applied.relabel(|r| {
                    // offshore labels name a reference place, not the answer's fields
                    if r["country"].is_null() && r["admin1"].is_null() {
                        Composed::text(r["label"].as_str().unwrap_or_default().to_string())
                    } else {
                        compose_label(&s.label, r)
                    }
                });
                r = applied.result;
            }
            out.push(Seen::of_result(&r));
        }
        Ok(out)
    }
}

/// Per point, whether the outlines of two or more countries (admin1 units) of the world pack
/// come within [`CONTEXT_BORDER_KM`], so a coarse border may put it on the wrong side: (country,
/// admin1). A coast with nothing across it isn't a border: only one outline is near.
pub fn near_border<C: Container>(
    engine: &Engine<C>,
    lat: &[f64],
    lon: &[f64],
) -> Result<Vec<(bool, bool)>, Error> {
    let mut out = vec![(false, false); lat.len()];
    for (k, layer) in [engine.admin.countries, engine.admin.admin1]
        .into_iter()
        .enumerate()
    {
        let Some(id) = layer.filter(|_| !lat.is_empty()) else {
            continue;
        };
        let (points, _, _) = engine
            .catalog
            .polygons(id)?
            .near_boundary(lat, lon, CONTEXT_BORDER_KM);
        let mut count = vec![0usize; lat.len()];
        for q in points {
            count[q as usize] += 1;
        }
        for (i, &c) in count.iter().enumerate() {
            if c >= 2 {
                if k == 0 {
                    out[i].0 = true;
                } else {
                    out[i].1 = true;
                }
            }
        }
    }
    Ok(out)
}

/// Which of country and region aren't guaranteed: found other than inside the polygon, or near
/// another outline (`near`); admin1 border flags only matter where the world pack's admin1
/// decided the region.
fn unsure(matches: &[(&'static str, Match)], near: (bool, bool), world_admin1: bool) -> (bool, bool) {
    let doubt = |field: &str, close: bool| {
        matches
            .iter()
            .find(|(k, _)| *k == field)
            .is_some_and(|(_, m)| m.relation != Relation::Within.as_str() || close)
    };
    (doubt("country", near.0), doubt("region", near.1 && world_admin1))
}

impl Whereabouts {
    /// The context of a full reverse lookup; `near` the point's [`near_border`] flags,
    /// `world_admin1` the world admin1 layer's source prefix ("world/admin1:").
    pub fn of_seen(seen: &Seen, near: (bool, bool), world_admin1: &str) -> Self {
        let mut matches = Vec::new();
        for (field, part) in [
            ("city", &seen.city),
            ("region", &seen.region),
            ("country", &seen.country),
        ] {
            if let Some((_, Some(m))) = part {
                matches.push((field, m.clone()));
            }
        }
        let unsure = unsure(&matches, near, seen.admin1_source.starts_with(world_admin1));
        Self {
            city: seen.city.as_ref().map(|c| c.0.clone()),
            region: seen.region.as_ref().map(|c| c.0.clone()),
            country: seen.country.as_ref().map(|c| c.0.clone()),
            admin1: seen.admin1.clone(),
            matches,
            unsure,
            disputed: seen.disputed.clone(),
        }
    }
}

/// The world admin1 layer's source prefix ("world/admin1:"), as `Result.sources` names it.
pub fn world_admin1<C: Container>(engine: &Engine<C>) -> String {
    let key = engine
        .admin
        .admin1
        .map_or(placewise_engine::consts::ADMIN1, |id| engine.catalog.key(id));
    format!("{key}:")
}

/// Country and admin1 of points as reverse lookup has them on the de facto view (the containing
/// polygons, or just off a coast the nearest within the territorial sea), with their matches;
/// and what disputes them, named in `prefs`' languages; nothing without a countries layer.
pub fn de_facto<C: Container>(
    engine: &Engine<C>,
    lat: &[f64],
    lon: &[f64],
    near: &[(bool, bool)],
    prefs: &Prefs,
) -> Result<Vec<Whereabouts>, Error> {
    let n = lat.len();
    let admin = &engine.admin;
    let Some(countries) = admin.countries.filter(|_| n > 0) else {
        return Ok(vec![Whereabouts::default(); n]);
    };
    let order = Order::new(&[DE_FACTO]);
    let a = engine.admin_answer(&order, lat, lon)?;
    let cat = &engine.catalog;
    let states = engine.admin1_named(&a)?;
    let facts = engine.facts(None)?;
    let mut named = engine.facts(Some(prefs))?;
    let text = |s: &str| (!s.is_empty()).then(|| s.to_string());
    let mut out = Vec::with_capacity(n);
    for i in 0..n {
        let country = if admin.worldviews.is_some() {
            text(admin.iso2_of_view(&a, i))
        } else {
            None
        };
        let state = &states[i];
        let (admin1, region) = (text(&state.code), text(&state.name));
        let mut found = Vec::new();
        if country.is_some() {
            let mut fields: [Option<PlaceRef>; PLACE_FIELDS.len()] = [None; PLACE_FIELDS.len()];
            let mut sources = Sources::default();
            if let Ok(row) = usize::try_from(a.cidx[i]) {
                fields[COUNTRY] = Some(PlaceRef::own(countries, row));
                sources.0.push((
                    "country",
                    format!("{}:{}", cat.key(countries), a.cmode[i].as_str()),
                ));
            }
            if let Some((layer, row)) = state.at.filter(|_| admin1.is_some() || state.official) {
                fields[ADMIN1] = Some(PlaceRef::own(layer, row));
                sources.0.push(("admin1", state.source.clone()));
            }
            for (k, rel, km) in matches::matches(&facts, &fields, &sources, lat[i], lon[i], None, None)? {
                let field = if k == COUNTRY { "country" } else { "region" };
                let m = Match {
                    relation: rel.as_str().to_string(),
                    distance_km: km,
                    derived: false,
                    accuracy: None,
                };
                found.push((field, m));
            }
        }
        let unsure = unsure(&found, near[i], !state.official);
        out.push(Whereabouts {
            city: None,
            region,
            country,
            admin1,
            matches: found,
            unsure,
            disputed: engine.disputed_of_answer(&mut named, &a, &order, i)?,
        });
    }
    Ok(out)
}

type Key = (String, String, bool, Vec<String>, Vec<String>);

/// Points' [`Whereabouts`] per worldview and languages, with an LRU cache
/// (`placewise.search.entities.Contexts`).
pub struct Contexts {
    size: usize,
    cache: Mutex<Lru>,
}

#[derive(Default)]
struct Lru {
    tick: u64,
    items: BTreeMap<Key, (u64, Whereabouts)>,
    ages: BTreeMap<u64, Key>,
}

impl Lru {
    fn get(&mut self, k: &Key) -> Option<Whereabouts> {
        let (age, value) = self.items.get_mut(k)?;
        self.ages.remove(age);
        self.tick += 1;
        *age = self.tick;
        self.ages.insert(self.tick, k.clone());
        Some(value.clone())
    }

    fn put(&mut self, k: Key, v: Whereabouts, size: usize) {
        self.tick += 1;
        if let Some((age, _)) = self.items.insert(k.clone(), (self.tick, v)) {
            self.ages.remove(&age);
        }
        self.ages.insert(self.tick, k);
        while self.items.len() > size {
            let Some((_, oldest)) = self.ages.pop_first() else {
                break;
            };
            self.items.remove(&oldest);
        }
    }
}

impl Default for Contexts {
    fn default() -> Self {
        Self::new(REVERSE_CACHE_SIZE)
    }
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(std::sync::PoisonError::into_inner)
}

impl Contexts {
    /// A cache of `size` points' contexts.
    pub fn new(size: usize) -> Self {
        Self {
            size,
            cache: Mutex::default(),
        }
    }

    /// The [`Whereabouts`] of each point; `want_city`: from a full lookup (a city is wanted);
    /// `order`: the worldview order (with [`LOCKED`] when an operator locked it); `languages`
    /// keys the cache by how the full lookups name places.
    #[allow(clippy::too_many_arguments)]
    pub fn get<C: Container>(
        &self,
        engine: &Engine<C>,
        lookups: &dyn Lookups,
        lat: &[f64],
        lon: &[f64],
        want_city: &[bool],
        order: &[String],
        languages: &[String],
        prefs: &Prefs,
    ) -> Result<Vec<Whereabouts>, Error> {
        let keys: Vec<Key> = (0..lat.len())
            .map(|i| {
                (
                    format!("{:.5}", lat[i]),
                    format!("{:.5}", lon[i]),
                    want_city[i],
                    order.to_vec(),
                    languages.to_vec(),
                )
            })
            .collect();
        let mut out: Vec<Option<Whereabouts>> = {
            let mut cache = lock(&self.cache);
            keys.iter().map(|k| cache.get(k)).collect()
        };
        let todo: Vec<usize> = (0..out.len()).filter(|&i| out[i].is_none()).collect();
        if !todo.is_empty() {
            let pick = |v: &[f64]| todo.iter().map(|&i| v[i]).collect::<Vec<_>>();
            let city: Vec<bool> = todo.iter().map(|&i| want_city[i]).collect();
            let found = compute(engine, lookups, &pick(lat), &pick(lon), &city, order, prefs)?;
            let mut cache = lock(&self.cache);
            for (&i, w) in todo.iter().zip(found) {
                cache.put(keys[i].clone(), w.clone(), self.size);
                out[i] = Some(w);
            }
        }
        Ok(out.into_iter().map(Option::unwrap_or_default).collect())
    }
}

fn compute<C: Container>(
    engine: &Engine<C>,
    lookups: &dyn Lookups,
    lat: &[f64],
    lon: &[f64],
    want_city: &[bool],
    order: &[String],
    prefs: &Prefs,
) -> Result<Vec<Whereabouts>, Error> {
    let view: Vec<String> = order.iter().filter(|o| *o != LOCKED).cloned().collect();
    let near = near_border(engine, lat, lon)?;
    let mut out: Vec<Option<Whereabouts>> = vec![None; lat.len()];
    let default_view = view.len() == 1 && view[0] == DE_FACTO;
    let full: Vec<usize> = (0..lat.len())
        .filter(|&i| want_city[i] || !default_view)
        .collect();
    if !full.is_empty() {
        let pick = |v: &[f64]| full.iter().map(|&i| v[i]).collect::<Vec<_>>();
        let seen = lookups.seen(&pick(lat), &pick(lon), &view, false)?;
        if seen.len() != full.len() {
            return Err(Error::Host(format!(
                "{} lookups answered for {} points",
                seen.len(),
                full.len()
            )));
        }
        let world = world_admin1(engine);
        for (&i, s) in full.iter().zip(&seen) {
            out[i] = Some(Whereabouts::of_seen(s, near[i], &world));
        }
    }
    let rest: Vec<usize> = (0..lat.len()).filter(|&i| out[i].is_none()).collect();
    if !rest.is_empty() {
        let pick = |v: &[f64]| rest.iter().map(|&i| v[i]).collect::<Vec<_>>();
        let flags: Vec<(bool, bool)> = rest.iter().map(|&i| near[i]).collect();
        for (&i, w) in rest
            .iter()
            .zip(de_facto(engine, &pick(lat), &pick(lon), &flags, prefs)?)
        {
            out[i] = Some(w);
        }
    }
    let mut out: Vec<Whereabouts> = out.into_iter().map(Option::unwrap_or_default).collect();
    if order.iter().any(|o| o == LOCKED) {
        for d in out.iter_mut().filter_map(|w| w.disputed.as_object_mut()) {
            d.insert("locked".into(), json!(true));
        }
    }
    Ok(out)
}

/// What an override rule renames a place to: its name and aliases (the place's own name and
/// aliases follow them).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Rename {
    pub name: String,
    pub aliases: Vec<String>,
}

/// A ranked candidate as an Entity is built from it.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Pick {
    /// the pack's position among the searched packs (the engine's packs, in the same order)
    pub pack: u32,
    /// index into the pack's [`crate::PackIndex::layers`]: its name index's, then the layers get()
    /// answers without one
    pub layer: u16,
    pub row: usize,
    /// index into [`PLACE_KINDS`]
    pub kind: u8,
    pub lat: f64,
    pub lon: f64,
}

impl From<&crate::Cand> for Pick {
    fn from(c: &crate::Cand) -> Self {
        Self {
            pack: c.pack,
            layer: c.layer,
            row: usize::try_from(c.row).unwrap_or(usize::MAX),
            kind: c.kind,
            lat: c.lat,
            lon: c.lon,
        }
    }
}

/// Python's `round(x, 6)`.
fn round6(x: f64) -> f64 {
    if !x.is_finite() {
        return x;
    }
    format!("{x:.6}").parse().unwrap_or(x)
}

/// Longitude wrapped into [-180, 180).
fn wrap_lon(lon: f64) -> f64 {
    (lon + 180.0).rem_euclid(360.0) - 180.0
}

/// The box around a disc; west > east when it crosses the antimeridian
/// (`placewise.packs._names.index._disc_bbox`).
pub fn disc_bbox(lat: f64, lon: f64, radius_km: f64) -> [f64; 4] {
    let dlat = radius_km / (core::f64::consts::PI * MEAN_RADIUS_KM / 180.0);
    let (south, north) = ((lat - dlat).max(-90.0), (lat + dlat).min(90.0));
    let cos = libm::cos(lat.to_radians());
    if north >= 90.0 || south <= -90.0 || cos * 180.0 <= dlat {
        return [south, -180.0, north, 180.0];
    }
    let dlon = dlat / cos;
    [south, wrap_lon(lon - dlon), north, wrap_lon(lon + dlon)]
}

/// (south, west, north, east) of everything within `km` of a point
/// (`placewise.geo.shapes.bbox_around`).
pub fn bbox_around(lat: f64, lon: f64, km: f64) -> [f64; 4] {
    let r = km / MEAN_RADIUS_KM;
    let (south, north) = (lat - r.to_degrees(), lat + r.to_degrees());
    if north >= 90.0 || south <= -90.0 {
        return [south.max(-90.0), -180.0, north.min(90.0), 180.0];
    }
    let ratio = libm::sin(r) / libm::cos(lat.to_radians());
    if ratio >= 1.0 {
        return [south, -180.0, north, 180.0];
    }
    let dlon = libm::asin(ratio).to_degrees();
    let (mut west, mut east) = (lon - dlon, lon + dlon);
    if west < -180.0 {
        west += 360.0;
    }
    if east > 180.0 {
        east -= 360.0;
    }
    [south, west, north, east]
}

/// An Entity's city, region, country and context matches / certainty for the parts its kind's
/// level shows (a state carries its country, not a region of its own).
fn shown(e: &mut Entity, w: &Whereabouts, level: u8) {
    e.city = w.city.clone().filter(|_| level >= CONTEXT_LEVEL_DEFAULT);
    e.region = w.region.clone().filter(|_| level >= 2);
    e.country = w.country.clone();
    let is_shown = |f: &str| match f {
        "city" => e.city.is_some(),
        "region" => e.region.is_some(),
        "country" => e.country.is_some(),
        _ => false,
    };
    e.context_matches = w.matches.iter().filter(|(f, _)| is_shown(f)).cloned().collect();
    e.disputed.clone_from(&w.disputed);
    e.context_certain = !((w.unsure.0 && is_shown("country")) || (w.unsure.1 && is_shown("region")));
}

fn blank(place: Place, point: (f64, f64), bbox: [f64; 4], radius_km: f64, score: f64) -> Entity {
    Entity {
        place,
        point,
        bbox,
        radius_km,
        outline: None,
        city: None,
        region: None,
        country: None,
        score,
        alternates: Vec::new(),
        context_matches: Vec::new(),
        context_certain: true,
        disputed: Value::Null,
    }
}

/// The Entity for a place an override rule adds (it has no pack row).
pub fn added(id: &str, name: &str, kind: &str, lat: f64, lon: f64, radius_m: f64) -> Entity {
    let mut place = Place::new(id, name, kind);
    place.point = Some((lat, lon));
    let km = radius_m / 1000.0;
    blank(place, (lat, lon), bbox_around(lat, lon, km), km, 1.0)
}

/// A layer field's value as text, as Python's `str()` of `Layer.row`'s value has it; None for
/// null or no such field.
fn text<C: Container>(
    engine: &Engine<C>,
    id: LayerId,
    field: &str,
    row: usize,
) -> Result<Option<String>, Error> {
    let cat = &engine.catalog;
    let layer = cat.layer(id)?;
    let Some(meta) = layer.meta().field(field) else {
        return Ok(None);
    };
    Ok(match &meta.ty {
        FieldType::Str => cat.strs(id, field)?.map(|s| s.get(row).to_string()),
        FieldType::Number(d) => cat.number(id, field, row)?.map(|v| match d {
            Dtype::F4 | Dtype::F8 => format!("{v:?}"),
            Dtype::Bool => (if v != 0.0 { "True" } else { "False" }).to_string(),
            _ => format!("{}", v as i64),
        }),
    })
}

/// How Entities are built for one query.
pub struct Builder<'a, C: Container> {
    pub engine: &'a Engine<C>,
    pub contexts: &'a Contexts,
    pub lookups: &'a dyn Lookups,
    /// the override rules' renames, by place id
    pub renames: &'a BTreeMap<String, Rename>,
    /// the worldview order (with [`LOCKED`] when locked)
    pub order: &'a [String],
    /// the names' languages (the cache key) and how to resolve them
    pub languages: &'a [String],
    pub prefs: &'a Prefs,
    /// the places' outlines too
    pub geometry: bool,
}

impl<C: Container> Builder<'_, C> {
    fn layer_of<'s>(&self, search: &'s Search<'_, C>, p: &Pick) -> Result<(LayerId, &'s str), Error> {
        let index = search
            .index(p.pack)
            .ok_or_else(|| Error::Value(format!("pack {} has no name index", p.pack)))?;
        let name = index
            .layers()
            .get(usize::from(p.layer))
            .ok_or_else(|| Error::Value(format!("no name index layer {}", p.layer)))?;
        let cat = &self.engine.catalog;
        let id = cat
            .in_pack(p.pack as usize, name)
            .filter(|&id| cat.pack_name(cat.pack_of(id)) == index.pack().manifest().name)
            .ok_or_else(|| Error::Value(format!("the engine has no layer {name:?} of pack {}", p.pack)))?;
        Ok((id, name.as_str()))
    }

    fn named(&self, place: &mut Place, id: LayerId, row: usize) -> Result<(), Error> {
        if self.renames.contains_key(&place.id) {
            return Ok(());
        }
        if let Some(found) = self.engine.place_names(id, row, self.prefs)? {
            place.set_names(found);
        }
        Ok(())
    }

    /// The candidate's place, its box and radius (and outline), with `w`'s country and admin1
    /// codes.
    fn place(&self, search: &Search<'_, C>, p: &Pick, w: &Whereabouts) -> Result<Entity, Error> {
        let (id, _) = self.layer_of(search, p)?;
        let index = search.index(p.pack).expect("checked");
        let (lat, lon, radius) = index.locate(p.layer, p.row)?;
        let radius = f64::from(radius);
        let polygon = index.is_polygon(p.layer);
        let cat = &self.engine.catalog;
        let bbox = if polygon {
            cat.bboxes(id)?[p.row]
        } else {
            disc_bbox(lat, lon, radius)
        };
        let row = p.row;
        let own_id = text(self.engine, id, "id", row)?.unwrap_or_default();
        let own_name = text(self.engine, id, "name", row)?.unwrap_or_default();
        let (own_name, office) = self.office_area(id, own_name);
        let mut place = Place::new(own_id, own_name, PLACE_KINDS[usize::from(p.kind)]);
        for c in CODE_COLUMNS {
            if let Some(v) = text(self.engine, id, c, row)?.filter(|v| !v.is_empty()) {
                place.set_code(c, v);
            }
        }
        if let Some(cc) = &w.country {
            place.set_code("iso2", cc.as_str());
        }
        if let Some(a) = &w.admin1 {
            place.set_code("admin1", a.as_str());
        }
        let mut aliases: Vec<String> = text(self.engine, id, "aliases", row)?
            .unwrap_or_default()
            .split('|')
            .filter(|a| !a.is_empty())
            .map(String::from)
            .collect();
        aliases.extend(office);
        if let Some(r) = self.renames.get(&place.id) {
            let own = std::mem::replace(&mut place.name, r.name.clone());
            aliases = r.aliases.iter().cloned().chain([own]).chain(aliases).collect();
        }
        let mut seen = std::collections::BTreeSet::new();
        aliases.retain(|a| seen.insert(a.clone()));
        place.aliases = aliases;
        place.point = Some((lat, lon));
        place.bbox = Some(bbox);
        place.tier = cat.number(id, "tier", row)?.map(|t| t as i64);
        place.source = self.source_of(id, row)?;
        self.named(&mut place, id, row)?;
        let mut e = blank(place, (lat, lon), bbox, radius.max(0.0), 0.0);
        if self.geometry && polygon {
            e.outline = cat.polygons(id)?.rings_of(row).filter(|r| !r.is_empty());
        }
        Ok(e)
    }

    /// What the row is from: its own `source` where the layer mixes several, as lookups give it
    /// (Hyndburn is the ONS's, in a layer whose first source is OCHA), else the layer's first.
    fn source_of(&self, id: LayerId, row: usize) -> Result<Option<String>, Error> {
        let cat = &self.engine.catalog;
        if cat.has_field(id, "source") {
            if let Some(own) = text(self.engine, id, "source", row)? {
                if cat.sources(id).contains(&own) {
                    return Ok(Some(own));
                }
            }
        }
        Ok(cat.source(id).map(String::from))
    }

    /// A post office's place (consts::OFFICE_SOURCES) is named for its area, as lookups name it
    /// ("Koramangala S.O" -> "Koramangala"), with the office's own name returned as an alias;
    /// any other place keeps `name`.
    fn office_area(&self, id: LayerId, name: String) -> (String, Option<String>) {
        let office = self
            .engine
            .catalog
            .source(id)
            .is_some_and(|s| OFFICE_SOURCES.contains(&s));
        if !office {
            return (name, None);
        }
        let area = office_area_name(&self.engine.tables, &name);
        if area == name {
            (name, None)
        } else {
            (area, Some(name))
        }
    }

    /// A candidate's place without its context, for alternates.
    fn light(&self, search: &Search<'_, C>, p: &Pick) -> Result<Place, Error> {
        let (id, layer) = self.layer_of(search, p)?;
        let cat = &self.engine.catalog;
        let own_id = text(self.engine, id, "id", p.row)?
            .filter(|v| !v.is_empty())
            .unwrap_or_else(|| format!("{}/{layer}:{}", cat.pack_name(p.pack as usize), p.row));
        let name = text(self.engine, id, "name", p.row)?
            .filter(|v| !v.is_empty())
            .unwrap_or_else(|| "?".to_string());
        let (name, office) = self.office_area(id, name);
        let mut place = Place::new(own_id, name, PLACE_KINDS[usize::from(p.kind)]);
        place.aliases.extend(office);
        place.point = Some((p.lat, p.lon));
        place.source = self.source_of(id, p.row)?;
        self.named(&mut place, id, p.row)?;
        Ok(place)
    }

    /// The Entities of ranked groups (each indexes `pool`, its best candidate first; `scores`
    /// per candidate), best score first: each group's first candidate as the place, the
    /// others as its alternates, with where they are looked up for all at once.
    pub fn entities(
        &self,
        search: &Search<'_, C>,
        pool: &[Pick],
        scores: &[f64],
        groups: &[Vec<usize>],
    ) -> Result<Vec<Entity>, Error> {
        let groups: Vec<&Vec<usize>> = groups.iter().filter(|g| !g.is_empty()).collect();
        if groups.is_empty() {
            return Ok(Vec::new());
        }
        let get = |i: usize| {
            pool.get(i)
                .ok_or_else(|| Error::Value(format!("candidate {i} is not in the pool")))
        };
        let mut reps = Vec::with_capacity(groups.len());
        for g in &groups {
            reps.push(*get(g[0])?);
        }
        let levels: Vec<u8> = reps
            .iter()
            .map(|p| context_level(PLACE_KINDS[usize::from(p.kind)]))
            .collect();
        let want_city: Vec<bool> = levels.iter().map(|&l| l >= CONTEXT_LEVEL_DEFAULT).collect();
        let lats: Vec<f64> = reps.iter().map(|p| p.lat).collect();
        let lons: Vec<f64> = reps.iter().map(|p| p.lon).collect();
        let found = self.contexts.get(
            self.engine,
            self.lookups,
            &lats,
            &lons,
            &want_city,
            self.order,
            self.languages,
            self.prefs,
        )?;
        let mut out = Vec::with_capacity(groups.len());
        for (k, group) in groups.iter().enumerate() {
            let w = &found[k];
            let mut e = self.place(search, &reps[k], w)?;
            for &j in &group[1..] {
                e.alternates.push(self.light(search, get(j)?)?);
            }
            let mut score = f64::NEG_INFINITY;
            for &j in group.iter() {
                let s = *scores
                    .get(j)
                    .ok_or_else(|| Error::Value(format!("no score for candidate {j}")))?;
                if s > score {
                    score = s;
                }
            }
            e.score = round6(score);
            shown(&mut e, w, levels[k]);
            out.push(e);
        }
        out.sort_by(|a, b| b.score.total_cmp(&a.score));
        Ok(out)
    }

    /// The Entity for coordinates typed as text: the point, named by its reverse lookup
    /// (`seen`, the whole Result's).
    pub fn point(&self, lat: f64, lon: f64, seen: &Seen) -> Result<Entity, Error> {
        let near = near_border(self.engine, &[lat], &[lon])?[0];
        let w = Whereabouts::of_seen(seen, near, &world_admin1(self.engine));
        Ok(point_entity(lat, lon, seen, &w))
    }
}

/// The Entity for coordinates typed as text, named by the point's reverse lookup; `w` its
/// context ([`Whereabouts::of_seen`]).
pub fn point_entity(lat: f64, lon: f64, seen: &Seen, w: &Whereabouts) -> Entity {
    let label = if seen.label.is_empty() {
        format!("{lat:.6}, {lon:.6}")
    } else {
        seen.label.clone()
    };
    let mut place = Place::new(
        format!("{GEO_SCHEME}:{lat:.6},{lon:.6}"),
        label,
        placewise_engine::results::place::kind::CUSTOM,
    );
    place.point = Some((lat, lon));
    if let Some((cc, _)) = &seen.country {
        place.set_code("iso2", cc.as_str());
    }
    let mut e = blank(place, (lat, lon), [lat, lon, lat, lon], 0.0, 1.0);
    shown(&mut e, w, CONTEXT_LEVEL_DEFAULT);
    e
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rounding_follows_python() {
        assert_eq!(round6(0.123_456_7), 0.123_457);
        assert_eq!(round6(0.902_367_4), 0.902_367);
    }

    #[test]
    fn boxes() {
        let b = disc_bbox(0.0, 179.99, 10.0);
        assert!(b[1] > b[3], "crosses the antimeridian: {b:?}");
        assert_eq!(disc_bbox(89.99, 0.0, 10.0)[1], -180.0);
        let a = bbox_around(48.85, 2.35, 1.0);
        assert!(a[0] < 48.85 && a[2] > 48.85 && a[1] < 2.35 && a[3] > 2.35);
    }

    #[test]
    fn levels_choose_the_context() {
        let w = Whereabouts {
            city: Some("Toronto".into()),
            region: Some("Ontario".into()),
            country: Some("CA".into()),
            admin1: Some("ON".into()),
            matches: vec![(
                "region",
                Match {
                    relation: "offshore".into(),
                    distance_km: Some(1.0),
                    derived: false,
                    accuracy: None,
                },
            )],
            unsure: (false, true),
            disputed: Value::Null,
        };
        let mut e = blank(Place::new("x", "x", "admin1"), (0.0, 0.0), [0.0; 4], 0.0, 1.0);
        shown(&mut e, &w, 1);
        assert_eq!((e.city.as_deref(), e.region.as_deref()), (None, None));
        assert!(e.context_certain && e.context_matches.is_empty());
        shown(&mut e, &w, CONTEXT_LEVEL_DEFAULT);
        assert_eq!(e.city.as_deref(), Some("Toronto"));
        assert!(!e.context_certain);
    }
}
