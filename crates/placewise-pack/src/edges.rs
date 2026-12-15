//! Distances from points to the boundaries of a polygon layer's features, exact on the sphere.
//!
//! Each edge is the great-circle arc between its vertices, and edges along ±180 (where features
//! crossing the antimeridian are cut) are not borders. The borders sit in a tree of spherical
//! caps: a leaf holds up to [`LEAF_EDGES`] consecutive edges of one ring, a node up to
//! [`FANOUT`] nodes of one feature, up to each feature's root; the features' roots are then
//! grouped, in an order that keeps neighbours together, up to the layer's root. A cap contains
//! everything below it, so `angle(p, centre) - radius` bounds the distance from p to all of it,
//! and a query visits caps nearest first, stopping at the first that can't beat its answer.
//! Every distance comes from [`nearest_on_arc`]; the caps only decide which edges to measure,
//! with a margin far above rounding, so they never change an answer.

use std::cmp::Ordering;
use std::collections::BinaryHeap;

use crate::geometry::Rings;
use crate::sphere::{HALF_TURN, Vec3, add_scaled, angle, nearest_on_arc, normalise, unit};

/// Edges per leaf.
pub const LEAF_EDGES: usize = 16;
/// Children per node.
pub const FANOUT: usize = 8;
/// Radians added to every cap bound, so rounding never prunes the nearest edge (about 6 µm).
const SLACK: f64 = 1e-12;
const NONE: u32 = u32::MAX;

#[derive(Clone, Copy)]
struct Node {
    centre: Vec3,
    radius: f64,
    /// a leaf: its edges start at vertices `start..start + len` of ring `ring`; a node: its
    /// children are `kids[start..start + len]`
    start: u32,
    len: u32,
    ring: u32,
    /// the feature it belongs to (NONE above the features' roots)
    feature: u32,
}

impl Node {
    fn is_leaf(&self) -> bool {
        self.ring != NONE
    }
}

/// The borders of a polygon layer, ready for distance queries.
pub struct EdgeTree {
    /// unit vectors of every vertex
    vertex: Vec<Vec3>,
    /// ring offsets into `vertex` (the layer's own)
    ring: Vec<u32>,
    nodes: Vec<Node>,
    kids: Vec<u32>,
    /// each feature's root (NONE for a feature with no borders)
    feature_root: Vec<u32>,
    root: u32,
}

/// The nearest border of a layer to a point.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Nearest {
    pub feature: usize,
    /// radians
    pub angle: f64,
    /// the nearest point of that border
    pub at: Vec3,
}

/// A cap to visit, nearest bound first (a min-heap on `bound`, then the node, for determinism).
#[derive(PartialEq)]
struct Visit {
    bound: f64,
    node: u32,
}

impl Eq for Visit {}

impl Ord for Visit {
    fn cmp(&self, other: &Self) -> Ordering {
        other
            .bound
            .total_cmp(&self.bound)
            .then_with(|| other.node.cmp(&self.node))
    }
}

impl PartialOrd for Visit {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

fn is_cut(rings: &Rings<'_>, a: usize, b: usize) -> bool {
    const LON_180: i32 = 1_800_000_000;
    rings.lon[a].abs() == LON_180 && rings.lon[b].abs() == LON_180
}

/// The smallest cap round child caps, roughly: centred on their normalised sum.
fn enclose(caps: impl Iterator<Item = (Vec3, f64)> + Clone) -> (Vec3, f64) {
    let sum = caps.clone().fold([0.0; 3], |s, (c, _)| add_scaled(s, c, 1.0));
    let first = caps.clone().next().map_or([0.0, 0.0, 1.0], |(c, _)| c);
    let centre = normalise(sum).unwrap_or(first);
    let radius = caps
        .map(|(c, r)| angle(centre, c) + r)
        .fold(0.0, f64::max)
        .min(HALF_TURN);
    (centre, radius)
}

/// The cap of one arc: centred on its midpoint, half its length wide.
fn arc_cap(a: Vec3, b: Vec3) -> (Vec3, f64) {
    match normalise(add_scaled(a, b, 1.0)) {
        Some(mid) => (mid, angle(a, b) / 2.0),
        None => (a, HALF_TURN), // antipodal ends fix no arc: a cap of everything
    }
}

impl EdgeTree {
    /// The tree over every border of a layer of `count` features.
    pub fn build(rings: &Rings<'_>, count: usize) -> Self {
        let vertex: Vec<Vec3> = (0..rings.lat.len())
            .map(|i| unit(f64::from(rings.lat[i]) * 1e-7, f64::from(rings.lon[i]) * 1e-7))
            .collect();
        let mut tree = Self {
            vertex,
            ring: rings.ring.iter().map(|&r| r as u32).collect(),
            nodes: Vec::new(),
            kids: Vec::new(),
            feature_root: vec![NONE; count],
            root: NONE,
        };
        for f in 0..count {
            let mut level = Vec::new();
            for r in rings.rings(f) {
                tree.leaves(rings, f as u32, r, &mut level);
            }
            tree.feature_root[f] = tree.group(level, false);
        }
        // the features' roots, ordered along a Z-curve of their centres so groups stay compact
        let mut roots: Vec<u32> = tree.feature_root.iter().copied().filter(|&n| n != NONE).collect();
        let key = |n: &u32| z_order(tree.nodes[*n as usize].centre);
        roots.sort_by_cached_key(|n| (key(n), *n));
        tree.root = tree.group(roots, true);
        tree
    }

