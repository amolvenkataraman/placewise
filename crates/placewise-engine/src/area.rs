//! Area lookup (#12, `docs/area-lookup.md`): the answer for a whole box or polygon, field by
//! field, or which fields straddle it.
//!
//! The engine runs at one point of each connected part of the area, inside an area probe
//! ([`placewise_pack::probe`]): every position query it makes there is checked against the whole
//! part, and a query that might answer differently somewhere in it fails the stage it belongs to
//! ([`stage`]). A field is uniform when every stage its answer is made from passed in every part,
//! and the parts agree on it; uniform fields keep the point's answer, the others are left empty and
//! listed in `straddles`. A field's answer is its identity: the same place in the same relation
//! (within, near, on ...); distances, which do vary over an area, become a range that holds the
//! distance from every point of it.
//!
//! What can't be proven straddles. Never the other way round: a field reported uniform has that
//! answer at every point.

use placewise_pack::probe::{self, Limits, Region};
use placewise_pack::sphere::angle_to_km;
use placewise_pack::{Container, Error};

use crate::Engine;
use crate::results::label::{self, ADMIN1, CITY, COUNTRY, LOCALITY, SUBLOCALITY};
use crate::results::places::{Facts, PlaceRef};
use crate::results::{Nearby, Point, Relation, Settings};
use crate::worldview::Order;

/// The engine's stages, as area probes tell them apart.
pub mod stage {
    /// country, disputed area, country packs' units, worldview
    pub const COUNTRY: usize = 0;
    /// the country packs' boundaries (their admin1 and finest units)
    pub const BOUNDS: usize = 1;
    pub const ZONES: usize = 2;
    pub const CITIES: usize = 3;
    pub const TOWNS: usize = 4;
    /// the country packs' names
    pub const NAMES: usize = 5;
    /// the country packs' postal areas, looked up among their names: read nothing the names' other
    /// rules found
    pub const UNITS: usize = 6;
    /// `admin2` and `admin3` layers
    pub const ADMIN2: usize = 7;
    pub const POSTAL: usize = 8;
    pub const AIRPORTS: usize = 9;
    /// the nearest country far offshore
    pub const OFFSHORE: usize = 10;
    /// parks a point is within
    pub const PARKS: usize = 11;
    /// parks near a point
    pub const PARKS_NEAR: usize = 12;
    pub const WATER: usize = 13;
    pub const NOTABLE: usize = 14;
    /// the fields made from the steps' answers (the nautical zone)
    pub const RESULTS: usize = 15;
    /// admin1 (and the worldview's admin1)
    pub const ADMIN1: usize = 16;
    /// the GeoNames cities nearest a point, as the country packs' names read them
    pub const LOCAL: usize = 17;
    /// the nearest city's time zone, where no zone polygon answers
    pub const CITY_TZ: usize = 18;
    /// notable cities near a point
    pub const NEAR_CITIES: usize = 19;
    /// water beside a point (for `near`)
    pub const WATER_NEAR: usize = 20;
    /// the country packs' sublocalities: the places and named points inside a unit, which only
    /// `sublocality` reads
    pub const SUBLOCALITY: usize = 21;
    /// the order of `near`'s entries of different kinds, where water sorts them together
    pub const NEAR_ORDER: usize = 22;
    /// the India pack's districts, looked up among its names
    pub const DISTRICTS: usize = 23;
    /// the municipal units, which name the town
    pub const MUNICIPAL: usize = 24;
    /// the metro areas and curated regions of packs without rules of their own
    pub const REGIONS: usize = 25;

    pub const NAMES_ALL: [&str; 26] = [
        "country",
        "bounds",
        "zones",
        "cities",
        "towns",
        "names",
        "units",
        "admin2",
        "postal",
        "airports",
        "offshore",
        "parks",
        "parks_near",
        "water",
        "notable",
        "results",
        "admin1",
        "local",
        "city_tz",
        "near_cities",
        "water_near",
        "sublocality",
        "near_order",
        "districts",
        "municipal",
        "regions",
    ];
}

