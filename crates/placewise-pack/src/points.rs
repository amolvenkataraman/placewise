//! Exact k-nearest and radius search over points on the sphere, distances by haversine.
//!
//! The points' unit vectors sit in a k-d tree (median splits on the widest axis, leaves of up
//! to [`LEAF_POINTS`]). The straight-line (chord) distance between unit vectors grows with the
//! angle between them, so a box's chord bound prunes it once it can't hold anything nearer than
//! what was found, with a margin far above rounding. Distances themselves are always
//! [`haversine_km`] between the points as given, so the tree decides only what is measured.

use std::borrow::Cow;
use std::cmp::Ordering;

use crate::sphere::{HALF_TURN, MEAN_RADIUS_KM, Vec3, haversine_km, unit, wrap_lon};

/// Points per leaf.
pub const LEAF_POINTS: usize = 8;
/// Relative margin on chord bounds, so rounding never prunes a nearest point.
const MARGIN: f64 = 1e-9;
/// f32s per node box: lo x, y, z, then hi x, y, z, each rounded outwards from the f64 bounds of
/// the node's unit vectors, so a box only ever grows: it prunes less, never a point it holds.
pub const BOX: usize = 6;
/// u32s per node: start, end (points `start..end` in tree order), left, right (0: a leaf).
pub const LINK: usize = 4;

/// Where the points' coordinates are: degrees as given, or a pack's e7 integers (degrees are
/// `e7 / 1e7`, exactly as a point layer's coordinates are read everywhere else).
#[derive(Clone)]
enum Points<'a> {
    Degrees(Cow<'a, [f64]>, Cow<'a, [f64]>),
    E7(Cow<'a, [i32]>, Cow<'a, [i32]>),
}

impl Points<'_> {
    fn len(&self) -> usize {
        match self {
            Self::Degrees(lat, _) => lat.len(),
            Self::E7(lat, _) => lat.len(),
        }
    }

    #[inline]
    fn get(&self, i: usize) -> (f64, f64) {
        match self {
            Self::Degrees(lat, lon) => (lat[i], lon[i]),
            Self::E7(lat, lon) => (f64::from(lat[i]) / 1e7, f64::from(lon[i]) / 1e7),
        }
    }

    fn view(&self) -> Points<'_> {
        match self {
            Self::Degrees(a, b) => Points::Degrees(Cow::Borrowed(a), Cow::Borrowed(b)),
            Self::E7(a, b) => Points::E7(Cow::Borrowed(a), Cow::Borrowed(b)),
        }
    }
}

/// k-nearest and radius search over fixed points (degrees).
///
/// Built in memory ([`PointIndex::new`]), or read from a pack's prebuilt sections without copying
/// ([`PointIndex::prebuilt`]; docs/pack-format.md, "Prebuilt indexes"): the tree is the same
/// either way, so are the answers.
#[derive(Clone)]
pub struct PointIndex<'a> {
    points: Points<'a>,
    /// each point's position in the input, in tree order
    order: Cow<'a, [u32]>,
    /// each point's rank for ties at equal distances (None: its position)
    rank: Option<Cow<'a, [u32]>>,
    /// per node, [`BOX`] f32s: its points' bounding box (unit vectors)
    boxes: Cow<'a, [f32]>,
    /// per node, [`LINK`] u32s (the root is node 0, never anyone's child)
    links: Cow<'a, [u32]>,
}

/// A point found: its position in the input, and how far it is (km).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Found {
    pub index: usize,
    pub km: f64,
}

fn by_distance(a: &Found, b: &Found, rank: Option<&[u32]>) -> Ordering {
    let r = |f: &Found| rank.map_or(f.index as u64, |r| u64::from(r[f.index]));
    a.km.total_cmp(&b.km)
        .then(r(a).cmp(&r(b)))
        .then(a.index.cmp(&b.index))
}

/// The chord (squared) between two points `km` apart on the mean sphere, widened by MARGIN.
fn chord2(km: f64) -> f64 {
    if km.is_nan() || km >= HALF_TURN * MEAN_RADIUS_KM {
        return f64::INFINITY;
    }
    let c = 2.0 * libm::sin(km / MEAN_RADIUS_KM / 2.0);
    c * c * (1.0 + MARGIN) + 1e-18
}

/// A query point as the index takes it: None when it can find nothing.
pub(crate) fn query_point(lat: f64, lon: f64) -> Option<(f64, f64)> {
    if !(lat.is_finite() && lon.is_finite() && lat.abs() <= 90.0) {
        return None;
    }
    Some((
        lat,
        if (-180.0..=180.0).contains(&lon) {
            lon
        } else {
            wrap_lon(lon)
        },
    ))
}

