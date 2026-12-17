//! A [`Session`]: the engine and search over a set of packs, answering as JSON.
//!
//! It is what the browser build exposes (`js`), and what the canonical corpus (`canon`) runs on
//! every platform, so the two can't drift. It needs no filesystem, threads or network: packs come
//! as any [`Container`]: a schema-2 directory's files ([`PackFiles`]: bytes in memory, ranged
//! reads through a callback, files a native caller opens) or a schema-3 `.pw` file over a
//! [`placewise_pack::ByteSource`] (a buffer, or range reads), as [`AnyPack`].
//!
//! The JSON follows `placewise.model.Result.to_dict()` where the core knows the answer (label,
//! time zone, every field's place id and name, sources, matches, nearby entries, disputed); what
//! the Python package adds on top (override rules) is not here. Places are the engine's makers'
//! (`Place.to_dict()`), with the layer row each is made from.

#![forbid(unsafe_code)]

use std::collections::BTreeSet;
use std::sync::{Arc, OnceLock};

use placewise_engine::Engine;
use placewise_engine::area::Area;
use placewise_engine::consts::{ADMIN1, CITIES, DE_FACTO, DISPUTED};
use placewise_engine::naming::Tables;
use placewise_engine::results::label::Label;
use placewise_engine::results::places::Facts;
use placewise_engine::results::{AirportReach, Point, Settings};
use placewise_engine::worldview::Order;
use placewise_pack::pw::Pw;
use placewise_pack::{ByteSource, Container, DirContainer, Error, Pack, PackFiles};
use placewise_search::args::{self, Arg};
use placewise_search::entities::{self, Builder, Contexts, EngineLookups, Lookups, Pick};
use placewise_search::{Answer, CitiesLayer, Context, Host, Search, SearchData, Where};
use serde_json::{Value, json};

use crate::parks::ParkNames;

mod overrides;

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

/// Distinct points one pass of the engine takes (placewise.constants.lookup.CHUNK_POINTS_NEAR):
/// a batch of any size stays within bounded memory.
pub const CHUNK_POINTS: usize = 10_000;

/// What a lookup asks.
#[derive(Clone, Debug)]
pub struct LookupOptions {
    /// Worldview order, e.g. `["IN", "de_facto"]` (as the Python package normalises it).
    pub worldview: Vec<String>,
    /// Notable cities, parks and places near the point.
    pub near: bool,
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

type Packs<C> = Vec<Arc<Pack<C>>>;

/// A pack as a session reads it: a schema-1/2 directory's files, or a schema-3 file.
// one per pack, held for the session: the size difference costs nothing
#[allow(clippy::large_enum_variant)]
pub enum AnyPack<F: PackFiles, S: ByteSource> {
    Dir(DirContainer<F>),
    Pw(Pw<S>),
}

macro_rules! each {
    ($self:ident, $c:ident => $e:expr) => {
        match $self {
            AnyPack::Dir($c) => $e,
            AnyPack::Pw($c) => $e,
        }
    };
}

impl<F: PackFiles, S: ByteSource> Container for AnyPack<F, S> {
    fn schema(&self) -> u32 {
        each!(self, c => c.schema())
    }

    fn json(&self, name: &str) -> Result<Option<Value>, Error> {
        each!(self, c => c.json(name))
    }

    fn array(&self, name: &str) -> Result<Option<placewise_pack::RawArray<'_>>, Error> {
        each!(self, c => c.array(name))
    }

    fn blob(&self, name: &str) -> Result<Option<std::borrow::Cow<'_, [u8]>>, Error> {
        each!(self, c => c.blob(name))
    }

    fn verify(&self) -> Result<(), Error> {
        each!(self, c => c.verify())
    }

    fn strings(&self, layer: &str) -> Result<Option<placewise_pack::StringTable<'_>>, Error> {
        each!(self, c => c.strings(layer))
    }

    fn framed(&self, name: &str) -> Result<bool, Error> {
        each!(self, c => c.framed(name))
    }

    fn in_place(&self, name: &str) -> Result<bool, Error> {
        each!(self, c => c.in_place(name))
    }

    fn array_frames(
        &self,
        name: &str,
        start: u64,
        end: u64,
    ) -> Result<Option<placewise_pack::Frames>, Error> {
        each!(self, c => c.array_frames(name, start, end))
    }

    fn array_info(&self, name: &str) -> Result<Option<placewise_pack::ArrayInfo>, Error> {
        each!(self, c => c.array_info(name))
    }
}