/// The fields an area answer holds or straddles, in `Result`'s order.
pub const FIELDS: [&str; 16] = [
    "country",
    "admin1",
    "admin2",
    "admin3",
    "city",
    "locality",
    "sublocality",
    "borough",
    "postal",
    "tz",
    "regions",
    "within",
    "near",
    "airport",
    "water",
    "disputed",
];

/// The most vertices an area's polygons may have, all rings together.
pub const MAX_VERTICES: usize = 10_000;

const EAST_E7: i32 = 1_799_999_999;
const WEST_E7: i32 = -1_800_000_000;

/// What can't be proven of a point's answer from the probe alone.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Basis {
    /// in a country, or its territorial sea
    pub land: bool,
    /// a country pack's naming rules answered
    pub answered: bool,
    /// the names it gave read the ZIP Code area
    pub by_zip: bool,
    /// its city or locality read the GeoNames city score
    pub scored: bool,
    /// a pack has municipal units, which name towns and the smaller places in them
    pub units: bool,
    /// the point's municipal unit has towns of its own inside: the city score chose between them
    pub own_towns: bool,
    /// the packs' zones gave the time zone
    pub zone: bool,
    /// on a sea, a lake or a reservoir
    pub on_water: bool,
}

/// An area: one or more connected parts on the e7 grid.
#[derive(Clone, Debug, PartialEq)]
pub struct Area {
    pub parts: Vec<Region>,
}

fn lat_ok(v: f64) -> bool {
    v.is_finite() && v.abs() <= 90.0
}

fn lon_ok(v: f64) -> bool {
    v.is_finite() && v.abs() <= 180.0
}

impl Area {
    /// The box south..north, west..east (degrees, edges included): across the antimeridian when
    /// west > east. Longitude 180 is -180: it belongs to a box only from its west edge (a box
    /// ending at 180 ends just before it).
    pub fn rect(south: f64, west: f64, north: f64, east: f64) -> Result<Self, String> {
        if !(lat_ok(south) && lat_ok(north)) {
            return Err("a latitude of the area is not within -90..90".to_string());
        }
        if !(lon_ok(west) && lon_ok(east)) {
            return Err("a longitude of the area is not within -180..180".to_string());
        }
        if south > north {
            return Err(format!("south {south} is north of north {north}"));
        }
        let e7 = placewise_pack::geometry::to_e7;
        let (s, n) = (e7(south), e7(north));
        let w = if west == 180.0 {
            WEST_E7
        } else {
            e7(west).min(EAST_E7)
        };
        let e = if east == 180.0 {
            EAST_E7
        } else {
            e7(east).min(EAST_E7)
        };
        let parts = if w <= e {
            vec![Region::rect([s, w, n, e])]
        } else {
            vec![Region::rect([s, w, n, EAST_E7]), Region::rect([s, WEST_E7, n, e])]
        };
        Ok(Self { parts })
    }

    /// Polygons, each an outer ring then its holes, each ring of (lon, lat) vertices (GeoJSON's
    /// order), closed or not. Polygons are flat in longitude and latitude (one crossing the
    /// antimeridian is two polygons, one each side); a point belongs to one when its e7 rounding
    /// lies in it, edges included. See [`Region::polygon`] for what a polygon may be.
    pub fn polygons(polygons: &[Vec<Vec<(f64, f64)>>]) -> Result<Self, String> {
        if polygons.is_empty() {
            return Err("an area needs a polygon".into());
        }
        let total: usize = polygons.iter().flatten().map(Vec::len).sum();
        if total > MAX_VERTICES {
            return Err(format!(
                "an area may have at most {MAX_VERTICES} vertices ({total} given)"
            ));
        }
        let e7 = placewise_pack::geometry::to_e7;
        let mut parts = Vec::with_capacity(polygons.len());
        for (k, rings) in polygons.iter().enumerate() {
            let mut out = Vec::with_capacity(rings.len());
            for ring in rings {
                let mut r = Vec::with_capacity(ring.len());
                for &(lon, lat) in ring {
                    if !(lat_ok(lat) && lon_ok(lon)) {
                        return Err(format!(
                            "polygon {k}: ({lon}, {lat}) is not a longitude, latitude"
                        ));
                    }
                    r.push((e7(lat), e7(lon)));
                }
                out.push(r);
            }
            parts.push(Region::polygon(out, MAX_VERTICES).map_err(|e| format!("polygon {k}: {e}"))?);
        }
        Ok(Self { parts })
    }
}

