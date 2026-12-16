//! Which rules can change an answer (`placewise.overrides._index`): an index over the rules, so
//! applying runs only those. A rule is skipped only when it certainly does nothing:
//!
//! - areas (circles, boxes, GeoJSON polygons, an add rule's radius) become latitude/longitude boxes
//!   on a grid; a point looks up its cell. A box across the antimeridian is split; a circle too
//!   close to a pole, an area too big for the grid, or GeoJSON that can't be read runs always;
//! - ids (rename, hide, a city rule's locality, a place area, region ids and `id` members) run when
//!   the answer mentions the id, or once an earlier rule that may add a place with it has run;
//! - country areas run for answers in that country; region members by code when a place in the
//!   answer's admin chain has that code.

use std::collections::{BTreeMap, BTreeSet};

use serde_json::Value;

use super::area::Area;
use super::rules::Rule;
use super::state::{LIST_FIELDS, NEARBY_FIELDS, PLACE_FIELDS, synthetic_id};

/// Grid cell size in degrees, about 11 km of latitude.
pub const CELL_DEG: f64 = 0.1;
/// An area covering more cells than this runs for every answer.
pub const MAX_CELLS: i64 = 1 << 14;
const MARGIN: f64 = 1.001;
const EPSILON_DEG: f64 = 1e-9;

type Boxes = Vec<[f64; 4]>;

fn cell(lat: f64, lon: f64) -> (i64, i64) {
    (
        ((lat + 90.0) / CELL_DEG).floor() as i64,
        ((lon + 180.0) / CELL_DEG).floor() as i64,
    )
}

/// Boxes holding every point within `km` (haversine) of (lat, lon); None for "anywhere".
pub fn circle_boxes(lat: f64, lon: f64, km: f64) -> Option<Boxes> {
    let theta = km * MARGIN / placewise_pack::sphere::MEAN_RADIUS_KM;
    let dlat = theta.to_degrees() + EPSILON_DEG;
    let poleward = (lat.abs() + dlat).min(90.0).to_radians();
    if libm::cos(poleward) <= 0.0 {
        return None;
    }
    let ratio = libm::sin(theta / 2.0) / libm::cos(poleward);
    if ratio >= 1.0 {
        return None;
    }
    let dlon = (2.0 * libm::asin(ratio)).to_degrees() + EPSILON_DEG;
    if dlon >= 180.0 {
        return None;
    }
    Some(lon_boxes(lat - dlat, lon - dlon, lat + dlat, lon + dlon))
}

fn lon_boxes(south: f64, west: f64, north: f64, east: f64) -> Boxes {
    let (south, north) = (south.max(-90.0), north.min(90.0));
    if west < -180.0 {
        return vec![[south, west + 360.0, north, 180.0], [south, -180.0, north, east]];
    }
    if east > 180.0 {
        return vec![[south, west, north, 180.0], [south, -180.0, north, east - 360.0]];
    }
    vec![[south, west, north, east]]
}

/// Ids of places a rule may put into an answer.
pub fn introduced_ids(rule: &Rule, origin: Option<&str>) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    match rule {
        Rule::Add { id, name, .. } => {
            out.insert(id.clone().unwrap_or_else(|| synthetic_id(origin, name, None)));
        }
        Rule::Label { fields, .. } => {
            for (k, v) in fields.iter().filter(|(k, _)| k != "label") {
                out.insert(synthetic_id(origin, v, Some(k)));
            }
        }
        Rule::City { city, .. } => {
            out.insert(synthetic_id(origin, city, None));
        }
        Rule::Region {
            id, remove: false, ..
        } => {
            out.insert(id.clone());
        }
        _ => {}
    }
    out
}

/// What the index needs of an answer: every id it mentions, the codes of its admin chain, and
/// its country code.
#[derive(Debug, Default)]
pub struct Mentioned {
    pub ids: BTreeSet<String>,
    pub codes: BTreeSet<(String, String)>,
    /// Every admin chain code is text (else region code members can't be skipped).
    pub all_codes: bool,
    pub cc: Option<String>,
}