/// The engine and search over a set of packs, in the order given (the world pack first, as the
/// Geocoder reads them).
pub struct Session<C: Container> {
    pub(crate) packs: Packs<C>,
    pub(crate) engine: Engine<C>,
    settings: Settings,
    park_names: OnceLock<Option<ParkNames>>,
    search: SearchData,
    /// Override rules (docs/overrides.md), applied to every answer and read by search.
    overrides: Option<placewise_engine::overrides::Overrides>,
    /// points' contexts for Entities, cached
    contexts: Contexts,
    /// Whether the rules start with the repo layer the core embeds (as the Python package's
    /// `repo_dir`); on unless [`Session::set_repo_layer`] turns it off.
    repo_layer: bool,
    /// The documents and GeoJSON areas last given to [`Session::set_overrides`].
    given: (Value, Value),
}

/// A failure, as text (the bindings hand it to JavaScript as an Error).
pub type Failure = String;

fn fail(e: impl core::fmt::Display) -> Failure {
    e.to_string()
}

impl<F: PackFiles> Session<DirContainer<F>> {
    /// Open schema-1/2 pack directories (each one pack's files), as [`Session::open`].
    pub fn open_dirs(packs: Vec<F>, country_names: Vec<String>) -> Result<Self, Failure> {
        let dirs = packs
            .into_iter()
            .map(DirContainer::open)
            .collect::<Result<_, Error>>()
            .map_err(fail)?;
        Self::open(dirs, country_names)
    }
}

impl<C: Container> Session<C> {
    /// Open `packs`. `country_names`: the countries layer's Place names per row; empty: the
    /// engine's own (the ISO short names, as the Python package has them). The repo layer's
    /// override rules apply from the start ([`Session::set_repo_layer`]).
    pub fn open(packs: Vec<C>, country_names: Vec<String>) -> Result<Self, Failure> {
        if packs.is_empty() {
            return Err("a session needs at least one pack".into());
        }
        let packs: Packs<C> = packs
            .into_iter()
            .map(|c| Ok(Arc::new(Pack::open(c)?)))
            .collect::<Result<_, Error>>()
            .map_err(fail)?;
        let mut engine = Engine::new(packs.clone(), Tables::default()).map_err(fail)?;
        engine.country_names = country_names;
        let cities = packs
            .iter()
            .position(|p| p.manifest().layers.iter().any(|l| l == CITIES))
            .map(|pos| CitiesLayer {
                pack: pos as u32,
                layer: CITIES.to_string(),
            });
        let search = SearchData::new(packs.len(), BTreeSet::new(), cities);
        let mut session = Self {
            packs,
            engine,
            settings: default_settings(),
            park_names: OnceLock::new(),
            search,
            overrides: None,
            contexts: Contexts::default(),
            repo_layer: true,
            given: (Value::Null, Value::Null),
        };
        session.apply_overrides()?;
        Ok(session)
    }

    /// The packs: `[{"name", "version", "layers"}]`.
    pub fn packs(&self) -> Value {
        Value::Array(
            self.packs
                .iter()
                .map(|p| {
                    let m = p.manifest();
                    json!({
                        "name": m.name,
                        "version": m.version,
                        "layers": m.layers.iter().map(String::as_str).collect::<Vec<_>>(),
                    })
                })
                .collect(),
        )
    }

    /// The data version, as Result.data_version has it ("world-2026.11.1+usa-2026.11.1").
    pub fn data_version(&self) -> String {
        let parts: Vec<String> = self
            .packs
            .iter()
            .map(|p| format!("{}-{}", p.manifest().name, p.manifest().version))
            .collect();
        parts.join("+")
    }