/// The tree of a [`PointIndex`] as stored: `order` (u4, n), `boxes` (f4, m x [`BOX`]) and
/// `links` (u4, m x [`LINK`]).
pub struct Tree {
    pub order: Vec<u32>,
    pub boxes: Vec<f32>,
    pub links: Vec<u32>,
}

impl PointIndex<'static> {
    /// An index over points (lat[i], lon[i]); they must be finite, with |lat| <= 90.
    pub fn new(lat: Vec<f64>, lon: Vec<f64>) -> Result<Self, String> {
        Self::ranked(lat, lon, None)
    }

    /// An index whose ties at equal distances go to the lower `rank` (a schema-3 layer's
    /// `priority`: the rows' order before they were sorted spatially) rather than the lower
    /// position; None: the lower position.
    pub fn ranked(lat: Vec<f64>, lon: Vec<f64>, rank: Option<Vec<u32>>) -> Result<Self, String> {
        if rank.as_ref().is_some_and(|r| r.len() != lat.len()) {
            return Err("a rank per point is needed".into());
        }
        if lat.len() != lon.len() {
            return Err(format!("{} latitudes but {} longitudes", lat.len(), lon.len()));
        }
        let tree = Self::tree(&lat, &lon)?;
        Ok(Self {
            points: Points::Degrees(Cow::Owned(lat), Cow::Owned(lon)),
            order: Cow::Owned(tree.order),
            rank: rank.map(Cow::Owned),
            boxes: Cow::Owned(tree.boxes),
            links: Cow::Owned(tree.links),
        })
    }

    /// The tree [`PointIndex::ranked`] builds over these points, as a pack stores it.
    pub fn tree(lat: &[f64], lon: &[f64]) -> Result<Tree, String> {
        if lat.len() != lon.len() {
            return Err(format!("{} latitudes but {} longitudes", lat.len(), lon.len()));
        }
        if lat.len() >= u32::MAX as usize {
            return Err("too many points".into());
        }
        if let Some(i) = (0..lat.len()).find(|&i| query_point(lat[i], lon[i]).is_none()) {
            return Err(format!(
                "point {i} ({}, {}) is not a valid location",
                lat[i], lon[i]
            ));
        }
        let mut order: Vec<u32> = (0..lat.len() as u32).collect();
        let all: Vec<Vec3> = (0..lat.len()).map(|i| unit(lat[i], lon[i])).collect();
        let mut out = Tree {
            order: Vec::new(),
            boxes: Vec::new(),
            links: Vec::new(),
        };
        if !order.is_empty() {
            build(&all, &mut order, 0, &mut out);
        }
        out.order = order;
        Ok(out)
    }
}

impl<'a> PointIndex<'a> {
    /// An index over a pack's point layer from its prebuilt tree: coordinates e7 (n each), `order`
    /// (n), `boxes` (m x [`BOX`]) and `links` (m x [`LINK`]), all borrowed. The tree is checked to
    /// be one: a permutation of the points, every node's points in range and its children after
    /// it (so a search ends); an error says what is wrong.
    pub fn prebuilt(
        lat: Cow<'a, [i32]>,
        lon: Cow<'a, [i32]>,
        rank: Option<Cow<'a, [u32]>>,
        order: Cow<'a, [u32]>,
        boxes: Cow<'a, [f32]>,
        links: Cow<'a, [u32]>,
    ) -> Result<Self, String> {
        check_tree(lat.len(), &order, &boxes, &links)?;
        if lon.len() != lat.len() || rank.as_ref().is_some_and(|r| r.len() != lat.len()) {
            return Err("coordinates and ranks of different lengths".into());
        }
        Ok(Self::checked(lat, lon, rank, order, boxes, links))
    }

    /// As [`PointIndex::prebuilt`], for arrays checked already (the same arrays read again).
    pub(crate) fn checked(
        lat: Cow<'a, [i32]>,
        lon: Cow<'a, [i32]>,
        rank: Option<Cow<'a, [u32]>>,
        order: Cow<'a, [u32]>,
        boxes: Cow<'a, [f32]>,
        links: Cow<'a, [u32]>,
    ) -> Self {
        Self {
            points: Points::E7(lat, lon),
            order,
            rank,
            boxes,
            links,
        }
    }

