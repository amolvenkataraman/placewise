//! The Results of a batch (placewise.engine._results): every step's answer for each point turned
//! into the places, nearby entries, time zone, sources, label and matches its `Result` holds.
//!
//! - fields: country and admin1 (the worldview's), the GeoNames city score's city and locality,
//!   replaced by a world-towns outline's, a municipal unit's and then by the country packs' names;
//!   sublocality, borough, admin2, postal (a country pack's area, else a drawn postcode area, else
//!   the world-postal pack's nearest code),
//!   regions smallest first, the parks the point is within.
//! - tz: the packs' zones, else the nearest city's; beyond every territorial sea the nautical zone
//!   of the longitude ([`label::nautical_zone`], source TZ_NAUTICAL).
//! - near: notable cities, then parks, then notable places not already named (a park the point is
//!   in, a city or park near it); on or beside water, the water's entries too, all nearest first.
//! - airport; water: far offshore the nearest country (OFFSHORE), on a sea or lake that water (ON,
//!   or OVER from the altitude, [`label::on_water`]) with the country moved to `near`.
//! - label ([`label`]): on land the composed label; far offshore "Offshore, 15 km S of Toronto" (the
//!   best city within OFFSHORE_LABEL_KM), else "Offshore, 20 km N of <country>" (its nearest
//!   border); on water "On Lake Ontario", the offshore reference kept after it.
//! - matches ([`matches`]).
//!
//! The answer is plain data: layer rows (and how a naming rule makes their Place), which Python
//! turns into Places with the layers' makers.

pub mod json;
pub mod label;
pub mod makers;
pub mod matches;
pub mod place;
pub mod places;

use std::sync::Arc;

use placewise_pack::probe;
use placewise_pack::sphere::initial_bearing;
use placewise_pack::{Container, Error};

use self::label::{ADMIN1, CITY, COUNTRY, Fields, LOCALITY, Named, PLACE_FIELDS, Park, compass};
use self::places::{Facts, PlaceRef};
use crate::answer::{Admin as AdminAnswer, Rule};
use crate::area::stage as st;
use crate::catalog::{Catalog, LayerId};
use crate::consts::{LICENCE_SOURCE, OFFSHORE_LABEL, TZ_NAUTICAL};
use crate::margins::{Stage, spread};
use crate::naming::{self, Make, Pick};
use crate::viewtables::ViewTables;
use crate::worldview::{Decider, Entry, Order};
use crate::{Engine, Options};

/// How a point relates to a place (placewise.model.Relation).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Relation {
    At,
    Within,
    Near,
    Over,
    Offshore,
    On,
}

impl Relation {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::At => "at",
            Self::Within => "within",
            Self::Near => "near",
            Self::Over => "over",
            Self::Offshore => "offshore",
            Self::On => "on",
        }
    }
}

/// A place at or near the point (placewise.model.Nearby).
#[derive(Clone, Debug, PartialEq)]
pub struct Nearby {
    pub place: PlaceRef,
    pub relation: Relation,
    pub km: f64,
    /// from the point to the place, degrees (None: outlines and water measured to their edge)
    pub bearing: Option<f64>,
    pub compass: Option<&'static str>,
}

impl Nearby {
    /// An entry with the bearing from (lat, lon) to `to`.
    fn toward(place: PlaceRef, relation: Relation, km: f64, (lat, lon): (f64, f64), to: (f64, f64)) -> Self {
        let b = initial_bearing(lat, lon, to.0, to.1);
        Self {
            place,
            relation,
            km,
            bearing: Some(b),
            compass: Some(compass(b)),
        }
    }

    fn plain(place: PlaceRef, relation: Relation, km: f64) -> Self {
        Self {
            place,
            relation,
            km,
            bearing: None,
            compass: None,
        }
    }
}

/// `Result.sources`: field -> "layer:rule", in the order the steps set them.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Sources(pub Vec<(&'static str, String)>);

impl Point {
    /// `Match.accuracy` of the field at `k` in PLACE_FIELDS.
    pub fn accuracy_of(&self, k: usize) -> Option<f64> {
        self.accuracy
            .iter()
            .find(|(f, _)| *f == k)
            .map(|&(_, percent)| percent)
    }
}

impl Sources {
    pub fn get(&self, field: &str) -> Option<&str> {
        self.0.iter().find(|(k, _)| *k == field).map(|(_, v)| v.as_str())
    }

    /// Set a field's source, in its place if it has one.
    fn set(&mut self, field: &'static str, source: String) {
        match self.0.iter_mut().find(|(k, _)| *k == field) {
            Some(e) => e.1 = source,
            None => self.0.push((field, source)),
        }
    }

    /// Set a field's source unless it has one.
    fn or_set(&mut self, field: &'static str, source: impl FnOnce() -> String) {
        if self.get(field).is_none() {
            self.0.push((field, source()));
        }
    }

    /// Whether a field's place comes from an outline drawn from other data (rule "derived"):
    /// `Match.derived`.
    pub fn derived(&self, field: &str) -> bool {
        self.get(field)
            .and_then(|s| s.rsplit_once(':'))
            .is_some_and(|(_, rule)| rule == Rule::Derived.as_str())
    }

    fn remove(&mut self, field: &str) {
        self.0.retain(|(k, _)| *k != field);
    }
}