    /// A worldview order as the Python package normalises it: "de_facto" and "disputed" as they
    /// are, ISO alpha-3 view codes as their alpha-2, others upper case.
    pub fn order(&self, worldview: &[String]) -> Result<Order, Failure> {
        Ok(Order::new(&self.order_entries(worldview)?))
    }

    /// A worldview order's entries as [`Session::order`] normalises them.
    pub fn order_entries(&self, worldview: &[String]) -> Result<Vec<String>, Failure> {
        let wv = self.engine.admin.worldviews.as_ref();
        let mut out = Vec::new();
        for entry in worldview {
            let text = entry.trim();
            let low = text.to_lowercase();
            if low == DE_FACTO || low == DISPUTED {
                out.push(low);
                continue;
            }
            let upper = text.to_uppercase();
            match wv {
                Some(w)
                    if low.len() == 3
                        && !w.available.contains(&low)
                        && w.iso3_to_iso2.contains_key(&upper) =>
                {
                    out.push(w.iso3_to_iso2[&upper].clone())
                }
                _ => out.push(upper),
            }
        }
        if out.is_empty() {
            return Err("a worldview order needs at least one entry".into());
        }
        Ok(out)
    }

    /// The first read that failed inside a query (a range read whose fetch failed), as a failure:
    /// the answers of that query can't be trusted.
    fn read_error(&self) -> Result<(), Failure> {
        match self.packs.iter().find_map(|p| p.take_read_error()) {
            Some(e) => Err(fail(e)),
            None => Ok(()),
        }
    }

    fn park_names(&self) -> Result<Option<&ParkNames>, Failure> {
        if let Some(n) = self.park_names.get() {
            return Ok(n.as_ref());
        }
        let made = match self.engine.parks().map_err(fail)? {
            Some(p) => Some(ParkNames::new(&self.engine.catalog, p).map_err(fail)?),
            None => None,
        };
        Ok(self.park_names.get_or_init(|| made).as_ref())
    }

    /// The Result of each point, as JSON objects in order.
    pub fn lookup(&self, lat: &[f64], lon: &[f64], opt: &LookupOptions) -> Result<Vec<Value>, Failure> {
        if lat.len() != lon.len() {
            return Err(format!("{} latitudes but {} longitudes", lat.len(), lon.len()));
        }
        for (i, (&la, &lo)) in lat.iter().zip(lon).enumerate() {
            if !(la.is_finite() && lo.is_finite() && la.abs() <= 90.0 && lo.abs() <= 180.0) {
                return Err(format!(
                    "point {i} ({la}, {lo}) is not a valid WGS84 latitude/longitude"
                ));
            }
        }
        let order = self.order(&opt.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&opt.languages, &opt.regions)?;
        let mut s = self.settings.clone();
        s.near = opt.near;
        let names = self.park_names()?;
        let names = names.map(ParkNames::names);
        let mut out = Vec::with_capacity(lat.len());
        for start in (0..lat.len()).step_by(CHUNK_POINTS) {
            let end = (start + CHUNK_POINTS).min(lat.len());
            let (la, lo) = (&lat[start..end], &lon[start..end]);
            let points = self
                .engine
                .results(&order, la, lo, None, &s, names.as_ref(), &prefs)
                .map_err(fail)?;
            self.read_error()?;
            let mut facts = self.engine.facts(Some(&prefs)).map_err(fail)?;
            for (i, p) in points.into_iter().enumerate() {
                let answer = self.result(&mut facts, la[i], lo[i], p).map_err(fail)?;
                out.push(self.overridden(answer, la[i], lo[i])?);
            }
        }
        Ok(out)
    }