    /// The same index, borrowing this one's arrays.
    pub fn view(&self) -> PointIndex<'_> {
        PointIndex {
            points: self.points.view(),
            order: Cow::Borrowed(&self.order),
            rank: self.rank.as_deref().map(Cow::Borrowed),
            boxes: Cow::Borrowed(&self.boxes),
            links: Cow::Borrowed(&self.links),
        }
    }

    /// The same index owning every array (copied where borrowed).
    pub fn into_owned(self) -> PointIndex<'static> {
        PointIndex {
            points: match self.points {
                Points::Degrees(a, b) => {
                    Points::Degrees(Cow::Owned(a.into_owned()), Cow::Owned(b.into_owned()))
                }
                Points::E7(a, b) => Points::E7(Cow::Owned(a.into_owned()), Cow::Owned(b.into_owned())),
            },
            order: Cow::Owned(self.order.into_owned()),
            rank: self.rank.map(|r| Cow::Owned(r.into_owned())),
            boxes: Cow::Owned(self.boxes.into_owned()),
            links: Cow::Owned(self.links.into_owned()),
        }
    }

    /// Whether every array is borrowed (none was copied to make it).
    pub fn is_borrowed(&self) -> bool {
        let points = match &self.points {
            Points::Degrees(a, b) => matches!((a, b), (Cow::Borrowed(_), Cow::Borrowed(_))),
            Points::E7(a, b) => matches!((a, b), (Cow::Borrowed(_), Cow::Borrowed(_))),
        };
        points
            && matches!(self.order, Cow::Borrowed(_))
            && matches!(self.boxes, Cow::Borrowed(_))
            && matches!(self.links, Cow::Borrowed(_))
            && !matches!(self.rank, Some(Cow::Owned(_)))
    }

    pub fn len(&self) -> usize {
        self.points.len()
    }

    pub fn is_empty(&self) -> bool {
        self.points.len() == 0
    }

    #[inline]
    fn km(&self, lat: f64, lon: f64, at: usize) -> Found {
        let index = self.order[at] as usize;
        let (plat, plon) = self.points.get(index);
        Found {
            index,
            km: haversine_km(lat, lon, plat, plon),
        }
    }

    /// The least chord² from p to node n's box.
    #[inline]
    fn box_chord2(&self, p: Vec3, n: usize) -> f64 {
        let b = &self.boxes[n * BOX..n * BOX + BOX];
        (0..3)
            .map(|i| {
                let d = (f64::from(b[i]) - p[i]).max(p[i] - f64::from(b[3 + i])).max(0.0);
                d * d
            })
            .sum()
    }

    /// Visit the leaves whose boxes come within chord² `limit()` of p, nearer first.
    fn search(&self, p: Vec3, limit: &dyn Fn() -> f64, leaf: &mut dyn FnMut(usize, usize)) {
        if self.links.is_empty() {
            return;
        }
        let mut stack = vec![(self.box_chord2(p, 0), 0u32)];
        while let Some((bound, n)) = stack.pop() {
            if bound > limit() {
                continue;
            }
            let node = &self.links[n as usize * LINK..n as usize * LINK + LINK];
            let (l, r) = (node[2], node[3]);
            if l == 0 {
                leaf(node[0] as usize, node[1] as usize);
                continue;
            }
            let (bl, br) = (self.box_chord2(p, l as usize), self.box_chord2(p, r as usize));
            // the nearer child is popped first
            if bl <= br {
                stack.push((br, r));
                stack.push((bl, l));
            } else {
                stack.push((bl, l));
                stack.push((br, r));
            }
        }
    }

    /// The k nearest points within `max_km` (None: any distance), nearest first, ties to the
    /// lower index; fewer when there are fewer. Longitudes beyond ±180 wrap; a non-finite
    /// point, or one beyond ±90, finds nothing.
    pub fn nearest(&self, lat: f64, lon: f64, k: usize, max_km: Option<f64>) -> Vec<Found> {
        if k > 0 {
            self.probe(lat, lon, max_km.unwrap_or(f64::INFINITY));
        }
        let Some((lat, lon)) = query_point(lat, lon) else {
            return Vec::new();
        };
        let cap = max_km.unwrap_or(f64::INFINITY);
        if k == 0 || cap.is_nan() || cap < 0.0 {
            return Vec::new();
        }
        let p = unit(lat, lon);
        let rank = self.rank.as_deref();
        let best = core::cell::RefCell::new(Vec::<Found>::with_capacity(k + 1));
        let limit = || {
            let best = best.borrow();
            chord2(if best.len() == k { best[k - 1].km } else { cap })
        };
        self.search(p, &limit, &mut |start, end| {
            let mut best = best.borrow_mut();
            for at in start..end {
                let found = self.km(lat, lon, at);
                if found.km.is_nan() || found.km > cap {
                    continue;
                }
                if best.len() == k && by_distance(&found, &best[k - 1], rank) != Ordering::Less {
                    continue;
                }
                let pos = best.partition_point(|b| by_distance(b, &found, rank) == Ordering::Less);
                best.insert(pos, found);
                best.truncate(k);
            }
        });
        best.into_inner()
    }

    /// Every point within `radius_km`, nearest first, ties to the lower index.
    pub fn within(&self, lat: f64, lon: f64, radius_km: f64) -> Vec<Found> {
        self.probe(lat, lon, radius_km);
        let Some((lat, lon)) = query_point(lat, lon) else {
            return Vec::new();
        };
        if radius_km.is_nan() || radius_km < 0.0 {
            return Vec::new();
        }
        let p = unit(lat, lon);
        let reach = chord2(radius_km);
        let mut out = Vec::new();
        self.search(p, &|| reach, &mut |start, end| {
            out.extend(
                (start..end)
                    .map(|at| self.km(lat, lon, at))
                    .filter(|f| f.km <= radius_km),
            );
        });
        out.sort_by(|a, b| by_distance(a, b, self.rank.as_deref()));
        out
    }
}