/// The facts of a point's `Disputed` (placewise.engine._admin.Admin.disputed reads them): the
/// countries row, the disputed area, the admin1 row and the foreign country its code names (-1:
/// none), and the worldview entry that decided the country.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Dispute {
    pub cidx: i64,
    pub area: i64,
    pub aidx: i64,
    /// the admin1 row whose worldview entries decide (-1: none)
    pub sub: i64,
    pub foreign: i64,
    pub applied: String,
}

/// Everything a point's `Result` holds but its coordinates and data version.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Point {
    /// [`label::PLACE_FIELDS`]
    pub fields: [Option<PlaceRef>; 9],
    pub regions: Vec<PlaceRef>,
    pub within: Vec<PlaceRef>,
    pub near: Vec<Nearby>,
    pub airport: Option<Nearby>,
    pub water: Option<Nearby>,
    pub tz: Option<Arc<str>>,
    /// on land or in territorial waters: what Disputed reads
    pub disputed: Option<Dispute>,
    pub sources: Sources,
    pub label: label::Composed,
    pub matches: Vec<matches::Match>,
    /// (index in PLACE_FIELDS, percent) for each field from a drawn outline whose accuracy was
    /// measured (`Match.accuracy`)
    pub accuracy: Vec<(usize, f64)>,
    /// what the answer rests on, for an area lookup ([`crate::area`])
    pub basis: crate::area::Basis,
}

impl Point {
    /// The row whose region's languages name every Place of the point (docs/naming.md, "A
    /// point's languages"): its admin 1's, else its country's. [`Engine::point_at`] leaves out
    /// the disputed.
    pub fn at(&self) -> Option<(LayerId, usize)> {
        at_of(&self.fields)
    }
}

/// [`Point::at`] of a point's fields.
fn at_of(fields: &[Option<PlaceRef>; 9]) -> Option<(LayerId, usize)> {
    [ADMIN1, COUNTRY]
        .into_iter()
        .find_map(|f| fields[f])
        .map(|r| (r.layer, r.row))
}

/// The airport rule's reach (NearSettings, or an override's Tune rule).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AirportReach {
    pub reach_km: f64,
    pub large_km: f64,
    pub scheduled_only: bool,
}

/// What a batch computes (the Geocoder's settings).
#[derive(Clone, Debug, PartialEq)]
pub struct Settings {
    /// notable cities, parks near and notable places (`near`)
    pub near: bool,
    /// false: only the places a point is in (no zones, airport or water)
    pub everything: bool,
    /// how far `near` looks for cities
    pub near_km: f64,
    /// notable cities kept per point before the chosen city is left out
    pub k_notable: usize,
    /// notable cities listed per point
    pub max_near: usize,
    /// None: no airport
    pub airports: Option<AirportReach>,
    /// whether to answer parks (with `everything`, or for an override rule that reads them)
    pub parks: bool,
    /// per park tier, how near counts (placewise.engine._nearby.parks)
    pub park_tier_km: Vec<f64>,
    pub label: label::Label,
}

/// A pick's Place.
fn picked(p: &Option<Pick>) -> Option<PlaceRef> {
    p.as_ref().map(place_of)
}

fn place_of(p: &Pick) -> PlaceRef {
    PlaceRef {
        layer: p.layer,
        row: p.row,
        make: p.make,
    }
}

/// How often a drawn unit's layer was right where it was measured, in percent (its `accuracy`).
fn accuracy<C: Container>(cat: &Catalog<C>, layer: LayerId, row: usize) -> Result<Option<f64>, Error> {
    let text = cat.strs(layer, crate::consts::ACCURACY_FIELD)?;
    let percent = text.and_then(|t| t.get(row).parse::<f64>().ok());
    Ok(percent.filter(|p| p.is_finite()))
}

/// The licences of the share-alike packs any of a point's places come from, or whose outline chose
/// one (a municipal unit's town is the world pack's place), sorted and joined by ","
/// (`Result.sources["licence"]`), or None when it uses none.
pub(crate) fn licences<C: Container>(cat: &Catalog<C>, p: &Point) -> Option<String> {
    let refs = p.fields.iter().flatten().chain(&p.regions).chain(&p.within);
    let nearby = p.near.iter().chain(&p.airport).chain(&p.water).map(|n| &n.place);
    let by = ["city", "locality", "postal"].into_iter().filter_map(|f| {
        let (layer, _) = p.sources.get(f)?.rsplit_once(':')?;
        cat.by_key(layer)
    });
    let found: std::collections::BTreeSet<&str> = refs
        .chain(nearby)
        .map(|r| r.layer)
        .chain(by)
        .filter_map(|layer| cat.share_alike(cat.pack_of(layer)))
        .collect();
    (!found.is_empty()).then(|| found.into_iter().collect::<Vec<_>>().join(","))
}

fn source(key: &str, rule: Rule) -> String {
    format!("{key}:{}", rule.as_str())
}

