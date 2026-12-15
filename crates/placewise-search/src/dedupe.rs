//! One real place found several times (the world pack's GeoNames Toronto, the Canada pack's census
//! subdivision, division and metro area of the same name; a park as an outline and as a point)
//! becomes one answer: the best-shaped candidate, with the others as its alternates.
//!
//! Two candidates are the same place when they share a name (the key they matched or their own
//! name), their kinds can describe one place (both settlements of some kind, else the same kind),
//! and they overlap: one's point lies inside the other's outline (a park's point within
//! DEDUPE_PARK_KM of its outline's box: Wikidata's park coordinates are rough), or both are points
//! within DEDUPE_POINT_KM of each other. Rows of one feature stored in parts ("pad-us:x",
//! "pad-us:x#2") always merge.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::sphere::{MEAN_RADIUS_KM, haversine_km};
use placewise_pack::{Container, Error};

use crate::consts::{DEDUPE_PARK_KM, DEDUPE_POINT_KM, DEFAULT_PACK, PARK, family, settlement};
use crate::index::{Cand, PackIndex};

/// What merging needs of a candidate.
#[derive(Debug, Clone)]
pub struct Item {
    pub keys: BTreeSet<String>,
    pub kind: u8,
    pub lat: f64,
    pub lon: f64,
    pub polygon: bool,
    /// a country pack's outline (finer than the world pack's)
    pub detailed: bool,
    pub id: String,
}

impl Item {
    fn preference(&self) -> (u8, bool, bool) {
        (settlement(self.kind).unwrap_or(0), self.polygon, self.detailed)
    }

    /// The id without a part suffix ("pad-us:x#2" -> "pad-us:x"), None without an id.
    fn stem(&self) -> Option<&str> {
        (!self.id.is_empty()).then(|| self.id.split('#').next().unwrap_or(""))
    }

    fn related(&self, other: &Item) -> bool {
        family(self.kind) == family(other.kind) && !self.keys.is_disjoint(&other.keys)
    }
}

/// Whether a point lies in a (south, west, north, east) box (west > east: across 180°).
pub fn in_box([s, w, n, e]: [f64; 4], lat: f64, lon: f64) -> bool {
    s <= lat
        && lat <= n
        && if w <= e {
            w <= lon && lon <= e
        } else {
            lon >= w || lon <= e
        }
}

/// A park outline's box widened by DEDUPE_PARK_KM (longitude degrees shrink with latitude).
pub fn park_box([s, w, n, e]: [f64; 4]) -> [f64; 4] {
    let dlat = (DEDUPE_PARK_KM / MEAN_RADIUS_KM).to_degrees();
    let dlon = dlat / libm::cos(s.abs().max(n.abs()).to_radians()).max(0.01);
    [s - dlat, w - dlon, n + dlat, e + dlon]
}

/// Groups of candidate positions in `order` (best first), each group's representative first:
/// the best-shaped (a settlement kind's preference, then an outline over a point, then a
/// country pack's outline), ties to the better score.
pub fn merge(
    order: &[usize],
    items: &BTreeMap<usize, Item>,
    contains: impl Fn(usize, f64, f64) -> bool,
) -> Vec<Vec<usize>> {
    let mut groups: Vec<Vec<usize>> = Vec::new();
    for &i in order {
        match groups
            .iter_mut()
            .find(|g| g.iter().any(|&j| same(i, j, items, &contains)))
        {
            Some(g) => g.push(i),
            None => groups.push(vec![i]),
        }
    }
    groups
        .into_iter()
        .map(|g| {
            let mut best = 0;
            for k in 1..g.len() {
                if items[&g[k]].preference() > items[&g[best]].preference() {
                    best = k;
                }
            }
            let mut out = vec![g[best]];
            out.extend(g.iter().enumerate().filter(|&(k, _)| k != best).map(|(_, &m)| m));
            out
        })
        .collect()
}

fn same(
    i: usize,
    j: usize,
    items: &BTreeMap<usize, Item>,
    contains: &impl Fn(usize, f64, f64) -> bool,
) -> bool {
    let (a, b) = (&items[&i], &items[&j]);
    if !a.related(b) {
        return false;
    }
    if let (Some(x), Some(y)) = (a.stem(), b.stem()) {
        if x == y {
            return true;
        }
    }
    if b.polygon && contains(j, a.lat, a.lon) {
        return true;
    }
    if a.polygon && contains(i, b.lat, b.lon) {
        return true;
    }
    if a.polygon || b.polygon {
        return false;
    }
    let km = haversine_km(a.lat, a.lon, b.lat, b.lon);
    km.is_finite() && km <= DEDUPE_POINT_KM
}

