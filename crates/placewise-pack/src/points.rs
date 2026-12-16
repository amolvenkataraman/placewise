//! Exact k-nearest and radius search over points on the sphere, distances by haversine.
//!
//! The points' unit vectors sit in a k-d tree (median splits on the widest axis, leaves of up
//! to [`LEAF_POINTS`]). The straight-line (chord) distance between unit vectors grows with the
//! angle between them, so a box's chord bound prunes it once it can't hold anything nearer than
//! what was found, with a margin far above rounding. Distances themselves are always
//! [`haversine_km`] between the points as given, so the tree decides only what is measured.

use std::cmp::Ordering;

use crate::sphere::{HALF_TURN, MEAN_RADIUS_KM, Vec3, haversine_km, unit, wrap_lon};

/// Points per leaf.
pub const LEAF_POINTS: usize = 8;
/// Relative margin on chord bounds, so rounding never prunes a nearest point.
const MARGIN: f64 = 1e-9;

#[derive(Clone, Copy)]
struct Node {
    lo: Vec3,
    hi: Vec3,
    /// points `start..end` (in tree order)
    start: u32,
    end: u32,
    /// children, or 0 for a leaf (the root is node 0, never anyone's child)
    left: u32,
    right: u32,
}

/// k-nearest and radius search over fixed points (degrees).
pub struct PointIndex {
    lat: Vec<f64>,
    lon: Vec<f64>,
    /// each point's position in the input, in tree order
    order: Vec<u32>,
    /// each point's rank for ties at equal distances (None: its position)
    rank: Option<Vec<u32>>,
    nodes: Vec<Node>,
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

impl PointIndex {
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
        let mut nodes = Vec::new();
        if !order.is_empty() {
            build(&all, &mut order, 0, &mut nodes);
        }
        Ok(Self {
            lat,
            lon,
            order,
            rank,
            nodes,
        })
    }

    pub fn len(&self) -> usize {
        self.lat.len()
    }

    pub fn is_empty(&self) -> bool {
        self.lat.is_empty()
    }

    fn km(&self, lat: f64, lon: f64, at: usize) -> Found {
        let index = self.order[at] as usize;
        Found {
            index,
            km: haversine_km(lat, lon, self.lat[index], self.lon[index]),
        }
    }

    /// Visit the leaves whose boxes come within chord² `limit()` of p, nearer first.
    fn search(&self, p: Vec3, limit: &dyn Fn() -> f64, leaf: &mut dyn FnMut(usize, usize)) {
        if self.nodes.is_empty() {
            return;
        }
        let mut stack = vec![(box_chord2(p, &self.nodes[0]), 0u32)];
        while let Some((bound, n)) = stack.pop() {
            if bound > limit() {
                continue;
            }
            let node = &self.nodes[n as usize];
            if node.left == 0 {
                leaf(node.start as usize, node.end as usize);
                continue;
            }
            let (l, r) = (node.left, node.right);
            let (bl, br) = (
                box_chord2(p, &self.nodes[l as usize]),
                box_chord2(p, &self.nodes[r as usize]),
            );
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
        let Some((lat, lon)) = query_point(lat, lon) else {
            return Vec::new();
        };
        let cap = max_km.unwrap_or(f64::INFINITY);
        if k == 0 || cap.is_nan() || cap < 0.0 {
            return Vec::new();
        }
        let p = unit(lat, lon);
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
                if best.len() == k
                    && by_distance(&found, &best[k - 1], self.rank.as_deref()) != Ordering::Less
                {
                    continue;
                }
                let pos =
                    best.partition_point(|b| by_distance(b, &found, self.rank.as_deref()) == Ordering::Less);
                best.insert(pos, found);
                best.truncate(k);
            }
        });
        best.into_inner()
    }

    /// Every point within `radius_km`, nearest first, ties to the lower index.
    pub fn within(&self, lat: f64, lon: f64, radius_km: f64) -> Vec<Found> {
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

/// The least chord² from p to a node's box.
fn box_chord2(p: Vec3, node: &Node) -> f64 {
    (0..3)
        .map(|i| {
            let d = (node.lo[i] - p[i]).max(p[i] - node.hi[i]).max(0.0);
            d * d
        })
        .sum()
}

/// Build the subtree over `order[..]` (positions `offset..`), returning its node.
fn build(all: &[Vec3], order: &mut [u32], offset: usize, nodes: &mut Vec<Node>) -> u32 {
    let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
    for &i in order.iter() {
        let v = all[i as usize];
        for a in 0..3 {
            lo[a] = lo[a].min(v[a]);
            hi[a] = hi[a].max(v[a]);
        }
    }
    let at = nodes.len() as u32;
    nodes.push(Node {
        lo,
        hi,
        start: offset as u32,
        end: (offset + order.len()) as u32,
        left: 0,
        right: 0,
    });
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
        let l = build(all, left, offset, nodes);
        let r = build(all, right, offset + mid, nodes);
        nodes[at as usize].left = l;
        nodes[at as usize].right = r;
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
