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
//! the Python package adds on top (Place kinds and codes, override rules) is not here.

#![forbid(unsafe_code)]

use std::collections::BTreeSet;
use std::sync::{Arc, OnceLock};

use placewise_engine::Engine;
use placewise_engine::consts::{ADMIN1, CITIES, COUNTRIES, DE_FACTO, DISPUTED};
use placewise_engine::naming::{Make, Tables};
use placewise_engine::results::label::{Label, PLACE_FIELDS};
use placewise_engine::results::places::{Areas, Facts, PlaceRef};
use placewise_engine::results::{AirportReach, Nearby, Point, Settings};
use placewise_engine::worldview::Order;
use placewise_pack::pw::Pw;
use placewise_pack::{ByteSource, Container, DirContainer, Error, Pack, PackFiles};
use placewise_search::{Answer, CitiesLayer, Context, Found, Host, Search, SearchData, Where};
use serde_json::{Map, Value, json};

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
}

impl Default for FindOptions {
    fn default() -> Self {
        Self {
            limit: 10,
            prefix: false,
            countries: Vec::new(),
            near: None,
            strict: true,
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
    packs: Packs<C>,
    engine: Engine<C>,
    settings: Settings,
    park_names: OnceLock<Option<ParkNames>>,
    search: SearchData,
    areas: Areas,
    /// Override rules (docs/overrides.md), applied to every answer and read by search.
    overrides: Option<placewise_engine::overrides::Overrides>,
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
    /// Open `packs`. `country_names`: the countries layer's Place names per row (the Python
    /// package passes ISO short names); empty: the layer's own names.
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
        Ok(Self {
            packs,
            engine,
            settings: default_settings(),
            park_names: OnceLock::new(),
            search,
            areas: Areas::default(),
            overrides: None,
        })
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
        Ok(Order::new(&out))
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
            let mut facts = self.facts().with_names(&self.engine.names, &prefs);
            for (i, p) in points.into_iter().enumerate() {
                let answer = self.result(&mut facts, la[i], lo[i], p).map_err(fail)?;
                out.push(self.overridden(answer, la[i], lo[i])?);
            }
        }
        Ok(out)
    }