/// For an area probe: sorting `near` by distance (beside or on water) gives every point of an area
/// the same order, for points at most `r` km from the one looked up. Entries of one kind (`kinds`:
/// where each kind after the first starts) keep theirs by their own proofs; two of different kinds
/// must be farther apart than their distances can change.
fn keeps_order(near: &[Nearby], kinds: &[usize], r: f64) -> Result<(), String> {
    let kind = |i: usize| kinds.iter().filter(|&&start| start <= i).count();
    for (i, a) in near.iter().enumerate() {
        for (j, b) in near.iter().enumerate().skip(i + 1) {
            if kind(i) != kind(j) && (a.km - b.km).abs() <= 2.0 * r + 1e-6 {
                return Err(format!("near: entries {i} and {j} may swap"));
            }
        }
    }
    Ok(())
}

impl<C: Container> Engine<C> {
    /// The Results of a batch of distinct points: every step (as [`Engine::lookup`], then world
    /// postcodes, the airport, the offshore reference, parks, water and notable places), then
    /// each point's fields, label and matches. `altitude`: metres above mean sea level per point
    /// (NaN: unknown), which only turns ON water into OVER. Longitude 180 is -180, one meridian with
    /// one answer (as in [`crate::area::Area::rect`]).
    pub fn results(
        &self,
        order: &Order,
        lat: &[f64],
        lon: &[f64],
        altitude: Option<&[f64]>,
        s: &Settings,
        prefs: &crate::names::Prefs,
    ) -> Result<Vec<Point>, Error> {
        let cat = &self.catalog;
        let n = lat.len();
        let west: Vec<f64>;
        let lon = if lon.contains(&180.0) {
            west = lon.iter().map(|&x| if x == 180.0 { -180.0 } else { x }).collect();
            &west[..]
        } else {
            lon
        };
        let opt = Options {
            near: s.near,
            near_km: s.near_km,
            k_notable: s.k_notable,
            everything: s.everything,
        };
        let core = self.lookup(order, lat, lon, opt)?;
        let a = &core.admin;
        let named = core.named.as_ref();
        probe::stage(st::POSTAL);
        let (postal_points, areas) = (self.postal()?, self.postal_areas()?);
        let (mut postal, mut postal_area) = (None, Vec::new());
        if postal_points.is_some() || areas.is_some() {
            let mut todo: Vec<bool> = (0..n)
                .map(|i| {
                    self.admin.undisputed(a, i) && named.is_none_or(|m| m.fields[naming::POSTAL][i].is_none())
                })
                .collect();
            let iso2: Vec<&str> = (0..n).map(|i| self.admin.postal_country(a, i)).collect();
            if let Some(areas) = areas {
                postal_area = areas.answer(cat, lat, lon, &iso2, &todo)?;
                for (todo, found) in todo.iter_mut().zip(&postal_area) {
                    *todo &= found.is_none();
                }
            }
            if let Some(p) = postal_points {
                postal = Some(p.answer(cat, lat, lon, &iso2, &todo)?);
            }
        }
        probe::stage(st::AIRPORTS);
        let airports = match (s.airports, self.airports()?) {
            (Some(r), Some(ap)) => Some((
                ap.layer,
                ap.answer(cat, lat, lon, r.reach_km, r.large_km, r.scheduled_only)?,
            )),
            _ => None,
        };
        probe::stage(st::OFFSHORE);
        let offshore = self.admin.offshore(cat, a, lat, lon)?;
        probe::stage(st::PARKS);
        let parks = match (s.parks, self.parks()?) {
            (true, Some(p)) => Some((p, p.answer(cat, lat, lon, s.near, &s.park_tier_km)?)),
            _ => None,
        };
        probe::stage(st::WATER);
        let water = match (s.everything, self.water()?) {
            (true, Some(w)) => Some(w.answer(
                cat,
                lat,
                lon,
                &a.cmode,
                &offshore.water_km,
                &offshore.water_at,
                &a.coast,
                s.near,
            )?),
            _ => None,
        };
        probe::stage(st::NOTABLE);
        let notable = match (s.near, self.notable()?) {
            (true, Some(nb)) => Some(nb.answer(lat, lon)),
            _ => None,
        };
        let view_rows = self.admin.worldviews.as_ref().map(|wv| wv.resolve(order));
        let cities = self.cities()?;
        let city_layer = cities.map(|c| c.layer);
        let city_coords = city_layer.map(|l| cat.coords(l)).transpose()?;
        let countries = self.admin.countries;
        let key = |id: LayerId| cat.key(id);
        let world = |id: Option<LayerId>, rule: Rule| id.map_or_else(String::new, |l| source(key(l), rule));
        let towns_key = self
            .naming()?
            .and_then(|nm| nm.towns.as_ref())
            .map(|t| source(key(t.key), Rule::Polygon));
        let views = self.admin.worldviews.as_ref().map(|w| &w.tables);
        let mut facts = Facts::new(cat, &self.tables, countries, &self.country_names, &self.areas)
            .with_views(views)
            .with_names(&self.names, prefs);
        let water_view = views.and_then(|v| name_view(order, v));
        // a water body's Place, named as the worldview tables name it (Gulf of America under US)
        let water_place = |place: PlaceRef| -> Result<PlaceRef, Error> {
            let Some(v) = views.filter(|v| !v.names.is_empty()) else {
                return Ok(place);
            };
            let id = cat.strs_or_empty(place.layer, "id")?;
            Ok(
                match v.name_index(placewise_pack::fid(id.get(place.row)), water_view) {
                    Some(k) => PlaceRef {
                        make: Make::Named(k as u32),
                        ..place
                    },
                    None => place,
                },
            )
        };
        // a country the view in force names otherwise (China under TW: "People's Republic of
        // China", in every language the tables have), on its own entry only
        let country_place = |place: Option<PlaceRef>| -> Result<Option<PlaceRef>, Error> {
            let (Some(place), Some(v), Some(w)) = (place, views, water_view) else {
                return Ok(place);
            };
            if v.names.is_empty() {
                return Ok(Some(place));
            }
            let id = cat.strs_or_empty(place.layer, "id")?;
            Ok(Some(
                match v.own_name_index(placewise_pack::fid(id.get(place.row)), w) {
                    Some(k) => PlaceRef {
                        make: Make::Named(k as u32),
                        ..place
                    },
                    None => place,
                },
            ))
        };
        probe::stage(st::RESULTS);
        let mut out = Vec::with_capacity(n);
        for i in 0..n {
            let at = (lat[i], lon[i]);
            let land = a.cidx[i] >= 0;
            let mut p = Point {
                basis: crate::area::Basis {
                    land,
                    answered: named.is_some_and(|m| m.answered[i]),
                    by_zip: named.is_some_and(|m| m.by_zip[i]),
                    scored: named.is_none_or(|m| m.scored(i)),
                    own_towns: named.is_some_and(|m| m.own_towns.get(i) == Some(&true)),
                    units: self.naming()?.is_some_and(|n| n.municipal.is_some()),
                    zone: core.zones.as_ref().is_some_and(|z| z.zone[i].is_some()),
                    on_water: false, // set with the water, below
                },
                ..Point::default()
            };
            let src = &mut p.sources;
            p.fields[COUNTRY] = country_place(PlaceRef::of(countries, a.view[i]))?;
            p.fields[ADMIN1] = match a.own_state(i) {
                Some((layer, row)) => Some(PlaceRef::own(layer, row)),
                None => PlaceRef::of(self.admin.admin1, a.aidx[i]),
            };
            if let (Ok(k), Some(d)) = (u16::try_from(a.unit[i]), a.decider[i]) {
                // a view-only admin-1 unit, on the feature whose entries name it
                p.fields[ADMIN1] = self.decider_ref(d).map(|r| PlaceRef {
                    make: Make::Unit(k),
                    ..r
                });
            }
            if let (Some(views), Some(d), Ok(dec)) = (views, a.decider[i], u16::try_from(a.decision[i])) {
                // the pack of the feature decided (the same whether the tables are the pack's own
                // or the built-in copy)
                let pack = self
                    .decider_ref(d)
                    .map_or("", |r| cat.pack_name(cat.pack_of(r.layer)));
                if let Some(dec) = views.traced(dec) {
                    src.set("worldview", format!("{pack}/worldview:{dec}"));
                }
            }
            if p.fields[COUNTRY].is_some() {
                let s = match a.csrc[i] {
                    Some(unit) => source(key(unit), Rule::Polygon),
                    None => world(countries, a.cmode[i]),
                };
                src.set("country", s);
            }
            if p.fields[ADMIN1].is_some() && a.amode[i] != Rule::None {
                // else a country pack's rule gave it, with its source
                let s = match a.state[i] {
                    Some(unit) => source(key(unit.layer), unit.rule),
                    None => world(self.admin.admin1, a.amode[i]),
                };
                src.set("admin1", s);
            }
            let c = core.cities.as_ref();
            let (mut city, mut locality) = (None, None);
            if land {
                city = c.and_then(|c| PlaceRef::of(city_layer, c.city[i]));
                locality = city;
                p.disputed = Some(dispute(a, order, i));
                if city.is_some() {
                    src.set("city", world(city_layer, Rule::Score));
                    src.set("locality", world(city_layer, Rule::Score));
                }
                if let (Some(t), Some(tk)) = (&core.towns, &towns_key) {
                    if t.town[i] >= 0 {
                        // inside a town or city outline
                        city = PlaceRef::of(city_layer, t.city[i]);
                        locality = PlaceRef::of(city_layer, t.locality[i]);
                        let by = |row: i64| {
                            if row == t.place[i] {
                                tk.clone()
                            } else {
                                world(city_layer, Rule::Score)
                            }
                        };
                        src.set("city", by(t.city[i]));
                        src.set("locality", by(t.locality[i]));
                    }
                }
                if let Some(zone) = core.zones.as_ref().and_then(|z| z.zone[i].clone()) {
                    p.tz = Some(zone);
                    let zs = core.zones.as_ref().and_then(|z| z.source[i].as_ref());
                    src.set("tz", zs.map_or_else(String::new, |s| s.text()));
                } else if let Some(name) = city_tz(cities, c, i) {
                    p.tz = Some(name.into());
                    src.set("tz", world(city_layer, Rule::Nearest));
                }
            } else {
                // beyond every territorial sea: the nautical zone of the longitude
                probe::check(&lat[i..=i], &lon[i..=i], |_, region, _| {
                    let [_, w, _, e] = region.degrees();
                    if label::nautical_zone(w - 2e-7) == label::nautical_zone(e + 2e-7) {
                        Ok(())
                    } else {
                        Err("the area spans nautical zones".into())
                    }
                });
                p.tz = Some(label::nautical_zone(lon[i]).into());
                src.set("tz", TZ_NAUTICAL.to_string());
            }
            // every Place in the point's languages, but on disputed ground (Engine::point_at)
            facts.set_at(self.at_for(p.disputed.as_ref(), &p.fields));
            let mut water_near = None;
            if !land && offshore.water[i] >= 0 {
                let w = offshore.water[i];
                let row = view_rows
                    .as_ref()
                    .map_or(w, |v| if v[w as usize] >= 0 { v[w as usize] } else { w });
                if let Some(place) = PlaceRef::of(countries, row) {
                    water_near = Some(Nearby::toward(
                        place,
                        Relation::Offshore,
                        offshore.water_km[i],
                        at,
                        offshore.water_at[i],
                    ));
                    src.set("water", world(countries, Rule::Nearest));
                }
            }
            let mut city_km = None;
            if let Some(m) = named.filter(|m| m.answered[i]) {
                // the naming rules' fields replace the provisional ones
                city = picked(&m.fields[naming::CITY][i]);
                locality = picked(&m.fields[naming::LOCALITY][i]);
                src.remove("city");
                src.remove("locality");
                for (f, field) in naming::FIELDS.iter().enumerate() {
                    if let Some(pick) = &m.fields[f][i] {
                        src.set(field, source(key(m.chosen_by(f, i, pick)), pick.rule));
                    }
                }
                if let Some((id, rule)) = m.admin1[i] {
                    src.set("admin1", source(key(id), rule));
                }
            }
            if let Some(m) = named {
                let mut regions = m.regions[i].clone();
                if !regions.is_empty() {
                    let mut by_area = Vec::with_capacity(regions.len());
                    for &(l, r, rule) in &regions {
                        by_area.push((facts.area(l, r)?, l, r, rule));
                    }
                    by_area.sort_by(|x, y| x.0.total_cmp(&y.0)); // stable: ties keep the order found
                    regions = by_area.into_iter().map(|(_, l, r, rule)| (l, r, rule)).collect();
                    src.set("regions", source(key(regions[0].0), regions[0].2));
                    p.regions = regions.into_iter().map(|(l, r, _)| PlaceRef::own(l, r)).collect();
                }
                if let Some(t) = m.town[i].as_ref().filter(|_| !m.answered[i]) {
                    // the municipal unit the point is in, over the score and the outlines
                    city = Some(place_of(&t.city));
                    locality = Some(place_of(&t.locality));
                    for field in ["city", "locality"] {
                        src.set(field, source(key(t.layer), t.rule));
                    }
                }
                if !m.answered[i] {
                    // admin 2 and 3 from `admin2` and `admin3` layers, where no country pack's
                    // rules ran, and the smaller place in a municipal unit
                    for (f, field) in [
                        (naming::ADMIN2, "admin2"),
                        (naming::ADMIN3, "admin3"),
                        (naming::SUBLOCALITY, "sublocality"),
                    ] {
                        if let Some(pick) = &m.fields[f][i] {
                            src.set(field, source(key(pick.layer), pick.rule));
                        }
                    }
                }
                city_km = m.city_km[i];
                p.fields[2] = picked(&m.fields[naming::ADMIN2][i]);
                p.fields[8] = picked(&m.fields[naming::ADMIN3][i]);
            }
            if a.demoted[i] >= 0 {
                // the admin-1 polygon a view demotes (Hong Kong's districts under CN; Kinmen and
                // Lienchiang under Fujian) is the admin-2, before an admin2 layer's or a country
                // pack's unit a level below it (a Taiwanese township)
                p.fields[2] = PlaceRef::of(self.admin.admin1, a.demoted[i]).map(|r| PlaceRef {
                    make: Make::Admin2,
                    ..r
                });
                src.set("admin2", world(self.admin.admin1, Rule::Worldview));
            }
            if let Some(m) = named {
                p.fields[5] = picked(&m.fields[naming::SUBLOCALITY][i]);
                p.fields[6] = picked(&m.fields[naming::BOROUGH][i]);
                p.fields[7] = picked(&m.fields[naming::POSTAL][i]);
            }
            p.fields[CITY] = city;
            p.fields[LOCALITY] = locality;
            if let Some(Some(found)) = postal_area.get(i) {
                // a postcode area, where no country pack named a postal area
                p.fields[7] = Some(found.place);
                src.set("postal", source(key(found.layer), found.rule));
            }
            if let Some(Some(layer)) = postal.as_ref().map(|a| a.layer[i]) {
                // world postcodes, where no postal area answered
                if p.fields[7].is_none() {
                    p.fields[7] = PlaceRef::of(Some(layer), postal.as_ref().map_or(-1, |a| a.row[i]));
                    src.or_set("postal", || source(key(layer), Rule::Nearest));
                }
            }
            if let Some((layer, ap)) = &airports {
                if ap.row[i] >= 0 {
                    let row = ap.row[i] as usize;
                    let co = cat.coords(*layer)?;
                    let rel = if ap.at[i] { Relation::At } else { Relation::Near };
                    let place = PlaceRef::own(*layer, row);
                    p.airport = Some(Nearby::toward(
                        place,
                        rel,
                        ap.km[i],
                        at,
                        (co.lat[row], co.lon[row]),
                    ));
                    src.set("airport", source(key(*layer), Rule::Nearest));
                }
            }
            // where each kind of entry of `near` after the cities starts
            let mut kinds: Vec<usize> = Vec::new();
            if let (Some(c), Some(cl), Some(co)) = (c, city_layer, &city_coords) {
                if s.max_near > 0 {
                    let k = c.k_notable;
                    let also = core.towns.as_ref().map(|t| t.city[i]);
                    let town = named.and_then(|m| m.town[i].as_ref());
                    // the cities rows the answer names already
                    let named_so = |row: i64| match town {
                        Some(t) => [&t.city, &t.locality]
                            .iter()
                            .any(|p| p.layer == cl && p.row as i64 == row),
                        None => row == c.city[i] || Some(row) == also,
                    };
                    let mut read = k; // how many of the nearest the list was made from
                    for j in 0..k {
                        let (row, km) = (c.notable[i * k + j], c.notable_km[i * k + j]);
                        if row < 0 || named_so(row) || km > s.near_km {
                            continue;
                        }
                        let r = row as usize;
                        let place = PlaceRef::own(cl, r);
                        p.near.push(Nearby::toward(
                            place,
                            Relation::Near,
                            km,
                            at,
                            (co.lat[r], co.lon[r]),
                        ));
                        if p.near.len() == s.max_near {
                            read = j + 1;
                            break;
                        }
                    }
                    if let (true, Some(cities)) = (s.near && k > 0, cities) {
                        let _s = Stage::set(st::NEAR_CITIES);
                        probe::check(&lat[i..=i], &lon[i..=i], |_, region, limits| {
                            cities.prove_notable(cat, region, limits, s.near_km, read)
                        });
                    }
                    if !p.near.is_empty() {
                        src.set("near", source(key(cl), Rule::Nearest));
                    }
                }
            }
            if let Some((pk, found)) = &parks {
                for f in &found.within[i] {
                    p.within.push(PlaceRef::own(pk.layers[f.layer].layer, f.row));
                }
                kinds.push(p.near.len());
                for f in &found.near[i] {
                    let pl = &pk.layers[f.layer];
                    let place = PlaceRef::own(pl.layer, f.row);
                    p.near.push(if pl.point {
                        let co = cat.coords(pl.layer)?;
                        Nearby::toward(place, Relation::Near, f.km, at, (co.lat[f.row], co.lon[f.row]))
                    } else {
                        Nearby::plain(place, Relation::Near, f.km)
                    });
                }
                if let Some(f) = found.within[i].first() {
                    src.or_set("within", || source(key(pk.layers[f.layer].layer), Rule::Polygon));
                }
                if let Some(f) = found.near[i].first() {
                    let pl = &pk.layers[f.layer];
                    let rule = if pl.point { Rule::Radius } else { Rule::Polygon };
                    src.or_set("near", || source(key(pl.layer), rule));
                }
            }
            if let Some(found) = notable.as_ref().map(|nb| &nb[i]).filter(|f| !f.is_empty()) {
                kinds.push(p.near.len());
                // the notable places not already named (a park the point is in, a city or park near)
                let mut named_already = Vec::new();
                for &place in p.within.iter().chain(p.near.iter().map(|e| &e.place)) {
                    named_already.push(facts.name(place)?);
                }
                for f in found {
                    let place = PlaceRef::own(f.layer, f.row);
                    if !named_already.contains(&facts.name(place)?) {
                        let co = cat.coords(f.layer)?;
                        p.near.push(Nearby::toward(
                            place,
                            Relation::Near,
                            f.km,
                            at,
                            (co.lat[f.row], co.lon[f.row]),
                        ));
                    }
                }
                src.or_set("near", || source(key(found[0].layer), Rule::Radius));
            }
            // before the label, whose park rule reads how far the point is from its town
            let town_km = named.and_then(|m| m.town[i].as_ref()).and_then(|t| t.km);
            for (k, field) in PLACE_FIELDS.into_iter().enumerate() {
                if !p.sources.derived(field) {
                    continue;
                }
                let town = named.and_then(|m| m.town[i].as_ref());
                let unit = match (k, town) {
                    (CITY | LOCALITY, Some(t)) => Some((t.layer, t.row)),
                    _ if k == 7 => postal_area.get(i).copied().flatten().map(|f| (f.layer, f.row)),
                    _ => p.fields[k].map(|r| (r.layer, r.row)),
                };
                if let Some((layer, row)) = unit {
                    if let Some(percent) = accuracy(cat, layer, row)? {
                        p.accuracy.push((k, percent));
                    }
                }
            }
            p.matches = matches::matches(&facts, &p.fields, &p.sources, lat[i], lon[i], city_km, town_km)?;
            p.water = water_near.clone();
            p.label = if land {
                self.compose(&mut facts, &s.label, &p)?
            } else if let (Some(c), Some(cl), Some(co)) = (c, city_layer, &city_coords) {
                if c.city[i] >= 0 {
                    // far offshore: the best city within OFFSHORE_LABEL_KM, from its side
                    let r = c.city[i] as usize;
                    let back = initial_bearing(co.lat[r], co.lon[r], lat[i], lon[i]);
                    let name = facts.name(PlaceRef::own(cl, r))?;
                    label::Composed::text(format!(
                        "{OFFSHORE_LABEL}, {} {} of {name}",
                        label::km_text(c.city_km[i]),
                        compass(back)
                    ))
                } else {
                    offshore_label(&mut facts, &water_near)?
                }
            } else {
                offshore_label(&mut facts, &water_near)?
            };
            if let Some(w) = &water {
                // on a sea or lake, or beside water (placewise.engine._nearby.water)
                let mut extra: Vec<Nearby> = Vec::new();
                for (layer, rows, kms) in &w.near {
                    if rows[i] >= 0 {
                        extra.push(Nearby::plain(
                            water_place(PlaceRef::own(*layer, rows[i] as usize))?,
                            Relation::Near,
                            kms[i],
                        ));
                    }
                }
                let on = w.layer[i]
                    .map(|layer| water_place(PlaceRef::own(layer, w.row[i] as usize)))
                    .transpose()?;
                if let (
                    Some(PlaceRef {
                        make: Make::Named(k),
                        layer,
                        ..
                    }),
                    Some(views),
                ) = (on, views)
                {
                    // the water body is named as the tables name it: the decision behind its name,
                    // unless a contested country or admin-1 answer names one already
                    if p.sources.get("worldview").is_none() {
                        if let Some(dec) = views.traced(views.names[k as usize].decision) {
                            let pack = cat.pack_name(cat.pack_of(layer));
                            p.sources.set("worldview", format!("{pack}/worldview:{dec}"));
                        }
                    }
                }
                if on.is_some() || !extra.is_empty() {
                    if let (Some(place), Some(layer)) = (on, w.layer[i]) {
                        let how = label::on_water(altitude.map_or(f64::NAN, |alt| alt[i]), w.surface[i]);
                        let relation = match how {
                            label::OnWater::On => Relation::On,
                            label::OnWater::Over => Relation::Over,
                        };
                        let (to_lat, to_lon) = w.at[i];
                        let mut entry = Nearby::plain(place, relation, w.km[i]);
                        if to_lat.is_finite() {
                            entry = Nearby::toward(place, relation, w.km[i], at, (to_lat, to_lon));
                        }
                        if let Some(country) = p.water.take() {
                            extra.push(country); // the nearest country, far offshore
                        }
                        p.water = Some(entry);
                        p.basis.on_water = true;
                        let rule = if w.snapped[i] {
                            Rule::Nearest
                        } else {
                            Rule::Polygon
                        };
                        p.sources.set("water", source(key(layer), rule));
                        let mut on = facts.on_water_label(how, place)?;
                        if !land && on.text != on.parts[0].1 {
                            if let Some(rest) = p.label.text.strip_prefix(OFFSHORE_LABEL) {
                                on.text.push_str(rest);
                            }
                        }
                        p.label = on;
                    }
                    kinds.push(p.near.len());
                    p.near.extend(extra);
                    let of_order = Stage::set(st::NEAR_ORDER);
                    probe::check(&lat[i..=i], &lon[i..=i], |_, region, _| {
                        keeps_order(&p.near, &kinds, spread(region))
                    });
                    drop(of_order);
                    // nearest first; a stable sort keeps equal distances in their order
                    p.near.sort_by(|x, y| (x.km + 0.0).total_cmp(&(y.km + 0.0)));
                }
            }
            if let Some(licence) = licences(cat, &p) {
                p.sources.set(LICENCE_SOURCE, licence);
            }
            out.push(p);
        }
        Ok(out)
    }