    /// Leaves over the borders of ring r: runs of consecutive borders, up to LEAF_EDGES each.
    fn leaves(&mut self, rings: &Rings<'_>, feature: u32, r: usize, out: &mut Vec<u32>) {
        let (vs, ve) = (rings.ring[r] as usize, rings.ring[r + 1] as usize);
        let next = |i: usize| if i + 1 == ve { vs } else { i + 1 };
        let mut i = vs;
        while i < ve {
            if is_cut(rings, i, next(i)) {
                i += 1;
                continue;
            }
            let start = i;
            while i < ve && i - start < LEAF_EDGES && !is_cut(rings, i, next(i)) {
                i += 1;
            }
            let caps = (start..i).map(|e| arc_cap(self.vertex[e], self.vertex[next(e)]));
            let (centre, radius) = enclose(caps);
            out.push(self.nodes.len() as u32);
            self.nodes.push(Node {
                centre,
                radius,
                start: start as u32,
                len: (i - start) as u32,
                ring: r as u32,
                feature,
            });
        }
    }

    /// Group a level of nodes by FANOUT until one is left: its root (NONE for none). Above the
    /// features' roots (`top`), nodes belong to no feature.
    fn group(&mut self, mut level: Vec<u32>, top: bool) -> u32 {
        while level.len() > 1 {
            let mut up = Vec::with_capacity(level.len().div_ceil(FANOUT));
            for chunk in level.chunks(FANOUT) {
                let caps = chunk.iter().map(|&n| {
                    let node = &self.nodes[n as usize];
                    (node.centre, node.radius)
                });
                let (centre, radius) = enclose(caps);
                let node = Node {
                    centre,
                    radius,
                    start: self.kids.len() as u32,
                    len: chunk.len() as u32,
                    ring: NONE,
                    feature: if top {
                        NONE
                    } else {
                        self.nodes[chunk[0] as usize].feature
                    },
                };
                self.kids.extend_from_slice(chunk);
                up.push(self.nodes.len() as u32);
                self.nodes.push(node);
            }
            level = up;
        }
        level.first().copied().unwrap_or(NONE)
    }

    /// The borders of a leaf, as vertex pairs.
    fn edges(&self, node: &Node) -> impl Iterator<Item = (usize, usize)> + '_ {
        let r = node.ring as usize;
        let (vs, ve) = (self.ring[r] as usize, self.ring[r + 1] as usize);
        let start = node.start as usize;
        (start..start + node.len as usize).map(move |i| (i, if i + 1 == ve { vs } else { i + 1 }))
    }

    fn bound(&self, p: Vec3, n: u32) -> f64 {
        let node = &self.nodes[n as usize];
        (angle(p, node.centre) - node.radius - SLACK).max(0.0)
    }

    /// Visit leaves nearest first from `root`, while their bound is within `limit()`; `leaf`
    /// measures each.
    fn search(&self, p: Vec3, root: u32, limit: impl Fn() -> f64, mut leaf: impl FnMut(&Node)) {
        if root == NONE {
            return;
        }
        let mut heap = BinaryHeap::new();
        heap.push(Visit {
            bound: self.bound(p, root),
            node: root,
        });
        while let Some(Visit { bound, node }) = heap.pop() {
            if bound > limit() {
                break;
            }
            let node = &self.nodes[node as usize];
            if node.is_leaf() {
                leaf(node);
                continue;
            }
            for &kid in &self.kids[node.start as usize..(node.start + node.len) as usize] {
                let bound = self.bound(p, kid);
                if bound <= limit() {
                    heap.push(Visit { bound, node: kid });
                }
            }
        }
    }

