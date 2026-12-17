//! Time zones from the zones the packs give their admin units (docs/naming.md "Time zones").
//!
//! For every point with a country (on land or within the territorial sea), in this order:
//!
//! 1. worldview: where the worldview reports the point in another country than the one
//!    administering it, and that country has one zone, that zone (rule "worldview");
//! 2. country packs, on ground whose data agrees, in that pack's country: a shape of its
//!    `timezones` layer containing the point, else the `tz` of the finest unit the naming rules
//!    found it inside; a point inside none, the first coarser unit containing it with a zone;
//! 3. the world pack: the point's own unit through the admin answer (a shape of its country
//!    containing it, else its admin-1 unit's zone, else its country's; rule "polygon", or
//!    "offshore" for a country within the territorial sea).
//!
//! A unit whose zone lists several is split along a line the packs don't draw: the nearest
//! GeoNames city inside it whose zone is one of them decides (rule "split"), else its first zone.
//! Packs built before the zones moved onto the admin layers carry a `timezones` layer copying
//! each unit's outline; those are read as then (the legacy paths below).

use std::collections::{BTreeMap, BTreeSet};
use std::sync::{Arc, Mutex, OnceLock};

use placewise_pack::{Container, Error};

use crate::admin::{Admin, pick};
use crate::answer::{Admin as AdminAnswer, Rule, Source, Zones};
use crate::catalog::{Catalog, LayerId};
use crate::consts::{
    ADMIN1, CAN_DIVISIONS, CAN_PROVINCES, CAN_SUBDIVISIONS, CITIES, COUNTRIES, TIMEZONES, TZ_FIELD, TZ_NONE,
    TZ_SEARCH_KM, TZ_SEPARATOR, USA_COUNTIES, USA_STATES,
};
use crate::index::RowIndex;

/// The country packs whose naming rules run (only with the world cities beside them).
#[derive(Clone, Copy, Debug, Default)]
pub struct NamingPacks {
    pub usa: Option<usize>,
    pub can: Option<usize>,
    pub ind: Option<usize>,
}

impl NamingPacks {
    pub fn new<C: Container>(cat: &Catalog<C>) -> Self {
        if cat.first(CITIES).is_none() {
            return Self::default();
        }
        let find = |f: fn(&Catalog<C>, usize) -> bool| (0..cat.packs().len()).find(|&p| f(cat, p));
        Self {
            usa: find(crate::consts::is_usa_pack),
            can: find(crate::consts::is_can_pack),
            ind: find(crate::consts::is_ind_pack),
        }
    }
}

/// A country pack's rule's points and, per point, the finest unit it lies inside (-1: none, or
/// only near one): what the naming rules hand the time zones.
#[derive(Clone, Debug)]
pub struct Work {
    /// "US", "CA" or "IN"
    pub country: &'static str,
    pub pts: Vec<usize>,
    pub rows: Vec<i64>,
}

struct Units {
    country: &'static str,
    shapes: Option<LayerId>,
    /// finest first
    layers: Vec<LayerId>,
    label: Arc<str>,
}

struct ZoneColumns {
    /// the default zone per row ("": none)
    zone: Vec<Arc<str>>,
    /// for a unit split along a line no pack draws, its zones joined by TZ_SEPARATOR, else ""
    every: Vec<Arc<str>>,
}

struct WorldUnits {
    country: Vec<i64>,
    admin1: Vec<i64>,
    /// (row of the shapes layer, countries row, admin1 row or -1)
    shapes: Vec<(usize, i64, i64)>,
    /// each one-zone country's zone, else ""
    sole: Vec<Arc<str>>,
    /// the layers holding the countries', admin-1 units' and shapes' zones
    keys: [Option<LayerId>; 3],
}

pub struct Timezones {
    columns: bool,
    world_label: Option<Arc<str>>,
    /// a world pack's old `timezones` layer
    world: Option<LayerId>,
    world_shapes: Option<LayerId>,
    country_keys: Vec<(LayerId, String)>,
    geometric: Vec<LayerId>,
    units: Vec<Units>,
    world_units: OnceLock<WorldUnits>,
    zones: Mutex<BTreeMap<LayerId, Arc<ZoneColumns>>>,
    candidates: Mutex<BTreeMap<(LayerId, usize), Option<Arc<RowIndex>>>>,
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(std::sync::PoisonError::into_inner)
}