    /// [`Point::at`], except on disputed ground (a disputed area, an admin 1 or country the
    /// worldview tables flag: what `Result.disputed` reports): there each Place keeps its own
    /// languages, since a claimant's language would rename it (Stanley as "Puerto Argentino"
    /// under AR, Crimea's Places in Russian under every view), and a contested name changes only
    /// by a decision (placewise-data decision 0068; docs/naming.md, "A point's languages").
    pub fn point_at(&self, p: &Point) -> Option<(LayerId, usize)> {
        self.at_for(p.disputed.as_ref(), &p.fields)
    }

    /// [`Engine::point_at`] of a point's disputed facts and fields.
    fn at_for(&self, disputed: Option<&Dispute>, fields: &[Option<PlaceRef>; 9]) -> Option<(LayerId, usize)> {
        if let Some(d) = disputed {
            if self
                .admin
                .disputed(d.cidx, d.area, d.sub, d.foreign, &d.applied, String::new)
                .is_some()
            {
                return None;
            }
        }
        at_of(fields).map(|at| self.speaks(at, fields))
    }

    /// The row whose region's languages a point speaks: a state the world pack doesn't have is in
    /// no language policy, so its country's.
    fn speaks(&self, at: (LayerId, usize), fields: &[Option<PlaceRef>; 9]) -> (LayerId, usize) {
        let own = self.admin.states.as_ref().is_some_and(|s| s.has(at.0));
        match fields[COUNTRY] {
            Some(c) if own => (c.layer, c.row),
            _ => at,
        }
    }