    /// Angle (radians) from p to feature f's borders; infinite when it has none.
    pub fn feature_angle(&self, p: Vec3, f: usize) -> f64 {
        let best = core::cell::Cell::new(f64::INFINITY);
        self.search(
            p,
            self.feature_root[f],
            || best.get(),
            |leaf| {
                for (a, b) in self.edges(leaf) {
                    let d = nearest_on_arc(p, self.vertex[a], self.vertex[b]).angle;
                    if d < best.get() {
                        best.set(d);
                    }
                }
            },
        );
        best.get()
    }

    /// Every feature with a border within `within(angle)` of p, each at its nearest angle,
    /// in feature order. `reach` bounds the angles `within` accepts.
    pub fn near(&self, p: Vec3, reach: f64, within: impl Fn(f64) -> bool) -> Vec<(usize, f64)> {
        let mut found: Vec<(usize, f64)> = Vec::new();
        self.search(
            p,
            self.root,
            || reach,
            |leaf| {
                let mut best = f64::INFINITY;
                for (a, b) in self.edges(leaf) {
                    best = best.min(nearest_on_arc(p, self.vertex[a], self.vertex[b]).angle);
                }
                if within(best) {
                    found.push((leaf.feature as usize, best));
                }
            },
        );
        found.sort_by(|x, y| x.0.cmp(&y.0).then(x.1.total_cmp(&y.1)));
        found.dedup_by_key(|x| x.0);
        found
    }

    /// The border nearest p within `limit` radians, ties to the lower feature.
    pub fn nearest(&self, p: Vec3, limit: f64) -> Option<Nearest> {
        let best: core::cell::Cell<Option<Nearest>> = core::cell::Cell::new(None);
        let bound = || best.get().map_or(limit, |b| b.angle);
        self.search(p, self.root, bound, |leaf| {
            for (a, b) in self.edges(leaf) {
                let near = nearest_on_arc(p, self.vertex[a], self.vertex[b]);
                let f = leaf.feature as usize;
                let better = match best.get() {
                    None => near.angle <= limit,
                    Some(b) => near.angle < b.angle || (near.angle == b.angle && f < b.feature),
                };
                if better {
                    best.set(Some(Nearest {
                        feature: f,
                        angle: near.angle,
                        at: near.at,
                    }));
                }
            }
        });
        best.get()
    }
}