impl Mentioned {
    /// From an answer in `Result.to_dict()` form.
    pub fn of(result: &Value) -> Self {
        let mut m = Mentioned {
            all_codes: true,
            ..Default::default()
        };
        let id = |p: &Value| p.get("id").and_then(Value::as_str).map(str::to_string);
        for name in PLACE_FIELDS {
            let Some(p) = result.get(name).filter(|p| p.is_object()) else {
                continue;
            };
            m.ids.extend(id(p));
            for (k, v) in p.get("codes").and_then(Value::as_object).into_iter().flatten() {
                match v.as_str() {
                    Some(s) => {
                        m.codes.insert((k.clone(), s.to_string()));
                    }
                    None => m.all_codes = false,
                }
            }
        }
        for name in LIST_FIELDS {
            m.ids.extend(
                result
                    .get(name)
                    .and_then(Value::as_array)
                    .into_iter()
                    .flatten()
                    .filter_map(id),
            );
        }
        for n in result.get("near").and_then(Value::as_array).into_iter().flatten() {
            m.ids.extend(n.get("place").and_then(id));
        }
        for name in NEARBY_FIELDS {
            if let Some(p) = result.get(name).and_then(|n| n.get("place")) {
                m.ids.extend(id(p));
            }
        }
        m.cc = result
            .get("country")
            .and_then(|c| c.get("codes"))
            .and_then(|c| c.get("iso2"))
            .and_then(Value::as_str)
            .map(str::to_string);
        m
    }
}

/// The index over a rule list.
#[derive(Debug, Default)]
pub struct RuleIndex {
    always: BTreeSet<usize>,
    grid: BTreeMap<(i64, i64), BTreeSet<usize>>,
    by_id: BTreeMap<String, BTreeSet<usize>>,
    by_country: BTreeMap<String, BTreeSet<usize>>,
    by_code: BTreeMap<(String, String), BTreeSet<usize>>,
    everything: Vec<usize>,
    /// For each rule, the later rules waiting on an id it may add.
    pub followers: Vec<Vec<usize>>,
}

/// A GeoJSON area's boxes, by the rule's position and the path; None for polygons that can't be
/// read (the rule then runs for every answer, and fails where it reads them).
pub type GeoBoxes<'a> = &'a dyn Fn(usize, &str) -> Option<Boxes>;

impl RuleIndex {
    /// The index over `rules` ((rule, origin) in apply order); `handled(rule)`: the rules apply
    /// runs as handlers (the others never change an answer there).
    pub fn new(rules: &[(&Rule, Option<&str>)], handled: impl Fn(&Rule) -> bool, geo: GeoBoxes<'_>) -> Self {
        let mut ix = RuleIndex {
            followers: vec![Vec::new(); rules.len()],
            ..Default::default()
        };
        ix.everything = (0..rules.len()).filter(|&i| handled(rules[i].0)).collect();
        for &i in &ix.everything.clone() {
            ix.add(i, rules[i].0, geo);
        }
        for &i in &ix.everything {
            let mut later = BTreeSet::new();
            for pid in introduced_ids(rules[i].0, rules[i].1) {
                later.extend(ix.by_id.get(&pid).into_iter().flatten().filter(|&&k| k > i));
            }
            ix.followers[i] = later.into_iter().collect();
        }
        ix
    }

    fn on_id(&mut self, i: usize, pid: &str) {
        self.by_id.entry(pid.to_string()).or_default().insert(i);
    }

    fn on_boxes(&mut self, i: usize, boxes: &[[f64; 4]]) {
        let mut cells = BTreeSet::new();
        for &[s, w, n, e] in boxes {
            let ((r0, c0), (r1, c1)) = (cell(s, w), cell(n, e));
            if (r1 - r0 + 1) * (c1 - c0 + 1) + cells.len() as i64 > MAX_CELLS {
                self.always.insert(i);
                return;
            }
            for r in r0..=r1 {
                for c in c0..=c1 {
                    cells.insert((r, c));
                }
            }
        }
        for c in cells {
            self.grid.entry(c).or_default().insert(i);
        }
    }