impl PointIndex<'_> {
    /// For an area probe ([`crate::probe`]): a search from the probed point within `km` must
    /// find nothing from any point of the area.
    fn probe(&self, lat: f64, lon: f64, km: f64) {
        crate::probe::check(&[lat], &[lon], |_, region, limits| {
            if self.is_empty() {
                return Ok(());
            }
            crate::probe::reaches(region, limits, km, |y, x, reach| {
                !self.nearest(y, x, 1, Some(reach)).is_empty()
            })
            .map_err(|why| format!("points: {why}"))
        });
    }
}

/// Check a stored tree over n points (see [`PointIndex::prebuilt`]).
fn check_tree(n: usize, order: &[u32], boxes: &[f32], links: &[u32]) -> Result<(), String> {
    if order.len() != n {
        return Err(format!("{} entries in order for {n} points", order.len()));
    }
    let mut seen = vec![false; n];
    for &i in order {
        match seen.get_mut(i as usize) {
            Some(s) if !*s => *s = true,
            _ => return Err(format!("order is not a permutation (at {i})")),
        }
    }
    if !links.len().is_multiple_of(LINK) || boxes.len() != links.len() / LINK * BOX {
        return Err(format!(
            "{} box values for {} link values",
            boxes.len(),
            links.len()
        ));
    }
    let m = links.len() / LINK;
    if (n == 0) != (m == 0) {
        return Err(format!("{m} nodes for {n} points"));
    }
    for (at, node) in links.chunks_exact(LINK).enumerate() {
        let (start, end, l, r) = (
            node[0] as usize,
            node[1] as usize,
            node[2] as usize,
            node[3] as usize,
        );
        let leaf = l == 0 && r == 0;
        let inner = l > at && r > at && l < m && r < m;
        if start > end || end > n || !(leaf || inner) {
            return Err(format!("node {at} is not a node of the tree"));
        }
    }
    Ok(())
}

/// The largest f32 at most x.
fn down(x: f64) -> f32 {
    let f = x as f32;
    if f64::from(f) > x { f.next_down() } else { f }
}

/// The smallest f32 at least x.
fn up(x: f64) -> f32 {
    let f = x as f32;
    if f64::from(f) < x { f.next_up() } else { f }
}

/// Build the subtree over `order[..]` (positions `offset..`), returning its node.
fn build(all: &[Vec3], order: &mut [u32], offset: usize, out: &mut Tree) -> u32 {
    let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
    for &i in order.iter() {
        let v = all[i as usize];
        for a in 0..3 {
            lo[a] = lo[a].min(v[a]);
            hi[a] = hi[a].max(v[a]);
        }
    }
    let at = (out.links.len() / LINK) as u32;
    out.boxes.extend(lo.map(down));
    out.boxes.extend(hi.map(up));
    out.links
        .extend_from_slice(&[offset as u32, (offset + order.len()) as u32, 0, 0]);
    if order.len() > LEAF_POINTS {
        let axis = (0..3)
            .max_by(|&a, &b| (hi[a] - lo[a]).total_cmp(&(hi[b] - lo[b])).then(b.cmp(&a)))
            .unwrap_or(0);
        let mid = order.len() / 2;
        order.select_nth_unstable_by(mid, |&x, &y| {
            all[x as usize][axis]
                .total_cmp(&all[y as usize][axis])
                .then(x.cmp(&y))
        });
        let (left, right) = order.split_at_mut(mid);
        let l = build(all, left, offset, out);
        let r = build(all, right, offset + mid, out);
        let node = at as usize * LINK;
        out.links[node + 2] = l;
        out.links[node + 3] = r;
    }
    at
}