/// What something that rewrites answers after the engine, where no probe sees it (an override
/// hook), says it may change: some fields, at points of an extent.
#[derive(Clone, Debug, PartialEq)]
pub struct Effect {
    /// a bit per field of [`FIELDS`]
    fields: u64,
    /// None: anywhere
    extent: Option<Area>,
}

impl Effect {
    /// `fields`: names of [`FIELDS`] (None: every field).
    pub fn new(fields: Option<&[String]>, extent: Option<Area>) -> Result<Self, String> {
        let mut mask = 0;
        for f in fields.unwrap_or_default() {
            let k = FIELDS
                .iter()
                .position(|g| g == f)
                .ok_or_else(|| format!("{f:?} is not a field of an area's answer: {}", FIELDS.join(", ")))?;
            mask |= bit(k);
        }
        Ok(Self {
            fields: if fields.is_none() { u64::MAX } else { mask },
            extent,
        })
    }

    /// Whether it may change field k of [`FIELDS`] somewhere in `area`.
    fn changes(&self, k: usize, area: &Area) -> bool {
        self.fields & bit(k) != 0
            && self
                .extent
                .as_ref()
                .is_none_or(|e| e.parts.iter().any(|p| area.parts.iter().any(|q| p.meets(q))))
    }
}

/// An area's answer.
#[derive(Clone, Debug, PartialEq)]
pub struct AreaPoint {
    /// the uniform fields' answers (the others empty), with their sources and the label made of
    /// them; nearby entries without a bearing
    pub point: Point,
    /// the fields that may differ within the area, in [`FIELDS`]' order
    pub straddles: Vec<&'static str>,
    /// per uniform nearby entry, the least and greatest distance (km) from the area: the airport,
    /// the water, each of `near`
    pub airport_km: Option<[f64; 2]>,
    pub water_km: Option<[f64; 2]>,
    pub near_km: Vec<[f64; 2]>,
    /// the point looked up in each part
    pub at: Vec<(f64, f64)>,
    /// per part, why stages failed: (stage, reason)
    pub why: Vec<Vec<(&'static str, String)>>,
}

const fn bit(s: usize) -> u64 {
    1 << s
}

/// The stages field `f` (of [`FIELDS`]) is made from, given what the point found.
fn needs(f: &str, b: Basis) -> u64 {
    use stage::*;
    let admin = bit(COUNTRY) | bit(ADMIN1);
    let bounds = admin | bit(BOUNDS);
    let mut names = bounds | bit(ZONES) | bit(TOWNS) | bit(NAMES) | bit(LOCAL);
    if b.by_zip {
        names |= bit(UNITS);
    }
    if b.scored {
        names |= bit(CITIES);
    }
    // a municipal unit may name the town where the point looked up had none
    let town = names | bit(MUNICIPAL);
    match f {
        "country" => bit(COUNTRY),
        "admin1" | "disputed" => bounds,
        "admin2" | "admin3" if b.answered => bounds | bit(DISTRICTS) | bit(ADMIN2),
        "admin2" | "admin3" => bounds | bit(ADMIN2),
        "borough" if b.answered => bounds,
        "sublocality" if b.units && !b.answered => {
            // in a municipal unit, the place the world's packs answer or the nearest
            let inside = bit(ZONES) | bit(CITIES) | bit(TOWNS) | bit(SUBLOCALITY);
            bounds | bit(MUNICIPAL) | if b.scored && !b.own_towns { 0 } else { inside }
        }
        "borough" | "sublocality" if !b.answered => admin,
        "regions" if !b.answered => bounds | bit(REGIONS),
        "sublocality" => town | bit(SUBLOCALITY),
        "regions" => names | bit(REGIONS),
        "city" | "locality" if !b.land => admin,
        "city" | "locality" if b.answered => town,
        // the municipal unit's, whatever the score or an outline would say
        "city" | "locality" if !b.scored && !b.own_towns => bounds | bit(MUNICIPAL),
        "city" | "locality" => bounds | bit(ZONES) | bit(CITIES) | bit(TOWNS) | bit(MUNICIPAL),
        "postal" if b.answered => bounds | bit(UNITS) | bit(POSTAL),
        "postal" => admin | bit(POSTAL),
        "tz" if !b.land => admin | bit(RESULTS),
        "tz" if b.zone => bounds | bit(ZONES),
        "tz" => bounds | bit(ZONES) | bit(CITY_TZ),
        "within" => bit(PARKS),
        "airport" => bit(AIRPORTS),
        // on water, whatever country is nearest
        "water" if b.on_water => admin | bit(WATER),
        "water" => admin | bit(OFFSHORE) | bit(WATER),
        "near" => {
            // notable cities (but the point's own, by its names and the score) and places, parks
            // and water near: every step but those only other fields read
            let mut unread = bit(SUBLOCALITY) | bit(DISTRICTS) | bit(ADMIN2) | bit(POSTAL);
            unread |= bit(AIRPORTS) | bit(CITY_TZ) | bit(RESULTS) | bit(REGIONS);
            if !b.by_zip {
                unread |= bit(UNITS);
            }
            !unread
        }
        _ => u64::MAX,
    }
}

/// Field `f`'s answer, as identity (places and relations, no distances).
#[derive(PartialEq)]
enum Value<'p> {
    Place(Option<PlaceRef>),
    Places(&'p [PlaceRef]),
    Near(Vec<(PlaceRef, Relation)>),
    Entry(Option<(PlaceRef, Relation)>),
    Text(Option<&'p str>),
    Dispute(Option<&'p crate::results::Dispute>),
}

fn value<'p>(p: &'p Point, f: &str) -> Value<'p> {
    let entry = |e: &Option<Nearby>| e.as_ref().map(|e| (e.place, e.relation));
    match f {
        "country" => Value::Place(p.fields[COUNTRY]),
        "admin1" => Value::Place(p.fields[ADMIN1]),
        "admin2" => Value::Place(p.fields[2]),
        "admin3" => Value::Place(p.fields[8]),
        "city" => Value::Place(p.fields[CITY]),
        "locality" => Value::Place(p.fields[LOCALITY]),
        "sublocality" => Value::Place(p.fields[5]),
        "borough" => Value::Place(p.fields[6]),
        "postal" => Value::Place(p.fields[7]),
        "tz" => Value::Text(p.tz.as_deref()),
        "regions" => Value::Places(&p.regions),
        "within" => Value::Places(&p.within),
        "near" => Value::Near(p.near.iter().map(|e| (e.place, e.relation)).collect()),
        "airport" => Value::Entry(entry(&p.airport)),
        "water" => Value::Entry(entry(&p.water)),
        "disputed" => Value::Dispute(p.disputed.as_ref()),
        _ => unreachable!("not an area field: {f}"),
    }
}

/// What the sources of a point's names say of its label (not whether its city is a unit, which the
/// city itself tells).
fn leading(p: &Point) -> label::Leading {
    label::Leading::of(
        ["sublocality", "locality", "city"].map(|f| p.sources.get(f)),
        false,
    )
}

/// Whether two points with the same value of field `f` have the same part of the label from it.
fn same_leading(a: &Point, b: &Point, f: &str) -> bool {
    let (a, b) = (leading(a), leading(b));
    match f {
        "sublocality" => a.sublocality_leads == b.sublocality_leads,
        "locality" | "city" => a.city_follows == b.city_follows,
        _ => true,
    }
}

/// Empty field `f` of `p`.
fn clear(p: &mut Point, f: &str) {
    match f {
        "country" => p.fields[COUNTRY] = None,
        "admin1" => p.fields[ADMIN1] = None,
        "admin2" => p.fields[2] = None,
        "admin3" => p.fields[8] = None,
        "city" => p.fields[CITY] = None,
        "locality" => p.fields[LOCALITY] = None,
        "sublocality" => p.fields[5] = None,
        "borough" => p.fields[6] = None,
        "postal" => p.fields[7] = None,
        "tz" => p.tz = None,
        "regions" => p.regions.clear(),
        "within" => p.within.clear(),
        "near" => p.near.clear(),
        "airport" => p.airport = None,
        "water" => p.water = None,
        "disputed" => p.disputed = None,
        _ => unreachable!("not an area field: {f}"),
    }
}

/// How far (km) any point of `region` can be from the point looked up in it.
pub(crate) fn spread(region: &Region) -> f64 {
    let [s, w, n, e] = region.degrees();
    let (lat, lon) = region.at;
    let slack = 2e-7;
    let dlat = (lat - s).max(n - lat) + slack;
    let dlon = (lon - w).max(e - lon) + slack;
    let low = if s <= 0.0 && n >= 0.0 {
        0.0
    } else {
        s.abs().min(n.abs()) - slack
    };
    let cos_max = libm::cos(low.max(0.0).to_radians()).min(1.0);
    angle_to_km(dlat.to_radians() + dlon.to_radians() * cos_max) * (1.0 + 1e-9) + 1e-9
}

/// Widen `range` to hold [km - r, km + r].
fn widen(range: &mut Option<[f64; 2]>, km: f64, r: f64) {
    let (lo, hi) = ((km - r).max(0.0), km + r);
    *range = Some(match *range {
        Some([a, b]) => [a.min(lo), b.max(hi)],
        None => [lo, hi],
    });
}

/// The km from every point of the area to the place of a label field (`k`, [`label::PLACE_FIELDS`]):
/// 0 where the point is in it, else the range of each part's distance widened by the part's spread;
/// None where a part doesn't measure it.
fn town_range(found: &[(Point, probe::Report)], parts: &[Region], k: usize) -> Option<[f64; 2]> {
    let mut range = None;
    for ((p, _), region) in found.iter().zip(parts) {
        let &(_, relation, km) = p.matches.iter().find(|m| m.0 == k)?;
        match relation {
            Relation::Within => widen(&mut range, 0.0, 0.0),
            _ => widen(&mut range, km?, spread(region)),
        }
    }
    range
}

/// A source's field (None: always kept).
fn source_field(key: &str) -> Option<&str> {
    match key {
        "worldview" => Some("country"),
        crate::consts::LICENCE_SOURCE => None,
        k => Some(k),
    }
}

/// Whether a point's test against a feature's box (south, west, north, east; west > east across
/// the antimeridian), widened by `dlat` degrees of latitude and by between `narrow` and `wide`
/// degrees of longitude (the widening grows with the point's latitude), comes out the same for
/// every point of `region`: all of it inside the narrowest box, or none of it in the widest.
pub fn box_decided(region: &Region, [s, w, n, e]: [f64; 4], dlat: f64, narrow: f64, wide: f64) -> bool {
    let m = 2e-7;
    let [rs, rw, rn, re] = region.degrees();
    let lat_in = rs - m >= s - dlat && rn + m <= n + dlat;
    let lon_in = if w <= e {
        rw - m >= w - narrow && re + m <= e + narrow
    } else {
        rw - m >= w - narrow || re + m <= e + narrow
    };
    if lat_in && lon_in {
        return true;
    }
    let e7 = |v: f64, up: bool| {
        let x = v * 1e7;
        let x = if up { libm::ceil(x) } else { libm::floor(x) };
        x.clamp(-1.9e9, 1.9e9) as i32
    };
    let (bs, bn) = (e7(s - dlat - m, false), e7(n + dlat + m, true));
    let boxes = if w <= e {
        vec![[bs, e7(w - wide - m, false), bn, e7(e + wide + m, true)]]
    } else {
        vec![
            [bs, e7(w - wide - m, false), bn, i32::MAX],
            [bs, i32::MIN, bn, e7(e + wide + m, true)],
        ]
    };
    !boxes.into_iter().any(|b| region.meets_box(b))
}

impl<C: Container> Engine<C> {
    /// The answer of each area: [`Engine::results`] at a point of each part, probed
    /// ([`placewise_pack::probe`]), each field kept where it is proven the same over the whole
    /// area and listed in `straddles` elsewhere. `limits`: the work any one check may do;
    /// `effects`: what is changed in the answers after the engine, which straddles.
    pub fn results_area(
        &self,
        order: &Order,
        areas: &[Area],
        s: &Settings,
        prefs: &crate::names::Prefs,
        limits: Limits,
        effects: &[Effect],
    ) -> Result<Vec<AreaPoint>, Error> {
        areas
            .iter()
            .map(|a| self.area_point(order, a, s, prefs, limits, effects))
            .collect()
    }