fn label_of(id: LayerId, cat: &Catalog<impl Container>) -> Arc<str> {
    Arc::from(cat.key(id))
}

impl Timezones {
    pub fn new<C: Container>(cat: &Catalog<C>, naming: &NamingPacks) -> Result<Self, Error> {
        let countries = cat.first(COUNTRIES);
        let world_pack = countries.map(|c| cat.pack_of(c));
        let columns = countries.is_some_and(|c| cat.has_field(c, TZ_FIELD));
        let world_label = match (columns, world_pack) {
            (true, Some(p)) => Some(Arc::from(format!("{}/{TIMEZONES}", cat.pack_name(p)))),
            _ => None,
        };
        let mut tz = Self {
            columns,
            world_label,
            world: None,
            world_shapes: None,
            country_keys: Vec::new(),
            geometric: Vec::new(),
            units: Vec::new(),
            world_units: OnceLock::new(),
            zones: Mutex::default(),
            candidates: Mutex::default(),
        };
        let mut shapes: BTreeMap<usize, LayerId> = BTreeMap::new();
        for p in 0..cat.packs().len() {
            let Some(key) = cat.in_pack(p, TIMEZONES) else {
                continue;
            };
            if Some(cat.pack_name(p)) == world_pack.map(|w| cat.pack_name(w)) {
                if columns {
                    tz.world_shapes = Some(key);
                } else {
                    tz.world = Some(key);
                }
                continue;
            }
            let basis: BTreeSet<String> = match cat.strs(key, "basis")? {
                Some(s) => s.iter().map(String::from).collect(),
                None => BTreeSet::new(),
            };
            let of: BTreeSet<String> = match cat.strs(key, "country")? {
                Some(s) => s.iter().map(String::from).collect(),
                None => BTreeSet::new(),
            };
            if basis.iter().all(|b| b == "shape") {
                shapes.insert(p, key);
            } else if of.len() == 1 {
                tz.country_keys
                    .push((key, of.into_iter().next().unwrap_or_default()));
            } else {
                tz.geometric.push(key);
            }
        }
        let rules: [(Option<usize>, &'static str, &str, &[&str]); 2] = [
            (naming.usa, "US", USA_COUNTIES, &[USA_STATES]),
            (
                naming.can,
                "CA",
                CAN_SUBDIVISIONS,
                &[CAN_DIVISIONS, CAN_PROVINCES],
            ),
        ];
        for (pack, country, finest, coarser) in rules {
            let Some(p) = pack else { continue };
            let Some(f) = cat.in_pack(p, finest).filter(|&f| cat.has_field(f, TZ_FIELD)) else {
                continue;
            };
            let mut layers = vec![f];
            layers.extend(
                coarser
                    .iter()
                    .filter_map(|name| cat.in_pack(p, name))
                    .filter(|&k| cat.has_field(k, TZ_FIELD)),
            );
            tz.units.push(Units {
                country,
                shapes: shapes.get(&p).copied(),
                layers,
                label: Arc::from(format!("{}/{TIMEZONES}", cat.pack_name(p))),
            });
        }
        Ok(tz)
    }

    /// Whether any pack gives zones.
    pub fn any(&self) -> bool {
        self.columns
            || self.world.is_some()
            || !self.country_keys.is_empty()
            || !self.geometric.is_empty()
            || !self.units.is_empty()
    }

    fn zones<C: Container>(&self, cat: &Catalog<C>, key: LayerId) -> Result<Arc<ZoneColumns>, Error> {
        if let Some(z) = lock(&self.zones).get(&key) {
            return Ok(z.clone());
        }
        let made = if cat.has_field(key, "zone") {
            let zone = cat.strs_or_empty(key, "zone")?;
            let every = cat.strs_or_empty(key, "zones")?;
            ZoneColumns {
                zone: shared(&zone, |s| s.to_string()),
                every: shared(&every, |s| s.to_string()),
            }
        } else {
            let tz = cat.strs_or_empty(key, TZ_FIELD)?;
            ZoneColumns {
                zone: shared(&tz, |z| {
                    if z == TZ_NONE {
                        String::new()
                    } else {
                        z.split(TZ_SEPARATOR).next().unwrap_or("").to_string()
                    }
                }),
                every: shared(&tz, |z| {
                    if z.contains(TZ_SEPARATOR) {
                        z.to_string()
                    } else {
                        String::new()
                    }
                }),
            }
        };
        let made = Arc::new(made);
        lock(&self.zones).insert(key, made.clone());
        Ok(made)
    }

    fn world_units<C: Container>(&self, cat: &Catalog<C>, admin: &Admin) -> Result<&WorldUnits, Error> {
        if let Some(w) = self.world_units.get() {
            return Ok(w);
        }
        let made = if self.columns {
            self.column_units(cat, admin)?
        } else {
            self.legacy_units(cat, admin, self.world.expect("a world timezones layer"))?
        };
        Ok(self.world_units.get_or_init(|| made))
    }

    fn column_units<C: Container>(&self, cat: &Catalog<C>, admin: &Admin) -> Result<WorldUnits, Error> {
        let c_key = cat
            .first(COUNTRIES)
            .expect("columns come with the countries layer");
        let a_key = cat.first(ADMIN1);
        let c_tz = cat.strs_or_empty(c_key, TZ_FIELD)?;
        let c_row = row_of(&*cat.strs_or_empty(c_key, "id")?);
        let admin1: Vec<i64> = match a_key {
            Some(a) => match cat.strs(a, TZ_FIELD)? {
                Some(t) => t
                    .iter()
                    .enumerate()
                    .map(|(i, z)| if z.is_empty() { -1 } else { i as i64 })
                    .collect(),
                None => Vec::new(),
            },
            None => Vec::new(),
        };
        let mut split: Vec<bool> = c_tz.iter().map(|z| z.contains(TZ_SEPARATOR)).collect();
        if !admin1.is_empty() {
            for (i, &r) in admin1.iter().enumerate() {
                let o = admin.admin1_country[i];
                if r >= 0 && o >= 0 {
                    split[o as usize] = true;
                }
            }
        }
        let mut shapes = Vec::new();
        if let Some(s) = self.world_shapes {
            let within = cat.strs_or_empty(s, "within")?;
            let country = cat.strs_or_empty(s, "country")?;
            for f in 0..cat.count(s) {
                if let Some(&ci) = c_row.get(country.get(f)) {
                    let ai = admin.admin1_row_of_id.get(within.get(f)).copied().unwrap_or(-1);
                    shapes.push((f, ci, ai));
                    split[ci as usize] = true;
                }
            }
        }
        let zones = self.zones(cat, c_key)?;
        let empty: Arc<str> = Arc::from("");
        let sole = split
            .iter()
            .enumerate()
            .map(|(i, &s)| if s { empty.clone() } else { zones.zone[i].clone() })
            .collect();
        Ok(WorldUnits {
            country: (0..c_tz.len() as i64).collect(),
            admin1,
            shapes,
            sole,
            keys: [Some(c_key), a_key, self.world_shapes],
        })
    }

    /// The world's units from a world pack's old `timezones` layer.
    fn legacy_units<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        key: LayerId,
    ) -> Result<WorldUnits, Error> {
        let c_row = match admin.countries {
            Some(c) => row_of(&*cat.strs_or_empty(c, "id")?),
            None => BTreeMap::new(),
        };
        let a_row = &admin.admin1_row_of_id;
        let mut country = vec![-1i64; c_row.len()];
        let mut admin1 = vec![-1i64; a_row.len()];
        let (mut shapes, mut split) = (Vec::new(), vec![false; c_row.len()]);
        let col = |f: &str| cat.strs_or_empty(key, f);
        let (basis, unit, within, of, every) = (
            col("basis")?,
            col("unit")?,
            col("within")?,
            col("country")?,
            col("zones")?,
        );
        for f in 0..cat.count(key) {
            let ci = c_row.get(of.get(f)).copied().unwrap_or(-1);
            match basis.get(f) {
                "country" if ci >= 0 && country[ci as usize] < 0 => country[ci as usize] = f as i64,
                "admin1" if a_row.contains_key(unit.get(f)) => admin1[a_row[unit.get(f)] as usize] = f as i64,
                "shape" if ci >= 0 => {
                    shapes.push((f, ci, a_row.get(within.get(f)).copied().unwrap_or(-1)));
                }
                _ => {}
            }
            if ci >= 0 && (basis.get(f) != "country" || !every.get(f).is_empty()) {
                split[ci as usize] = true;
            }
        }
        let zone = cat.strs_or_empty(key, "zone")?;
        let sole = country
            .iter()
            .enumerate()
            .map(|(i, &f)| {
                Arc::from(if f >= 0 && !split[i] {
                    zone.get(f as usize)
                } else {
                    ""
                })
            })
            .collect();
        Ok(WorldUnits {
            country,
            admin1,
            shapes,
            sole,
            keys: [Some(key), Some(key), Some(key)],
        })
    }