    /// The row of the feature whose worldview entries decided (its point and box).
    fn decider_ref(&self, d: Decider) -> Option<PlaceRef> {
        let (layer, row) = match d {
            Decider::Country(j) => (self.admin.countries?, j),
            Decider::Area(k) => (self.admin.areas?, k),
            Decider::Admin1(r) => (self.admin.admin1?, r),
        };
        Some(PlaceRef::own(layer, row))
    }

    /// The label of a point on land from its fields.
    pub(crate) fn compose(
        &self,
        facts: &mut Facts<'_, C>,
        settings: &label::Label,
        p: &Point,
    ) -> Result<label::Composed, Error> {
        let mut names = Vec::with_capacity(8);
        for f in &p.fields {
            names.push(f.map(|r| facts.name(r)).transpose()?);
        }
        let mut points = [None, None];
        for (k, f) in [CITY, LOCALITY].into_iter().enumerate() {
            if let Some(r) = p.fields[f] {
                points[k] = facts.point(r)?;
            }
        }
        let template = settings.template.is_some();
        let mut parks = Vec::new();
        if template || settings.parks {
            for &w in &p.within {
                let (tier, designation) = facts.park(w)?;
                parks.push((facts.name(w)?, tier, designation, facts.bbox(w)?));
            }
        }
        let (mut region, mut airport, mut water) = (None, None, None);
        if template {
            region = p.regions.first().map(|&r| facts.name(r)).transpose()?;
            airport = p.airport.as_ref().map(|e| facts.name(e.place)).transpose()?;
            water = p.water.as_ref().map(|e| facts.name(e.place)).transpose()?;
        }
        let country_en = match p.fields[COUNTRY] {
            Some(r) => facts.country_en(r)?,
            None => None,
        };
        let nameless = p.fields.iter().all(Option::is_none);
        let disputed = if nameless {
            self.dispute_of(facts, p)?.map(|d| d.name)
        } else {
            None
        };
        let cities = self.cities()?.map(|c| c.layer);
        let mut fields = Fields {
            disputed: disputed.as_deref(),
            country_en: country_en.as_deref(),
            region: region.as_deref(),
            airport: airport.as_deref(),
            water: water.as_deref(),
            leading: label::Leading::of(
                ["sublocality", "locality", "city"].map(|f| p.sources.get(f)),
                p.fields[CITY].is_some_and(|c| cities != Some(c.layer)),
            ),
            ..Fields::default()
        };
        for (k, name) in names.iter().enumerate() {
            fields.places[k] = name.as_deref().map(|name| Named {
                name,
                point: match k {
                    CITY => points[0],
                    LOCALITY => points[1],
                    _ => None,
                },
                km: p.matches.iter().find(|m| m.0 == k).and_then(|m| m.2),
            });
        }
        fields.within = parks
            .iter()
            .map(|(name, tier, designation, bbox)| Park {
                name,
                tier: *tier,
                designation: designation.as_deref(),
                bbox: *bbox,
            })
            .collect();
        Ok(label::compose(settings, &fields))
    }
}