    fn on_area(&mut self, i: usize, area: &Area, geo: GeoBoxes<'_>) {
        let boxes = match area {
            Area::Country(c) => {
                self.by_country.entry(c.clone()).or_default().insert(i);
                return;
            }
            Area::Place(p) => return self.on_id(i, p),
            Area::Circle { lat, lon, km } => circle_boxes(*lat, *lon, *km),
            Area::BBox([s, w, n, e]) if w <= e => Some(vec![[*s, *w, *n, *e]]),
            Area::BBox([s, w, n, e]) => Some(vec![[*s, *w, *n, 180.0], [*s, -180.0, *n, *e]]),
            Area::GeoJson(path) => geo(i, path),
        };
        match boxes {
            Some(b) => self.on_boxes(i, &b),
            None => {
                self.always.insert(i);
            }
        }
    }

    fn add(&mut self, i: usize, rule: &Rule, geo: GeoBoxes<'_>) {
        match rule {
            Rule::Rename { id, .. } | Rule::Hide { id } => self.on_id(i, id),
            Rule::Label { within, .. } => self.on_area(i, within, geo),
            Rule::City { within: Some(a), .. } => self.on_area(i, a, geo),
            Rule::City { locality, .. } => self.on_id(i, locality.as_deref().unwrap_or_default()),
            Rule::Add { within: Some(a), .. } => self.on_area(i, a, geo),
            Rule::Add {
                point: (lat, lon),
                radius_m,
                ..
            } => match circle_boxes(*lat, *lon, radius_m / 1000.0) {
                Some(b) => self.on_boxes(i, &b),
                None => {
                    self.always.insert(i);
                }
            },
            Rule::Region {
                id,
                remove,
                members,
                polygon,
                ..
            } => {
                self.on_id(i, id);
                if *remove {
                    return;
                }
                for (key, codes) in members {
                    for code in codes {
                        match code.as_str() {
                            Some(c) if key == "id" => self.on_id(i, c),
                            Some(c) => {
                                self.by_code
                                    .entry((key.clone(), c.to_string()))
                                    .or_default()
                                    .insert(i);
                            }
                            None => {
                                self.always.insert(i);
                            }
                        }
                    }
                }
                if let Some(p) = polygon {
                    self.on_area(i, &Area::GeoJson(p.clone()), geo);
                }
            }
            _ => {
                self.always.insert(i);
            }
        }
    }

    /// Every rule apply runs, in order.
    pub fn everything(&self) -> &[usize] {
        &self.everything
    }

    /// The rules that may change an answer at (lat, lon), in rule order.
    pub fn candidates(&self, m: &Mentioned, lat: f64, lon: f64) -> Vec<usize> {
        if !((-90.0..=90.0).contains(&lat) && (-180.0..=180.0).contains(&lon)) {
            return self.everything.clone();
        }
        let mut found = self.always.clone();
        if let Some(hit) = self.grid.get(&cell(lat, lon)) {
            found.extend(hit);
        }
        for pid in &m.ids {
            found.extend(self.by_id.get(pid).into_iter().flatten());
        }
        if !self.by_code.is_empty() {
            if !m.all_codes {
                found.extend(self.by_code.values().flatten());
            }
            for pair in &m.codes {
                found.extend(self.by_code.get(pair).into_iter().flatten());
            }
        }
        if let Some(hit) =
            m.cc.as_ref()
                .and_then(|cc| self.by_country.get(&cc.to_uppercase()))
        {
            found.extend(hit);
        }
        found.into_iter().collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn circles_wrap_and_poles_run_always() {
        let b = circle_boxes(0.0, 179.99, 20.0).unwrap();
        assert_eq!(b.len(), 2);
        assert!(circle_boxes(89.99, 0.0, 5.0).is_none());
        assert_eq!(circle_boxes(43.6, -79.4, 1.0).unwrap().len(), 1);
    }
}