#[cfg(test)]
mod tests {
    use super::*;

    fn brute(lat: &[f64], lon: &[f64], q: (f64, f64)) -> Vec<Found> {
        let mut all: Vec<Found> = (0..lat.len())
            .map(|i| Found {
                index: i,
                km: haversine_km(q.0, q.1, lat[i], lon[i]),
            })
            .collect();
        all.sort_by(|a, b| by_distance(a, b, None));
        all
    }

    #[test]
    fn nearest_and_within_match_measuring_everything() {
        // a pseudo-random cloud, with duplicates (ties go to the lower index)
        let mut seed = 12345u64;
        let mut next = || {
            seed = seed
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            (seed >> 11) as f64 / (1u64 << 53) as f64
        };
        let (mut lat, mut lon) = (Vec::new(), Vec::new());
        for _ in 0..2000 {
            lat.push(next() * 180.0 - 90.0);
            lon.push(next() * 360.0 - 180.0);
        }
        lat.extend_from_slice(&[10.0, 10.0, 90.0, -90.0]);
        lon.extend_from_slice(&[20.0, 20.0, 0.0, 180.0]);
        let index = PointIndex::new(lat.clone(), lon.clone()).unwrap();
        let queries = [
            (10.0, 20.0),
            (0.0, 0.0),
            (89.9, 100.0),
            (-45.0, 179.99),
            (-45.0, 540.0),
        ];
        for &q in &queries {
            let all = brute(&lat, &lon, (q.0, wrap_lon(q.1)));
            for k in [1, 3, 50] {
                assert_eq!(index.nearest(q.0, q.1, k, None), all[..k].to_vec());
            }
            let near: Vec<Found> = all.iter().copied().filter(|f| f.km <= 800.0).collect();
            assert_eq!(index.within(q.0, q.1, 800.0), near);
            assert_eq!(index.nearest(q.0, q.1, 1000, Some(800.0)), near);
        }
        assert_eq!(index.nearest(10.0, 20.0, 2, None)[1].index, 2001);
        // the same tree over e7 coordinates, read back as a pack stores it: the same answers
        let (e7lat, e7lon): (Vec<i32>, Vec<i32>) = lat
            .iter()
            .zip(&lon)
            .map(|(&a, &b)| ((a * 1e7).round() as i32, (b * 1e7).round() as i32))
            .unzip();
        let deg = |v: &[i32]| v.iter().map(|&x| f64::from(x) / 1e7).collect::<Vec<_>>();
        let built = PointIndex::new(deg(&e7lat), deg(&e7lon)).unwrap();
        let tree = PointIndex::tree(&deg(&e7lat), &deg(&e7lon)).unwrap();
        let pre = PointIndex::prebuilt(
            Cow::Borrowed(&e7lat),
            Cow::Borrowed(&e7lon),
            None,
            Cow::Borrowed(&tree.order),
            Cow::Borrowed(&tree.boxes),
            Cow::Borrowed(&tree.links),
        )
        .unwrap();
        assert!(pre.is_borrowed());
        for &q in &queries {
            assert_eq!(pre.nearest(q.0, q.1, 7, None), built.nearest(q.0, q.1, 7, None));
            assert_eq!(pre.within(q.0, q.1, 900.0), built.within(q.0, q.1, 900.0));
        }
        let mut bad = tree.links.clone();
        bad[2] = 0; // the root's left child points at the root
        bad[3] = 0;
        bad[LINK + 2] = 0;
        bad[LINK + 3] = 1;
        assert!(check_tree(e7lat.len(), &tree.order, &tree.boxes, &bad).is_err());
        let mut twice = tree.order.clone();
        twice[1] = twice[0];
        assert!(check_tree(e7lat.len(), &twice, &tree.boxes, &tree.links).is_err());

        assert!(index.nearest(f64::NAN, 0.0, 1, None).is_empty());
        assert!(index.nearest(91.0, 0.0, 1, None).is_empty());
        assert!(index.within(0.0, 0.0, -1.0).is_empty());
        assert!(PointIndex::new(vec![95.0], vec![0.0]).is_err());
        assert!(
            PointIndex::new(vec![], vec![])
                .unwrap()
                .nearest(0.0, 0.0, 1, None)
                .is_empty()
        );
    }
}