    /// The answer of each area (docs/area-lookup.md) as `AreaResult.to_dict()`: `{"result",
    /// "straddles", "distances"}` (`straddles` always, `distances` when there are any), and `at`,
    /// the points looked up.
    pub fn lookup_area(&self, areas: &[Area], opt: &LookupOptions) -> Result<Vec<Value>, Failure> {
        let order = self.order(&opt.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&opt.languages, &opt.regions)?;
        let mut s = self.settings.clone();
        s.near = opt.near;
        let names = self.park_names()?;
        let names = names.map(ParkNames::names);
        // the override rules apply over each area afterwards (overridden_area)
        let found = self
            .engine
            .results_area(
                &order,
                areas,
                &s,
                names.as_ref(),
                &prefs,
                placewise_pack::probe::Limits::default(),
                false,
            )
            .map_err(fail)?;
        self.read_error()?;
        let mut facts = self.engine.facts(Some(&prefs)).map_err(fail)?;
        let mut out = Vec::with_capacity(found.len());
        for (a, area) in found.into_iter().zip(areas) {
            let (lat, lon) = a.at[0];
            let result = self.result(&mut facts, lat, lon, a.point).map_err(fail)?;
            let mut ranges = std::collections::BTreeMap::new();
            if let Some(r) = a.airport_km {
                ranges.insert("airport".to_string(), r);
            }
            if let Some(r) = a.water_km {
                ranges.insert("water".to_string(), r);
            }
            for (k, &r) in a.near_km.iter().enumerate() {
                ranges.insert(format!("near.{k}"), r);
            }
            let straddles: Vec<String> = a.straddles.iter().map(|s| s.to_string()).collect();
            let (result, straddles, ranges) = self.overridden_area(result, area, straddles, ranges)?;
            let mut distances = serde_json::Map::new();
            // in the engine's order: airport, water, near.<k>
            for k in ["airport", "water"] {
                if let Some(r) = ranges.get(k) {
                    distances.insert(k.into(), json!(r));
                }
            }
            for k in 0.. {
                let Some(r) = ranges.get(&format!("near.{k}")) else {
                    break;
                };
                distances.insert(format!("near.{k}"), json!(r));
            }
            let at: Vec<[f64; 2]> = a.at.iter().map(|&(y, x)| [y, x]).collect();
            let mut v = json!({ "result": result, "straddles": straddles, "at": at });
            if !distances.is_empty() {
                v["distances"] = Value::Object(distances);
            }
            out.push(v);
        }
        Ok(out)
    }

    fn result(&self, facts: &mut Facts<'_, C>, lat: f64, lon: f64, p: Point) -> Result<Value, Error> {
        let mut v = self.engine.result_json(facts, lat, lon, p)?;
        // admin3 (the share-alike packs' only) is left out when empty, so answers without those
        // packs read as before
        if let Value::Object(m) = &mut v {
            if m.get("admin3").is_some_and(Value::is_null) {
                m.remove("admin3");
            }
        }
        Ok(v)
    }

    /// Places `text` names, best first, as `Entity.to_dict()` each (the Python package's
    /// `find`); text written as coordinates answers that point.
    pub fn find(&self, text: &str, opt: &FindOptions) -> Result<Value, Failure> {
        self.find_entities(text, opt, &EntityOptions::default())
    }

    /// [`Session::find`], its Entities made as `how` says.
    pub fn find_entities(
        &self,
        text: &str,
        opt: &FindOptions,
        how: &EntityOptions,
    ) -> Result<Value, Failure> {
        let host = EngineHost { s: self };
        let packs: Vec<&Pack<C>> = self.packs.iter().map(|p| &**p).collect();
        let search = Search::new(&packs, &self.search, &host).map_err(fail)?;
        let ctx = find_context(&search, opt)?;
        let answer = search.find(text, &ctx, opt.limit, opt.prefix).map_err(fail)?;
        let found = self.entities(&search, answer, how)?;
        let found = self.with_override_entities(found, text, &ctx, opt.limit);
        self.read_error()?;
        Ok(found)
    }

    /// The place with placewise id `ident` (`[]` when no pack has it), as `[Entity.to_dict()]`.
    pub fn get(&self, ident: &str) -> Result<Value, Failure> {
        self.get_entity(ident, &EntityOptions::default())
    }