/// The candidates `order` lists (best first) merged into groups of one place each.
pub fn groups<C: Container>(
    indexes: &[&PackIndex<'_, C>],
    pool: &[Cand],
    order: &[usize],
) -> Result<Vec<Vec<usize>>, Error> {
    let index_of = |c: &Cand| indexes.iter().find(|x| x.pos == c.pack).copied();
    let mut items = BTreeMap::new();
    for &i in order {
        let c = &pool[i];
        let Some(index) = index_of(c) else { continue };
        let layer = index.layer(c.layer)?;
        let row = c.row as usize;
        let name = layer.string("name", row)?;
        let polygon = index.is_polygon(c.layer);
        let keys = BTreeSet::from([index.key(c.entry), index.form().city_key(&name)]);
        items.insert(
            i,
            Item {
                keys,
                kind: c.kind,
                lat: c.lat,
                lon: c.lon,
                polygon,
                detailed: polygon && index.pack().manifest().name != DEFAULT_PACK,
                id: layer.id(row)?,
            },
        );
    }
    let inside = inside_pairs(indexes, pool, order, &items)?;
    let key = |i: usize, lat: f64, lon: f64| (i, lat.to_bits(), lon.to_bits());
    Ok(merge(order, &items, |i, lat, lon| {
        inside.contains(&key(i, lat, lon))
    }))
}

/// {(i, lat, lon)}: candidate i's outline holds that point of another candidate it could merge
/// with (for a park, the point is within DEDUPE_PARK_KM of the outline's box); one containment
/// call per layer.
fn inside_pairs<C: Container>(
    indexes: &[&PackIndex<'_, C>],
    pool: &[Cand],
    order: &[usize],
    items: &BTreeMap<usize, Item>,
) -> Result<BTreeSet<(usize, u64, u64)>, Error> {
    // (pack, layer) -> (rows, lats, lons, owners)
    type Asks = (Vec<i64>, Vec<f64>, Vec<f64>, Vec<usize>);
    let mut asks: BTreeMap<(u32, u16), Asks> = BTreeMap::new();
    let mut found = BTreeSet::new();
    for &i in order {
        let Some(a) = items.get(&i) else { continue };
        if !a.polygon {
            continue;
        }
        let c = &pool[i];
        let Some(index) = indexes.iter().find(|x| x.pos == c.pack) else {
            continue;
        };
        let layer = index.pack().polygon_layer(&index.layers()[c.layer as usize])?;
        let b = layer.bbox(c.row as usize).map(|v| f64::from(v) / 1e7);
        let park = (a.kind == PARK).then(|| park_box(b));
        for &j in order {
            let Some(o) = items.get(&j) else { continue };
            if j == i || !a.related(o) {
                continue;
            }
            if park.is_some_and(|p| !o.polygon && in_box(p, o.lat, o.lon)) {
                found.insert((i, o.lat.to_bits(), o.lon.to_bits()));
            } else if in_box(b, o.lat, o.lon) {
                let ask = asks.entry((c.pack, c.layer)).or_default();
                ask.0.push(c.row);
                ask.1.push(o.lat);
                ask.2.push(o.lon);
                ask.3.push(i);
            }
        }
    }
    for ((pack, layer), (rows, lats, lons, owners)) in asks {
        let Some(index) = indexes.iter().find(|x| x.pos == pack) else {
            continue;
        };
        let polygons = index.pack().polygon_layer(&index.layers()[layer as usize])?;
        let hit = polygons.contains(&lats, &lons, &rows)?;
        for (k, h) in hit.into_iter().enumerate() {
            if h {
                found.insert((owners[k], lats[k].to_bits(), lons[k].to_bits()));
            }
        }
    }
    Ok(found)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::consts::{PLACE_KINDS, kind as k};

    fn item(keys: &[&str], kind: &str, lat: f64, lon: f64, polygon: bool, detailed: bool, id: &str) -> Item {
        let _ = PLACE_KINDS;
        Item {
            keys: keys.iter().map(|s| s.to_string()).collect(),
            kind: k(kind),
            lat,
            lon,
            polygon,
            detailed,
            id: id.to_string(),
        }
    }

    fn items(list: Vec<Item>) -> BTreeMap<usize, Item> {
        list.into_iter().enumerate().collect()
    }

    /// Candidate i's synthetic outline holds the point.
    fn boxes(i: usize, lat: f64, lon: f64) -> bool {
        let b = match i {
            1 => [0.0, 0.0, 1.0, 1.0],
            2 => [-1.0, -1.0, 2.0, 2.0],
            _ => return false,
        };
        in_box(b, lat, lon)
    }

    #[test]
    fn a_city_point_outline_and_metro_merge_under_the_outline() {
        let it = items(vec![
            item(&["alpha"], "locality", 0.5, 0.5, false, false, ""),
            item(&["alpha"], "locality", 0.4, 0.4, true, true, ""),
            item(&["alpha"], "region", 0.3, 0.3, true, true, ""),
        ]);
        assert_eq!(merge(&[0, 1, 2], &it, boxes), [vec![1, 0, 2]]);
    }

    #[test]
    fn different_places_stay_apart() {
        let state_city = items(vec![
            item(&["alpha"], "admin1", 0.5, 0.5, true, false, ""),
            item(&["alpha"], "locality", 0.5, 0.5, false, false, ""),
        ]);
        assert_eq!(merge(&[0, 1], &state_city, |_, _, _| true), [vec![0], vec![1]]);
        let far = items(vec![
            item(&["beta"], "locality", 0.0, 0.0, false, false, ""),
            item(&["beta"], "locality", 10.0, 10.0, false, false, ""),
        ]);
        assert_eq!(merge(&[0, 1], &far, boxes), [vec![0], vec![1]]);
        let names = items(vec![
            item(&["alpha"], "locality", 0.5, 0.5, false, false, ""),
            item(&["gamma"], "locality", 0.5, 0.5, false, false, ""),
        ]);
        assert_eq!(merge(&[0, 1], &names, boxes), [vec![0], vec![1]]);
        let outside = items(vec![
            item(&["alpha"], "park", 0.5, 0.5, true, false, ""),
            item(&["alpha"], "park", 5.0, 5.0, false, false, ""),
        ]);
        assert_eq!(
            merge(&[0, 1], &outside, |_, lat, lon| boxes(1, lat, lon)),
            [vec![0], vec![1]]
        );
    }

    #[test]
    fn close_points_merge_and_groups_keep_score_order() {
        let close = items(vec![
            item(&["beta"], "park", 0.0, 0.0, false, false, ""),
            item(&["beta"], "park", 0.05, 0.05, false, false, ""),
        ]);
        assert_eq!(merge(&[0, 1], &close, boxes), [vec![0, 1]]);
        let order = items(vec![
            item(&["a"], "locality", 0.0, 0.0, false, false, ""),
            item(&["b"], "locality", 0.0, 0.0, false, false, ""),
            item(&["a"], "locality", 0.0, 0.01, false, false, ""),
        ]);
        assert_eq!(merge(&[1, 0, 2], &order, boxes), [vec![1], vec![0, 2]]);
    }

    #[test]
    fn preference_and_parts() {
        let p = |kind, polygon, detailed| item(&[], kind, 0.0, 0.0, polygon, detailed, "").preference();
        assert!(p("locality", false, false) > p("region", true, true));
        assert!(p("park", true, false) > p("park", false, false));
        assert!(p("admin1", true, true) > p("admin1", true, false));
        // one park stored as two rows, side by side, neither inside the other
        let parts = items(vec![
            item(&["park"], "park", 0.5, 0.5, true, false, "pad-us:x"),
            item(&["park"], "park", 5.0, 5.0, true, false, "pad-us:x#2"),
            item(&["park"], "park", 9.0, 9.0, true, false, "pad-us:y"),
        ]);
        assert_eq!(merge(&[0, 1, 2], &parts, |_, _, _| false), [vec![0, 1], vec![2]]);
    }

    #[test]
    fn park_boxes_widen() {
        let [s, w, n, e] = park_box([0.0, 0.0, 1.0, 1.0]);
        assert!(s < 0.0 && w < 0.0 && n > 1.0 && e > 1.0);
        assert!(
            in_box([0.0, 170.0, 1.0, -170.0], 0.5, 179.0) && !in_box([0.0, 170.0, 1.0, -170.0], 0.5, 0.0)
        );
    }
}