    /// The zone of each point the packs answer. `work`: the country packs' points and the finest
    /// unit each lies inside (the naming rules' boundaries).
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        a: &AdminAnswer,
        lat: &[f64],
        lon: &[f64],
        work: &[Work],
    ) -> Result<Zones, Error> {
        let n = lat.len();
        let mut out = Zones {
            zone: vec![None; n],
            source: vec![None; n],
        };
        let mut todo: Vec<bool> = a.cidx.iter().map(|&c| c >= 0).collect();
        let world = self.columns || self.world.is_some();
        let mut fill = Fill {
            tz: self,
            cat,
            lat,
            lon,
            out: &mut out,
            todo: &mut todo,
        };
        if world {
            let units = self.world_units(cat, admin)?;
            let label: Arc<str> = self
                .world_label
                .clone()
                .unwrap_or_else(|| label_of(self.world.expect("a world layer"), cat));
            for i in 0..n {
                let (v, c) = (a.view[i], a.cidx[i]);
                if fill.todo[i] && v >= 0 && v != c && !units.sole[v as usize].is_empty() {
                    fill.out.zone[i] = Some(units.sole[v as usize].clone());
                    fill.out.source[i] = Some(Source::new(&label, Rule::Worldview));
                    fill.todo[i] = false;
                }
            }
        }
        for (key, country) in &self.country_keys {
            let code = country.strip_prefix("iso:").unwrap_or(country);
            let pts: Vec<usize> = (0..n)
                .filter(|&i| fill.todo[i] && admin.undisputed(a, i) && admin.iso2_of_view(a, i) == code)
                .collect();
            if !pts.is_empty() {
                let (pl, po) = pick(lat, lon, &pts);
                let rows = cat.polygons(*key)?.query(&pl, &po, true);
                fill.fill(*key, &pts, &rows, Rule::Polygon, None)?;
            }
        }
        self.country_units(&mut fill, work)?;
        if world {
            let pts: Vec<usize> = (0..n).filter(|&i| fill.todo[i]).collect();
            for (key, sel, rows) in self.world_features(cat, admin, a, &pts, lat, lon)? {
                let label = self.world_label.clone().unwrap_or_else(|| label_of(key, cat));
                for rule in [Rule::Polygon, Rule::Offshore] {
                    let (p, r): (Vec<usize>, Vec<i64>) = sel
                        .iter()
                        .zip(&rows)
                        .filter(|(j, _)| (a.cmode[pts[**j]] == Rule::Offshore) == (rule == Rule::Offshore))
                        .map(|(&j, &r)| (pts[j], r))
                        .unzip();
                    fill.fill(key, &p, &r, rule, Some(&label))?;
                }
            }
        }
        for &key in &self.geometric {
            let pts: Vec<usize> = (0..n).filter(|&i| fill.todo[i]).collect();
            let rows = first_of_country(cat, admin, key, a, &pts, lat, lon)?;
            fill.fill(key, &pts, &rows, Rule::Polygon, None)?;
        }
        Ok(out)
    }

    fn country_units<C: Container>(&self, fill: &mut Fill<'_, C>, work: &[Work]) -> Result<(), Error> {
        for units in &self.units {
            for w in work.iter().filter(|w| w.country == units.country) {
                let (mut pts, mut rows): (Vec<usize>, Vec<i64>) = w
                    .pts
                    .iter()
                    .zip(&w.rows)
                    .filter(|(p, _)| fill.todo[**p])
                    .map(|(&p, &r)| (p, r))
                    .unzip();
                if let (Some(shapes), false) = (units.shapes, pts.is_empty()) {
                    let (pl, po) = pick(fill.lat, fill.lon, &pts);
                    let found = fill.cat.polygons(shapes)?.query(&pl, &po, true);
                    fill.fill(shapes, &pts, &found, Rule::Polygon, Some(&units.label))?;
                    (pts, rows) = pts
                        .iter()
                        .zip(&rows)
                        .zip(&found)
                        .filter(|(_, f)| **f < 0)
                        .map(|((&p, &r), _)| (p, r))
                        .unzip();
                }
                fill.fill(units.layers[0], &pts, &rows, Rule::Polygon, Some(&units.label))?;
                let mut outside: Vec<usize> = pts
                    .iter()
                    .zip(&rows)
                    .filter(|(_, r)| **r < 0)
                    .map(|(&p, _)| p)
                    .collect();
                for &key in &units.layers[1..] {
                    outside.retain(|&p| fill.todo[p]);
                    if outside.is_empty() {
                        break;
                    }
                    let (ol, oo) = pick(fill.lat, fill.lon, &outside);
                    let found = fill.cat.polygons(key)?.query(&ol, &oo, true);
                    fill.fill(key, &outside, &found, Rule::Polygon, Some(&units.label))?;
                }
            }
        }
        Ok(())
    }

    /// [(key, positions in `pts`, rows)]: each point's own world unit as the row of its zone in
    /// the layer holding it (a shape of its country containing it, else its admin-1 unit's, else
    /// its country's; -1 if none).
    #[allow(clippy::too_many_arguments, clippy::type_complexity)]
    fn world_features<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        a: &AdminAnswer,
        pts: &[usize],
        lat: &[f64],
        lon: &[f64],
    ) -> Result<Vec<(LayerId, Vec<usize>, Vec<i64>)>, Error> {
        let units = self.world_units(cat, admin)?;
        let [c_key, a_key, s_key] = units.keys;
        let m = pts.len();
        let (mut out, mut which) = (vec![-1i64; m], vec![2u8; m]);
        if let (false, Some(s)) = (units.shapes.is_empty(), s_key) {
            let layer = cat.polygons(s)?;
            for &(f, ci, ai) in &units.shapes {
                let sel: Vec<usize> = (0..m)
                    .filter(|&j| {
                        let p = pts[j];
                        out[j] < 0 && a.cidx[p] == ci && (ai < 0 || a.aidx[p] == ai)
                    })
                    .collect();
                if sel.is_empty() {
                    continue;
                }
                let sp: Vec<usize> = sel.iter().map(|&j| pts[j]).collect();
                let (sl, so) = pick(lat, lon, &sp);
                let inside = layer.contains(&sl, &so, &vec![f as i64; sel.len()])?;
                for (&j, ok) in sel.iter().zip(inside) {
                    if ok {
                        out[j] = f as i64;
                        which[j] = 0;
                    }
                }
            }
        }
        if !units.admin1.is_empty() {
            for j in 0..m {
                let (p, ai) = (pts[j], a.aidx[pts[j]]);
                if out[j] < 0 && ai >= 0 {
                    let s = ai as usize;
                    if admin.admin1_country[s] == a.cidx[p] && units.admin1[s] >= 0 {
                        out[j] = units.admin1[s];
                        which[j] = 1;
                    }
                }
            }
        }
        for j in 0..m {
            if out[j] < 0 {
                out[j] = units.country.get(a.cidx[pts[j]] as usize).copied().unwrap_or(-1);
            }
        }
        let mut groups = Vec::new();
        for (key, w) in [(s_key, 0u8), (a_key, 1), (c_key, 2)] {
            let sel: Vec<usize> = (0..m).filter(|&j| which[j] == w).collect();
            if let (Some(key), false) = (key, sel.is_empty()) {
                let rows = sel.iter().map(|&j| out[j]).collect();
                groups.push((key, sel, rows));
            }
        }
        Ok(groups)
    }

    /// The zone of the nearest city inside feature f whose zone is one of its zones, per point
    /// (None where no such city is within TZ_SEARCH_KM).
    fn split<C: Container>(
        &self,
        cat: &Catalog<C>,
        key: LayerId,
        f: usize,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<Vec<Option<Arc<str>>>, Error> {
        let index = {
            let cached = lock(&self.candidates).get(&(key, f)).cloned();
            match cached {
                Some(i) => i,
                None => {
                    let made = self.candidate_index(cat, key, f)?.map(Arc::new);
                    lock(&self.candidates).insert((key, f), made.clone());
                    made
                }
            }
        };
        let Some(index) = index else {
            return Ok(vec![None; lat.len()]);
        };
        let cities = cat
            .first(CITIES)
            .expect("a candidate index comes from the cities");
        let zones = cat.strs_or_empty(cities, "timezone")?;
        let coords = cat.coords(cities)?;
        let at = |r: usize| (coords.lat[r], coords.lon[r]);
        Ok(lat
            .iter()
            .zip(lon)
            .map(|(&y, &x)| {
                // at any distance: an area probe proves the zone itself
                let found = placewise_pack::probe::quiet(|| index.nearest(y, x, 1, Some(TZ_SEARCH_KM)));
                let found = found.first().map(|&(r, _)| r);
                placewise_pack::probe::check(&[y], &[x], |_, region, limits| {
                    let zone = found.map(|r| zones.get(r));
                    let within = |a, b, d| index.within(a, b, d);
                    crate::margins::nearest_holds(region, limits, TZ_SEARCH_KM, within, at, found, |r| {
                        Some(zones.get(r)) == zone
                    })
                });
                found.map(|r| Arc::from(zones.get(r)))
            })
            .collect())
    }

    fn candidate_index<C: Container>(
        &self,
        cat: &Catalog<C>,
        key: LayerId,
        f: usize,
    ) -> Result<Option<RowIndex>, Error> {
        let Some(cities) = cat.first(CITIES).filter(|&c| cat.has_field(c, "timezone")) else {
            return Ok(None);
        };
        let zones = cat.strs_or_empty(cities, "timezone")?;
        let every = self.zones(cat, key)?;
        let allowed: Vec<&str> = every.every[f].split(TZ_SEPARATOR).collect();
        let ok = zones.rows_where(|z| allowed.contains(&z));
        let coords = cat.coords(cities)?;
        let [south, west, north, east] = cat.bboxes(key)?[f];
        let mut rows: Vec<usize> = (0..zones.len())
            .filter(|&r| ok[r])
            .filter(|&r| {
                let (y, x) = (coords.lat[r], coords.lon[r]);
                let in_lon = if west <= east {
                    x >= west && x <= east
                } else {
                    x >= west || x <= east
                };
                y >= south && y <= north && in_lon
            })
            .collect();
        if !rows.is_empty() {
            let (rl, ro) = pick(&coords.lat, &coords.lon, &rows);
            let inside = cat
                .polygons(key)?
                .contains(&rl, &ro, &vec![f as i64; rows.len()])?;
            rows = rows
                .into_iter()
                .zip(inside)
                .filter(|(_, k)| *k)
                .map(|(r, _)| r)
                .collect();
        }
        if rows.is_empty() {
            return Ok(None);
        }
        RowIndex::new(&coords, rows).map(Some)
    }
}