    /// [`Session::get`], its Entity made as `how` says.
    pub fn get_entity(&self, ident: &str, how: &EntityOptions) -> Result<Value, Failure> {
        let host = EngineHost { s: self };
        let packs: Vec<&Pack<C>> = self.packs.iter().map(|p| &**p).collect();
        let search = Search::new(&packs, &self.search, &host).map_err(fail)?;
        let (ident, answer) = search.get(ident).map_err(fail)?;
        let mut found = self.entities(&search, answer, how)?;
        if let Value::Array(a) = &mut found {
            a.truncate(1);
            // a place an add rule gives, unless a rule hides it
            if a.is_empty()
                && !self.search.hidden.contains(&ident)
                && let Some((kind, name, (lat, lon), radius_m)) =
                    self.overrides.as_ref().and_then(|o| o.added(&ident))
            {
                a.push(entities::added(&ident, name, kind, lat, lon, radius_m).to_json());
            }
        }
        self.read_error()?;
        Ok(found)
    }

    /// The Entities of a search's answer, built by the core (`placewise_search::entities`) as the
    /// Python package builds them, with the session's override rules.
    fn entities(
        &self,
        search: &Search<'_, C>,
        answer: Answer,
        how: &EntityOptions,
    ) -> Result<Value, Failure> {
        let order = self.order_entries(&how.worldview)?;
        let prefs = placewise_engine::names::Prefs::parse(&how.languages, &how.regions)?;
        let parks = self.park_names()?.map(ParkNames::names);
        let rules = self.overrides.as_ref();
        let lookups = EngineLookups {
            engine: &self.engine,
            settings: &self.settings,
            park_names: parks.as_ref(),
            prefs: &prefs,
            overrides: rules,
            rules_read_parks: entities::rules_read_parks(rules),
        };
        let renames = entities::renames(rules);
        let languages = vec![format!("{prefs:?}")];
        let b = Builder {
            engine: &self.engine,
            contexts: &self.contexts,
            lookups: &lookups,
            renames: &renames,
            order: &order,
            languages: &languages,
            prefs: &prefs,
            geometry: how.geometry,
        };
        let found = match answer {
            Answer::Point(lat, lon) => {
                let view: Vec<String> = order.clone();
                let seen = lookups.seen(&[lat], &[lon], &view, true).map_err(fail)?;
                let seen = seen.into_iter().next().unwrap_or_default();
                vec![b.point(lat, lon, &seen).map_err(fail)?]
            }
            Answer::Found(f) => {
                let picks: Vec<Pick> = f.pool.iter().map(Pick::from).collect();
                b.entities(search, &picks, &f.scores, &f.groups).map_err(fail)?
            }
        };
        Ok(Value::Array(found.iter().map(|e| e.to_json()).collect()))
    }
}

/// The caller's context of a find, checked and normalised as the Python package's
/// `Search.context` does it (`placewise_search::args`), with its messages.
fn find_context<C: Container>(search: &Search<'_, C>, opt: &FindOptions) -> Result<Context, Failure> {
    let texts = |items: &[String]| items.iter().map(|t| Arg::text(t)).collect::<Vec<_>>();
    let countries = args::countries_of(&texts(&opt.countries))?;
    let admin1 = args::admin1_of(&texts(&opt.admin1), &countries)?;
    let kinds = if opt.kinds.is_empty() {
        None
    } else {
        Some(args::kinds_of(&texts(&opt.kinds))?)
    };
    if opt.radius_km.is_some_and(|r| opt.near.is_none() || r < 0.0) {
        return Err("radius_km needs near=(lat, lon) and can't be negative".into());
    }
    if let Some((lat, lon)) = opt.near {
        placewise_search::coords::validate(lat, lon)?;
    }
    if let Some([s, w, n, e]) = opt.bbox {
        placewise_search::coords::validate(s, w)?;
        placewise_search::coords::validate(n, e)?;
        if s > n {
            return Err(format!("bbox south ({s}) is north of its north ({n})"));
        }
    }
    let within = match &opt.within {
        Some(w) => Some(search.within(w).map_err(fail)?),
        None => None,
    };
    Ok(Context {
        countries,
        admin1,
        near: opt.near,
        radius_km: opt.radius_km,
        bbox: opt.bbox,
        within,
        kinds,
        strict: opt.strict,
        languages: opt.languages.clone(),
    })
}