/// A Z-order key of a unit vector's (lat, lon), 16 bits each.
fn z_order(v: Vec3) -> u32 {
    let (lat, lon) = crate::sphere::lat_lon(v);
    let q = |x: f64, span: f64| ((x / span + 0.5).clamp(0.0, 1.0) * 65535.0) as u32;
    let (y, x) = (q(lat, 180.0), q(lon, 360.0));
    let spread = |mut v: u32| {
        v = (v | (v << 8)) & 0x00FF_00FF;
        v = (v | (v << 4)) & 0x0F0F_0F0F;
        v = (v | (v << 2)) & 0x3333_3333;
        (v | (v << 1)) & 0x5555_5555
    };
    spread(x) | (spread(y) << 1)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sphere::{angle_to_km, lat_lon};

    /// Measure every border.
    fn brute(rings: &Rings<'_>, count: usize, p: Vec3) -> Vec<(usize, f64, Vec3)> {
        let v = |i: usize| unit(f64::from(rings.lat[i]) * 1e-7, f64::from(rings.lon[i]) * 1e-7);
        (0..count)
            .map(|f| {
                let mut best = (f, f64::INFINITY, [0.0; 3]);
                for (a, b) in rings.edges(f) {
                    if is_cut(rings, a, b) {
                        continue;
                    }
                    let near = nearest_on_arc(p, v(a), v(b));
                    if near.angle < best.1 {
                        best = (f, near.angle, near.at);
                    }
                }
                best
            })
            .collect()
    }

    #[test]
    fn distances_match_measuring_every_edge() {
        // wiggly rings round scattered centres, some long, one cut along +180, one touching
        // another (ties), one with a hole
        let mut seed = 7u64;
        let mut next = || {
            seed = seed
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            (seed >> 11) as f64 / (1u64 << 53) as f64
        };
        let (mut lat, mut lon, mut ring, mut part, mut feature) =
            (Vec::new(), Vec::new(), vec![0i64], vec![0i64], vec![0i64]);
        let push_ring = |pts: &[(f64, f64)], lat: &mut Vec<i32>, lon: &mut Vec<i32>, ring: &mut Vec<i64>| {
            for &(y, x) in pts {
                lat.push((y * 1e7).round() as i32);
                lon.push((x * 1e7).round() as i32);
            }
            ring.push(lat.len() as i64);
        };
        for f in 0..40 {
            let (cy, cx) = (next() * 140.0 - 70.0, next() * 340.0 - 170.0);
            let size = if f % 7 == 0 { 15.0 } else { 0.5 };
            let n = 3 + (next() * 200.0) as usize;
            let pts: Vec<(f64, f64)> = (0..n)
                .map(|i| {
                    let t = i as f64 / n as f64 * core::f64::consts::TAU;
                    let r = size * (0.6 + 0.4 * next());
                    (cy + r * libm::sin(t), cx + r * libm::cos(t))
                })
                .collect();
            push_ring(&pts, &mut lat, &mut lon, &mut ring);
            if f == 3 {
                // a hole
                let hole: Vec<(f64, f64)> = pts
                    .iter()
                    .map(|&(y, x)| (cy + (y - cy) / 3.0, cx + (x - cx) / 3.0))
                    .collect();
                push_ring(&hole, &mut lat, &mut lon, &mut ring);
            }
            part.push(ring.len() as i64 - 1);
            feature.push(part.len() as i64 - 1);
        }
        // a square cut along +180, and its twin sharing an edge (ties go to the lower feature)
        push_ring(
            &[(10.0, 170.0), (10.0, 180.0), (20.0, 180.0), (20.0, 170.0)],
            &mut lat,
            &mut lon,
            &mut ring,
        );
        part.push(ring.len() as i64 - 1);
        feature.push(part.len() as i64 - 1);
        push_ring(
            &[(10.0, 160.0), (10.0, 170.0), (20.0, 170.0), (20.0, 160.0)],
            &mut lat,
            &mut lon,
            &mut ring,
        );
        part.push(ring.len() as i64 - 1);
        feature.push(part.len() as i64 - 1);
        let count = feature.len() - 1;
        let rings = Rings {
            lat: &lat,
            lon: &lon,
            ring: &ring,
            part: &part,
            feature: &feature,
        };
        let tree = EdgeTree::build(&rings, count);

        let mut queries: Vec<(f64, f64)> = (0..300)
            .map(|_| (next() * 180.0 - 90.0, next() * 360.0 - 180.0))
            .collect();
        queries.extend_from_slice(&[
            (15.0, 179.9),
            (15.0, 170.0),
            (15.0, 170.0001),
            (90.0, 0.0),
            (-90.0, 0.0),
        ]);
        for (y, x) in queries {
            let p = unit(y, x);
            let all = brute(&rings, count, p);
            for &(f, want, _) in &all {
                assert_eq!(tree.feature_angle(p, f), want, "feature {f} from ({y}, {x})");
            }
            let mut by = all.clone();
            by.sort_by(|a, b| a.1.total_cmp(&b.1).then(a.0.cmp(&b.0)));
            let got = tree.nearest(p, f64::INFINITY).unwrap();
            assert_eq!((got.feature, got.angle, got.at), by[0]);
            for km in [0.0, 50.0, 600.0, 3000.0] {
                let want: Vec<(usize, f64)> = all
                    .iter()
                    .filter(|b| angle_to_km(b.1) <= km)
                    .map(|b| (b.0, b.1))
                    .collect();
                let reach = km / crate::sphere::MEAN_RADIUS_KM * (1.0 + 1e-9) + 1e-12;
                assert_eq!(tree.near(p, reach, |a| angle_to_km(a) <= km), want);
                let limited = tree.nearest(p, reach).filter(|n| angle_to_km(n.angle) <= km);
                assert_eq!(limited.map(|n| n.feature), want.first().map(|_| by[0].0));
            }
        }
        // on the shared edge: both at 0, the lower feature nearest; the cut is no border
        let p = unit(15.0, 170.0);
        assert_eq!(tree.nearest(p, 1.0).unwrap().feature, count - 2);
        assert!(angle_to_km(tree.feature_angle(unit(15.0, 179.99), count - 2)) > 500.0);
        let (at_lat, at_lon) = lat_lon(tree.nearest(unit(15.0, 175.0), 1.0).unwrap().at);
        assert!((at_lat - 15.0).abs() < 0.5 && (at_lon - 170.0).abs() < 1e-9);
    }
}