    fn facts(&self) -> Facts<'_, C> {
        let cat = &self.engine.catalog;
        Facts::new(
            cat,
            &self.engine.tables,
            cat.first(COUNTRIES),
            &self.engine.country_names,
            &self.areas,
        )
        .with_views(self.engine.admin.worldviews.as_ref().map(|w| &w.tables))
    }

    fn result(&self, facts: &mut Facts<'_, C>, lat: f64, lon: f64, p: Point) -> Result<Value, Error> {
        let mut r = Map::new();
        r.insert("lat".into(), json!(lat));
        r.insert("lon".into(), json!(lon));
        r.insert("label".into(), json!(p.label));
        for (k, field) in PLACE_FIELDS.iter().enumerate() {
            let v = match p.fields[k] {
                Some(pr) => self.place(facts, pr)?,
                None => Value::Null,
            };
            r.insert((*field).into(), v);
        }
        r.insert("tz".into(), json!(p.tz.as_deref()));
        let places = |facts: &mut Facts<'_, _>, list: &[PlaceRef]| -> Result<Value, Error> {
            list.iter()
                .map(|&pr| self.place(facts, pr))
                .collect::<Result<Vec<_>, _>>()
                .map(Value::Array)
        };
        r.insert("regions".into(), places(facts, &p.regions)?);
        r.insert("within".into(), places(facts, &p.within)?);
        let near = p
            .near
            .iter()
            .map(|n| self.nearby(facts, n))
            .collect::<Result<Vec<_>, _>>()?;
        r.insert("near".into(), Value::Array(near));
        for (key, n) in [("airport", &p.airport), ("water", &p.water)] {
            let v = match n {
                Some(n) => self.nearby(facts, n)?,
                None => Value::Null,
            };
            r.insert(key.into(), v);
        }
        r.insert("disputed".into(), self.disputed(facts, &p)?);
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

    /// A Place: its id and name as the Python package's makers give them, the layer row it is
    /// made from, its point and box.
    fn place(&self, facts: &mut Facts<'_, C>, pr: PlaceRef) -> Result<Value, Error> {
        let cat = &self.engine.catalog;
        let views = self.engine.admin.worldviews.as_ref().map(|w| &w.tables);
        let unit = match pr.make {
            Make::Unit(k) => views.and_then(|v| v.units.get(k as usize)),
            _ => None,
        };
        let id = if let Some(u) = unit {
            u.id.clone()
        } else if pr.make == Make::OfficeArea {
            // naming.ind: "indiapost:<PIN>:<post office>"
            let pin = facts.name(PlaceRef::own(pr.layer, pr.row))?;
            let office = cat.strs_or_empty(pr.layer, "name")?;
            format!("indiapost:{pin}:{}", office.get(pr.row))
        } else {
            let park = if cat.has_field(pr.layer, "park") {
                cat.strs_or_empty(pr.layer, "park")?.get(pr.row).to_string()
            } else {
                String::new()
            };
            if park.is_empty() {
                cat.strs_or_empty(pr.layer, "id")?.get(pr.row).to_string()
            } else {
                park
            }
        };
        let mut m = Map::new();
        m.insert("id".into(), json!(id));
        m.insert("name".into(), json!(&*facts.name(pr)?));
        m.insert("layer".into(), json!(cat.key(pr.layer)));
        m.insert("row".into(), json!(pr.row));
        if !pr.make.code().is_empty() {
            m.insert("make".into(), json!(pr.make.code()));
        }
        if let Some((la, lo)) = facts.point(pr)? {
            m.insert("point".into(), json!({"lat": la, "lon": lo}));
        }
        if let Some([s, w, n, e]) = facts.bbox(pr)? {
            m.insert(
                "bbox".into(),
                json!({"south": s, "west": w, "north": n, "east": e}),
            );
        }
        Ok(Value::Object(m))
    }

    fn nearby(&self, facts: &mut Facts<'_, C>, n: &Nearby) -> Result<Value, Error> {
        let mut m = Map::new();
        if let Some(b) = n.bearing {
            m.insert("bearing_deg".into(), json!(b));
        }
        if let Some(c) = n.compass {
            m.insert("compass".into(), json!(c));
        }
        m.insert("distance_km".into(), json!(n.km));
        m.insert("place".into(), self.place(facts, n.place)?);
        m.insert("relation".into(), json!(n.relation.as_str()));
        Ok(Value::Object(m))
    }

    fn disputed(&self, facts: &mut Facts<'_, C>, p: &Point) -> Result<Value, Error> {
        let Some(d) = &p.disputed else {
            return Ok(Value::Null);
        };
        let admin1 = self.engine.admin.admin1;
        let mut admin1_name = String::new();
        if d.sub >= 0 || d.foreign >= 0 {
            let row = if d.sub >= 0 { d.sub } else { d.aidx };
            if let Some(pr) = PlaceRef::of(admin1, row) {
                admin1_name = facts.name(pr)?.to_string();
            }
        }
        let found = self
            .engine
            .admin
            .disputed(d.cidx, d.area, d.sub, d.foreign, &d.applied, || admin1_name);
        Ok(match found {
            Some(x) => {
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

    /// Places `text` names, best first: `[{"id", "name", "kind", "layer", "row", "point",
    /// "radius_km", "score"}]`; text written as coordinates answers that point.
    pub fn find(&self, text: &str, opt: &FindOptions) -> Result<Value, Failure> {
        let ctx = Context {
            countries: opt.countries.iter().map(|c| c.to_uppercase()).collect(),
            near: opt.near,
            strict: opt.strict,
            ..Context::default()
        };
        let host = EngineHost { s: self };
        let packs: Vec<&Pack<C>> = self.packs.iter().map(|p| &**p).collect();
        let search = Search::new(&packs, &self.search, &host).map_err(fail)?;
        let answer = search.find(text, &ctx, opt.limit, opt.prefix).map_err(fail)?;
        let found = self.entities(&search, answer, opt.limit)?;
        let found = self.with_override_entities(found, text, &ctx, opt.limit);
        self.read_error()?;
        Ok(found)
    }

    /// The place with placewise id `ident` (`[]` when no pack has it).
    pub fn get(&self, ident: &str) -> Result<Value, Failure> {
        let host = EngineHost { s: self };
        let packs: Vec<&Pack<C>> = self.packs.iter().map(|p| &**p).collect();
        let search = Search::new(&packs, &self.search, &host).map_err(fail)?;
        let (_, answer) = search.get(ident).map_err(fail)?;
        self.entities(&search, answer, 1)
    }

    fn entities(&self, search: &Search<'_, C>, answer: Answer, limit: usize) -> Result<Value, Failure> {
        let found: Found = match answer {
            Answer::Point(lat, lon) => {
                return Ok(json!([{
                    "id": format!("geo:{lat},{lon}"),
                    "kind": "point",
                    "point": {"lat": lat, "lon": lon},
                }]));
            }
            Answer::Found(f) => f,
        };
        let mut out = Vec::new();
        for group in found.groups.iter().take(limit) {
            let Some(&best) = group.first() else { continue };
            let c = &found.pool[best];
            let Some(index) = search.index(c.pack) else {
                continue;
            };
            let layer_name = &index.layers()[c.layer as usize];
            let layer = index.layer(c.layer).map_err(fail)?;
            let row = usize::try_from(c.row).map_err(fail)?;
            let id = layer.id(row).map_err(fail)?;
            let name = if layer.meta().fields.iter().any(|f| f.name == "name") {
                layer.string("name", row).map_err(fail)?
            } else {
                String::new()
            };
            let pack = &self.packs[c.pack as usize].manifest().name;
            out.push(json!({
                "id": id,
                "name": if name.is_empty() { id.clone() } else { name },
                "kind": placewise_search::consts::PLACE_KINDS[c.kind as usize],
                "layer": format!("{pack}/{layer_name}"),
                "row": row,
                "point": {"lat": c.lat, "lon": c.lon},
                "radius_km": f64::from(c.radius_km),
                "score": found.scores[best],
            }));
        }
        Ok(Value::Array(out))
    }
}

/// What search asks of the application, answered by the session's own engine: where points are
/// (de facto country and admin1) and coordinates typed as text. The Python package's reference
/// tables (country and region readings, city aliases, curated regions) and override rules are
/// not in the core, so those answer nothing.
struct EngineHost<'s, C: Container> {
    s: &'s Session<C>,
}

impl<C: Container> Host for EngineHost<'_, C> {
    fn readings(&self, _: &str) -> Result<Vec<(String, Option<String>)>, placewise_search::Error> {
        Ok(Vec::new())
    }

    fn city_alias(&self, _: &str) -> Result<Option<placewise_search::CityAlias>, placewise_search::Error> {
        Ok(None)
    }

    fn region_id(&self, _: &str) -> Result<Option<String>, placewise_search::Error> {
        Ok(None)
    }

    fn coordinates(&self, text: &str) -> Result<Option<(f64, f64)>, placewise_search::Error> {
        Ok(coordinates(text))
    }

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

    fn generic_park(&self, name: &str) -> Result<bool, placewise_search::Error> {
        Ok(crate::parks::generic_name(name))
    }
}

/// "48.8566, 2.3522" (or separated by spaces): a latitude and longitude in range.
fn coordinates(text: &str) -> Option<(f64, f64)> {
    let parts: Vec<&str> = text
        .split(|c: char| c == ',' || c.is_whitespace())
        .filter(|p| !p.is_empty())
        .collect();
    let [a, b] = parts.as_slice() else {
        return None;
    };
    let number = |s: &str| {
        let ok = s
            .chars()
            .all(|c| c.is_ascii_digit() || matches!(c, '.' | '-' | '+'));
        if ok { s.parse::<f64>().ok() } else { None }
    };
    let (lat, lon) = (number(a)?, number(b)?);
    (lat.abs() <= 90.0 && lon.abs() <= 180.0).then_some((lat, lon))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn coordinates_are_read() {
        assert_eq!(coordinates("48.85, 2.35"), Some((48.85, 2.35)));
        assert_eq!(coordinates("-33.9 151.2"), Some((-33.9, 151.2)));
        assert_eq!(coordinates("Paris"), None);
        assert_eq!(coordinates("91, 0"), None);
    }

    #[test]
    fn defaults_follow_the_python_package() {
        let s = default_settings();
        assert_eq!(s.k_notable, 8);
        assert_eq!(s.park_tier_km, [0.0, 25.0, 10.0, 1.0, 0.0]);
    }
}