    fn area_point(
        &self,
        order: &Order,
        area: &Area,
        s: &Settings,
        prefs: &crate::names::Prefs,
        limits: Limits,
        effects: &[Effect],
    ) -> Result<AreaPoint, Error> {
        let mut found: Vec<(Point, probe::Report)> = Vec::with_capacity(area.parts.len());
        for region in &area.parts {
            let (lat, lon) = region.at;
            let (points, report) = probe::run(region.clone(), limits, || {
                self.results(order, &[lat], &[lon], None, s, prefs)
            });
            let point = points?.pop().expect("one point");
            found.push((point, report));
        }
        let uniform: Vec<bool> = FIELDS
            .iter()
            .enumerate()
            .map(|(k, &f)| {
                !effects.iter().any(|e| e.changes(k, area))
                    && found.iter().all(|(p, r)| r.passed_all(needs(f, p.basis)))
                    && found.windows(2).all(|w| value(&w[0].0, f) == value(&w[1].0, f))
                    && found.windows(2).all(|w| same_leading(&w[0].0, &w[1].0, f))
            })
            .collect();
        let land = found
            .iter()
            .all(|(p, r)| r.passed(stage::COUNTRY) && p.basis.land == found[0].0.basis.land);
        let mut point = found[0].0.clone();
        let mut straddles = Vec::new();
        for (k, &f) in FIELDS.iter().enumerate() {
            if !uniform[k] {
                clear(&mut point, f);
                straddles.push(f);
            }
        }
        let kept = |f: &str| FIELDS.iter().position(|&g| g == f).is_none_or(|k| uniform[k]);
        point.sources.0.retain(|(key, _)| match source_field(key) {
            Some("country") if *key == "worldview" => kept("country") && kept("water") && kept("admin1"),
            Some(f) => kept(f),
            None => false,
        });
        if let Some(licence) = crate::results::licences(&self.catalog, &point) {
            point.sources.0.push((crate::consts::LICENCE_SOURCE, licence));
        }
        // the park label reads how far the point is from its town: over the area, a range
        let towns = [CITY, LOCALITY, SUBLOCALITY].map(|k| town_range(&found, &area.parts, k));
        point.matches.clear();
        // distances: a range over the area; bearings vary, so none
        let (mut airport_km, mut water_km) = (None, None);
        let mut near_km: Vec<Option<[f64; 2]>> = vec![None; point.near.len()];
        for ((p, _), region) in found.iter().zip(&area.parts) {
            let r = spread(region);
            if let (Some(e), true) = (&p.airport, point.airport.is_some()) {
                widen(&mut airport_km, e.km, r);
            }
            if let (Some(e), true) = (&p.water, point.water.is_some()) {
                widen(&mut water_km, e.km, r);
            }
            if !point.near.is_empty() {
                for (k, e) in p.near.iter().enumerate() {
                    widen(&mut near_km[k], e.km, r);
                }
            }
        }
        for e in point
            .near
            .iter_mut()
            .chain(point.airport.as_mut())
            .chain(point.water.as_mut())
        {
            e.bearing = None;
            e.compass = None;
        }
        if let (Some(e), Some([lo, _])) = (point.airport.as_mut(), airport_km) {
            e.km = lo;
        }
        if let (Some(e), Some([lo, _])) = (point.water.as_mut(), water_km) {
            e.km = lo;
        }
        for (e, r) in point.near.iter_mut().zip(&near_km) {
            if let Some([lo, _]) = r {
                e.km = *lo;
            }
        }
        point.label = self.proven_label(s, prefs, &mut point, &mut straddles, towns, land)?;
        let why = found
            .iter()
            .map(|(_, r)| {
                r.why
                    .iter()
                    .map(|(k, w)| (stage::NAMES_ALL[*k], w.clone()))
                    .collect()
            })
            .collect();
        Ok(AreaPoint {
            point,
            straddles,
            airport_km,
            water_km,
            near_km: near_km.into_iter().flatten().collect(),
            at: area.parts.iter().map(|r| r.at).collect(),
            why,
        })
    }