/// "Offshore, 20 km N of <country>" from the nearest country's border, else "Offshore".
fn offshore_label<C: Container>(
    facts: &mut Facts<'_, C>,
    water: &Option<Nearby>,
) -> Result<label::Composed, Error> {
    let Some(w) = water else {
        return Ok(label::Composed::text(OFFSHORE_LABEL.to_string()));
    };
    let word = label::opposite(w.compass.unwrap_or(""));
    let name = facts.name(w.place)?;
    Ok(label::Composed::text(format!(
        "{OFFSHORE_LABEL}, {} {word} of {name}",
        label::km_text(w.km)
    )))
}

/// The time zone of point i's nearest city ("" and unknown: None).
fn city_tz<'c>(
    cities: Option<&'c crate::cities::Cities>,
    c: Option<&crate::answer::Cities>,
    i: usize,
) -> Option<&'c str> {
    let tz = cities?.tz.as_ref()?;
    let row = usize::try_from(c?.tz[i]).ok()?;
    Some(tz.get(row)).filter(|z| !z.is_empty())
}

fn dispute(a: &AdminAnswer, order: &Order, i: usize) -> Dispute {
    Dispute {
        cidx: a.cidx[i],
        area: a.area[i],
        aidx: a.aidx[i],
        foreign: a.foreign[i],
        sub: a.sub[i],
        applied: order.label(a.applied[i]).to_string(),
    }
}