/// What search asks of the application, answered by the session's own engine: where points are
/// (de facto country and admin1). What a text names comes from the core's reference tables (the
/// trait's defaults); override rules are not in the core yet, so they answer nothing.
struct EngineHost<'s, C: Container> {
    s: &'s Session<C>,
}

impl<C: Container> Host for EngineHost<'_, C> {
    fn locate(&self, lat: &[f64], lon: &[f64]) -> Result<Vec<Where>, placewise_search::Error> {
        let e = &self.s.engine;
        if e.admin.worldviews.is_none() || lat.is_empty() {
            return Ok(vec![(None, None); lat.len()]);
        }
        let order = Order::new(&[DE_FACTO]);
        let a = e.admin_answer(&order, lat, lon)?;
        let codes = match e.catalog.first(ADMIN1) {
            Some(id) => Some(e.catalog.strs_or_empty(id, "code")?),
            None => None,
        };
        let text = |s: &str| (!s.is_empty()).then(|| s.to_string());
        Ok((0..lat.len())
            .map(|i| {
                let country = text(e.admin.iso2_of_view(&a, i));
                let admin1 = match (&codes, usize::try_from(a.aidx[i])) {
                    (Some(c), Ok(row)) => text(c.get(row)),
                    _ => None,
                };
                (country, admin1)
            })
            .collect())
    }

    fn override_ids(
        &self,
        raw: &str,
        country: Option<&str>,
        near: Option<(f64, f64)>,
    ) -> Result<Vec<String>, placewise_search::Error> {
        Ok(self
            .s
            .overrides
            .as_ref()
            .map_or_else(Vec::new, |o| o.resolve_name(raw, country, near)))
    }
}

/// An area as JSON gives it: `[south, west, north, east]`, or a GeoJSON Polygon or MultiPolygon
/// (a geometry, or a Feature holding one).
pub fn area_of_json(v: &Value) -> Result<Area, Failure> {
    if let Some(b) = v
        .as_array()
        .filter(|a| a.len() == 4 && a.iter().all(Value::is_number))
    {
        let f = |k: usize| b[k].as_f64().unwrap_or(f64::NAN);
        return Area::rect(f(0), f(1), f(2), f(3));
    }
    let geometry = if v["type"] == "Feature" { &v["geometry"] } else { v };
    let ring = |r: &Value| -> Result<Vec<(f64, f64)>, Failure> {
        r.as_array()
            .ok_or("a ring is an array of [lon, lat]")?
            .iter()
            .map(|p| match p.as_array().map(Vec::as_slice) {
                Some([x, y, ..]) => Ok((x.as_f64().unwrap_or(f64::NAN), y.as_f64().unwrap_or(f64::NAN))),
                _ => Err("a vertex is [lon, lat]".to_string()),
            })
            .collect()
    };
    let polygon = |p: &Value| -> Result<Vec<Vec<(f64, f64)>>, Failure> {
        p.as_array()
            .ok_or("a polygon is an array of rings")?
            .iter()
            .map(ring)
            .collect()
    };
    let coords = &geometry["coordinates"];
    let polygons = match geometry["type"].as_str() {
        Some("Polygon") => vec![polygon(coords)?],
        Some("MultiPolygon") => coords
            .as_array()
            .ok_or("a MultiPolygon's coordinates are an array of polygons")?
            .iter()
            .map(polygon)
            .collect::<Result<_, _>>()?,
        _ => return Err("an area is [south, west, north, east] or a GeoJSON Polygon or MultiPolygon".into()),
    };
    Area::polygons(&polygons)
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