    /// The area's label, proven: composed at both ends of each town's distance range over the area
    /// (`towns`, the city's, the locality's and the sublocality's), it holds when every end composes alike; else the
    /// park label rule could name the town at one point and not at another, so the towns straddle.
    fn proven_label(
        &self,
        s: &Settings,
        prefs: &crate::names::Prefs,
        point: &mut Point,
        straddles: &mut Vec<&'static str>,
        towns: [Option<[f64; 2]>; 3],
        land: bool,
    ) -> Result<label::Composed, Error> {
        let on_land = land && point.basis.land;
        let leads = leading(point).sublocality_leads;
        let ends = |t: Option<[f64; 2]>| t.map_or(vec![None], |[lo, hi]| vec![Some(lo), Some(hi)]);
        let smaller = towns[2].filter(|_| leads); // no label reads another one's distance
        let mut labels = Vec::with_capacity(8);
        for city in ends(towns[0]) {
            for locality in ends(towns[1]) {
                for sublocality in ends(smaller) {
                    point.matches = [(CITY, city), (LOCALITY, locality), (SUBLOCALITY, sublocality)]
                        .into_iter()
                        .filter_map(|(k, km)| km.map(|km| (k, Relation::Near, Some(km))))
                        .collect();
                    labels.push(self.area_label(s, prefs, point, on_land, land)?);
                }
            }
        }
        point.matches.clear();
        if labels.windows(2).all(|w| w[0] == w[1]) {
            return Ok(labels.swap_remove(0));
        }
        for f in ["city", "locality", "sublocality"] {
            if f == "sublocality" && !leads {
                continue;
            }
            clear(point, f);
            if !straddles.contains(&f) {
                straddles.push(f);
            }
        }
        straddles.sort_by_key(|f| FIELDS.iter().position(|g| g == f));
        self.area_label(s, prefs, point, on_land, land)
    }