/// The view whose names water bodies take under `order`: the first view of the order the tables
/// know, unless `de_facto` comes first (then their default names).
pub fn name_view(order: &Order, views: &ViewTables) -> Option<u16> {
    for (entry, _) in &order.entries {
        match entry {
            Entry::DeFacto => return None,
            Entry::Disputed => {}
            Entry::View(v) => {
                if let Some(i) = views.view(v) {
                    return Some(i);
                }
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn entries_of_different_kinds_keep_their_order_only_when_far_apart() {
        let near: Vec<Nearby> = [3.0, 3.5, 5.0]
            .iter()
            .enumerate()
            .map(|(row, &km)| Nearby {
                place: PlaceRef::own(LayerId(0), row),
                relation: Relation::Near,
                km,
                bearing: None,
                compass: None,
            })
            .collect();
        // two cities, whose own proof keeps them in order, then a park
        assert!(keeps_order(&near, &[2], 0.7).is_ok());
        assert!(keeps_order(&near, &[2], 0.75).is_err()); // 3.5 + 0.75 = 5 - 0.75
        // a city and two parks
        assert!(keeps_order(&near, &[1], 0.2).is_ok());
        assert!(keeps_order(&near, &[1], 0.3).is_err());
        assert!(keeps_order(&near, &[0, 3], 9.0).is_ok()); // one kind only
    }
}