/// The answer being filled, and the points still without a zone.
struct Fill<'a, C> {
    tz: &'a Timezones,
    cat: &'a Catalog<C>,
    lat: &'a [f64],
    lon: &'a [f64],
    out: &'a mut Zones,
    todo: &'a mut Vec<bool>,
}

impl<C: Container> Fill<'_, C> {
    /// Write the zones of `rows` (of layer `key`, one per point, -1: none) where they have one;
    /// the source names `label` (default: the layer itself).
    fn fill(
        &mut self,
        key: LayerId,
        pts: &[usize],
        rows: &[i64],
        rule: Rule,
        label: Option<&Arc<str>>,
    ) -> Result<(), Error> {
        let label = label.cloned().unwrap_or_else(|| label_of(key, self.cat));
        let zones = self.tz.zones(self.cat, key)?;
        let hit: Vec<(usize, usize)> = pts
            .iter()
            .zip(rows)
            .filter(|(_, r)| **r >= 0)
            .map(|(&p, &r)| (p, r as usize))
            .collect();
        let mut zone: Vec<Arc<str>> = hit.iter().map(|&(_, f)| zones.zone[f].clone()).collect();
        let mut src: Vec<Rule> = vec![rule; hit.len()];
        let split: BTreeSet<usize> = hit
            .iter()
            .map(|&(_, f)| f)
            .filter(|&f| !zones.every[f].is_empty())
            .collect();
        for f in split {
            let sel: Vec<usize> = (0..hit.len()).filter(|&j| hit[j].1 == f).collect();
            let sp: Vec<usize> = sel.iter().map(|&j| hit[j].0).collect();
            let (sl, so) = pick(self.lat, self.lon, &sp);
            for (&j, decided) in sel.iter().zip(self.tz.split(self.cat, key, f, &sl, &so)?) {
                if let Some(z) = decided {
                    zone[j] = z;
                    src[j] = Rule::Split;
                }
            }
        }
        for (j, &(p, _)) in hit.iter().enumerate() {
            if !zone[j].is_empty() {
                self.out.zone[p] = Some(zone[j].clone());
                self.out.source[p] = Some(Source::new(&label, src[j]));
                self.todo[p] = false;
            }
        }
        Ok(())
    }
}