    /// The label of an area's answer: the water it is on, when that is uniform (a lake is inside a
    /// country, so this comes first, as it does for a point); else on land (or where that
    /// straddles) composed of its uniform fields, and at sea "Offshore".
    fn area_label(
        &self,
        s: &Settings,
        prefs: &crate::names::Prefs,
        p: &Point,
        land: bool,
        decided: bool,
    ) -> Result<label::Composed, Error> {
        let views = self.admin.worldviews.as_ref().map(|w| &w.tables);
        let mut facts = Facts::new(
            &self.catalog,
            &self.tables,
            self.admin.countries,
            &self.country_names,
            &self.areas,
        )
        .with_views(views)
        .with_names(&self.names, prefs);
        facts.set_at(self.point_at(p));
        if let Some(w) = &p.water {
            if matches!(w.relation, Relation::On | Relation::Over) {
                return facts.on_water_label(label::OnWater::On, w.place);
            }
        }
        if land || !decided {
            return self.compose(&mut facts, &s.label, p);
        }
        Ok(label::Composed::text(crate::consts::OFFSHORE_LABEL.to_string()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn boxes() {
        let a = Area::rect(10.0, 20.0, 11.0, 21.0).unwrap();
        assert_eq!(a.parts.len(), 1);
        assert_eq!(
            a.parts[0].bbox,
            [100_000_000, 200_000_000, 110_000_000, 210_000_000]
        );
        assert_eq!(a.parts[0].at, (10.5, 20.5));
        let across = Area::rect(-1.0, 179.0, 1.0, -179.0).unwrap();
        assert_eq!(across.parts.len(), 2);
        assert_eq!(across.parts[0].bbox[3], EAST_E7);
        assert_eq!(across.parts[1].bbox[1], WEST_E7);
        let to_180 = Area::rect(0.0, 170.0, 1.0, 180.0).unwrap();
        assert_eq!(to_180.parts[0].bbox[3], EAST_E7);
        let pole = Area::rect(89.0, -180.0, 90.0, 180.0).unwrap();
        assert_eq!(pole.parts.len(), 1);
        assert!(Area::rect(1.0, 0.0, 0.0, 1.0).is_err());
        assert!(Area::rect(0.0, 0.0, 91.0, 1.0).is_err());
        assert!(Area::rect(0.0, f64::NAN, 1.0, 1.0).is_err());
    }

    #[test]
    fn polygons() {
        let ring = vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)];
        let a = Area::polygons(&[vec![ring.clone()]]).unwrap();
        assert_eq!(a.parts.len(), 1);
        assert!(!a.parts[0].boxed);
        assert!(Area::polygons(&[vec![ring.clone()], vec![ring]]).is_ok());
        assert!(Area::polygons(&[]).is_err());
        assert!(Area::polygons(&[vec![vec![(0.0, 0.0), (200.0, 0.0), (0.0, 1.0)]]]).is_err());
    }

    #[test]
    fn spreads_hold_the_region() {
        let r = Region::rect([0, 0, 10_000_000, 10_000_000]);
        let d = spread(&r);
        for (y, x) in [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)] {
            assert!(placewise_pack::sphere::haversine_km(r.at.0, r.at.1, y, x) <= d);
        }
    }