/// Per point, the first feature of layer `key` containing it that belongs to its country (a
/// legacy layer of several countries in a pack without the countries layer).
fn first_of_country<C: Container>(
    cat: &Catalog<C>,
    admin: &Admin,
    key: LayerId,
    a: &AdminAnswer,
    pts: &[usize],
    lat: &[f64],
    lon: &[f64],
) -> Result<Vec<i64>, Error> {
    let mut out = vec![-1i64; pts.len()];
    let Some(countries) = admin.countries else {
        return Ok(out);
    };
    if pts.is_empty() {
        return Ok(out);
    }
    let (pl, po) = pick(lat, lon, pts);
    let (point, feature) = cat.polygons(key)?.query_every(&pl, &po);
    let ids = cat.strs_or_empty(countries, "id")?;
    let of = cat.strs_or_empty(key, "country")?;
    for (&q, &f) in point.iter().zip(&feature) {
        let q = q as usize;
        if out[q] < 0 && of.get(f as usize) == ids.get(a.cidx[pts[q]] as usize) {
            out[q] = f;
        }
    }
    Ok(out)
}

/// {string: last row with it}.
fn row_of(s: &crate::catalog::Strs) -> BTreeMap<String, i64> {
    s.iter()
        .enumerate()
        .map(|(i, v)| (v.to_string(), i as i64))
        .collect()
}

/// Per row, `f` of its string, each distinct string mapped once.
fn shared(s: &crate::catalog::Strs, f: impl Fn(&str) -> String) -> Vec<Arc<str>> {
    let mut made: BTreeMap<u32, Arc<str>> = BTreeMap::new();
    (0..s.len())
        .map(|r| {
            made.entry(s.code(r))
                .or_insert_with(|| Arc::from(f(s.get(r))))
                .clone()
        })
        .collect()
}