    #[test]
    fn effects_change_their_fields_in_their_extent() {
        let city = FIELDS.iter().position(|&f| f == "city").unwrap();
        let here = Area::rect(0.0, 0.0, 1.0, 1.0).unwrap();
        let there = Area::rect(2.0, 2.0, 3.0, 3.0).unwrap();
        let one = |extent: &Area| Effect::new(Some(&["city".into()]), Some(extent.clone())).unwrap();
        assert!(one(&here).changes(city, &here) && !one(&here).changes(city + 1, &here));
        assert!(!one(&there).changes(city, &here));
        let all = Effect::new(None, None).unwrap();
        assert!((0..FIELDS.len()).all(|k| all.changes(k, &here)));
        assert!(!Effect::new(Some(&[]), None).unwrap().changes(city, &here));
        assert!(Effect::new(Some(&["label".into()]), None).is_err());
    }

    #[test]
    fn needs_are_stage_masks() {
        let b = Basis::default();
        assert_eq!(needs("country", b), bit(stage::COUNTRY));
        assert_eq!(needs("near", b) & bit(stage::PARKS_NEAR), bit(stage::PARKS_NEAR));
        let named = Basis {
            land: true,
            answered: true,
            zone: true,
            ..b
        };
        assert_eq!(needs("city", named) & bit(stage::SUBLOCALITY), 0);
        assert_ne!(needs("sublocality", named) & bit(stage::SUBLOCALITY), 0);
        let reads = |f, b, k: usize| needs(f, b) & bit(k) != 0;
        let (zip, scored) = (
            Basis {
                by_zip: true,
                ..named
            },
            Basis {
                scored: true,
                ..named
            },
        );
        for f in ["city", "regions", "near"] {
            assert!(!reads(f, named, stage::UNITS) && reads(f, zip, stage::UNITS));
        }
        assert!(!reads("city", named, stage::CITIES) && reads("city", scored, stage::CITIES));
        assert!(!reads("admin2", named, stage::UNITS) && reads("admin2", named, stage::DISTRICTS));
        // a municipal unit's town depends on neither the score nor the outlines it beat
        let unit = Basis { land: true, ..b };
        let world = Basis { scored: true, ..unit };
        for f in ["city", "locality"] {
            assert!(reads(f, unit, stage::MUNICIPAL) && reads(f, world, stage::MUNICIPAL));
            assert!(!reads(f, unit, stage::TOWNS) && reads(f, world, stage::TOWNS));
        }
        assert!(!reads("admin2", unit, stage::MUNICIPAL));
        // the smaller place in it is the score's or the nearest; without such packs, none
        let packs = Basis { units: true, ..unit };
        assert!(
            reads("sublocality", packs, stage::SUBLOCALITY) && reads("sublocality", packs, stage::CITIES)
        );
        assert_eq!(needs("sublocality", unit), needs("borough", unit));
        // a town of its own inside the unit answers where the score names it
        let own = Basis {
            own_towns: true,
            ..packs
        };
        assert!(reads("city", own, stage::CITIES) && reads("sublocality", own, stage::CITIES));
        for f in FIELDS {
            assert_ne!(needs(f, b), 0);
        }
    }
}
