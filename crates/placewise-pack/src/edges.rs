//! Distances from points to the boundaries of a polygon layer's features, exact on the sphere.
//!
//! Each edge is the great-circle arc between its vertices, and edges along ±180 (where features
//! crossing the antimeridian are cut) are not borders. Each feature's borders sit in a tree of
//! spherical caps: a leaf holds up to [`LEAF_EDGES`] consecutive edges of one ring, a node up to
//! [`FANOUT`] nodes, up to the feature's root. A pack may store every feature's tree
//! (docs/pack-format.md, "Prebuilt indexes"), read in place; otherwise a feature's is built on
//! first use. Either way the tree holds only caps: a query computes the unit vectors of the
//! vertices of the leaves it measures, from the stored e7 integers. Questions about every
//! feature (the nearest border, the borders within a distance) read the layer's tree over the
//! features' root caps, grouped in an order that keeps neighbours together, built once; it keeps
//! only the caps, and a query descends into a feature's own tree when its cap can hold an answer.
//! A cap contains everything below it, so `angle(p, centre) - radius` bounds the distance from p
//! to all of it, and a query visits caps nearest first, stopping at the first that can't beat its
//! answer. Every distance comes from [`nearest_on_arc`]; the caps only decide which edges to
//! measure, with a margin far above rounding, so they never change an answer.

use std::borrow::Cow;
use std::cmp::Ordering;
use std::collections::BinaryHeap;
use std::sync::OnceLock;
use std::sync::atomic::{AtomicU8, Ordering as AtomicOrdering};

use crate::geometry::{Rings, RingsOf};
use crate::sphere::{HALF_TURN, Vec3, add_scaled, angle, dot, nearest_on_arc, normalise, unit};

/// Edges per leaf.
pub const LEAF_EDGES: usize = 16;
/// Children per node.
pub const FANOUT: usize = 8;
/// Radians added to every cap bound, so rounding never prunes the nearest edge (about 6 µm).
const SLACK: f64 = 1e-12;
const NONE: u32 = u32::MAX;
/// f64s per stored node: its cap's centre x, y, z and its radius.
pub const CAP: usize = 4;
/// u32s per stored node: `start`, `len`, `ring` (see [`Node`]).
pub const META: usize = 3;

#[derive(Clone, Copy)]
struct Node {
    centre: Vec3,
    radius: f64,
    /// a leaf of a feature's tree: its edges start at vertices `start..start + len` (the
    /// layer's numbering) of ring `ring`; a node: its children are `kids[start..start + len]`;
    /// a leaf of the layer's tree: feature `start` (len 0)
    start: u32,
    len: u32,
    ring: u32,
}

impl Node {
    fn is_leaf(&self) -> bool {
        self.ring != NONE
    }
}

/// Nodes grouped by FANOUT up to one root, stored as arrays (so a pack can hold one, read in
/// place): node i's cap is `cap[CAP i..]`, its `start`, `len` and `ring` `meta[META i..]`. Every
/// node comes after its children, so the root is the last.
#[derive(Clone)]
pub(crate) struct Tree<'a> {
    cap: Cow<'a, [f64]>,
    meta: Cow<'a, [u32]>,
    kids: Cow<'a, [u32]>,
    root: u32,
}

impl Default for Tree<'_> {
    fn default() -> Self {
        Self {
            cap: Cow::Borrowed(&[]),
            meta: Cow::Borrowed(&[]),
            kids: Cow::Borrowed(&[]),
            root: NONE,
        }
    }
}

/// A tree being built.
#[derive(Default)]
struct Build {
    nodes: Vec<Node>,
    kids: Vec<u32>,
}

impl Build {
    /// Group a level of nodes by FANOUT until one is left: the root (NONE for none).
    fn group(mut self, mut level: Vec<u32>) -> Tree<'static> {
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
                };
                self.kids.extend_from_slice(chunk);
                up.push(self.nodes.len() as u32);
                self.nodes.push(node);
            }
            level = up;
        }
        let root = level.first().copied().unwrap_or(NONE);
        let mut cap = Vec::with_capacity(self.nodes.len() * CAP);
        let mut meta = Vec::with_capacity(self.nodes.len() * META);
        for n in &self.nodes {
            cap.extend_from_slice(&[n.centre[0], n.centre[1], n.centre[2], n.radius]);
            meta.extend_from_slice(&[n.start, n.len, n.ring]);
        }
        self.kids.shrink_to_fit();
        Tree {
            cap: Cow::Owned(cap),
            meta: Cow::Owned(meta),
            kids: Cow::Owned(self.kids),
            root,
        }
    }
}

impl<'a> Tree<'a> {
    #[inline]
    fn node(&self, i: u32) -> Node {
        let (c, m) = (i as usize * CAP, i as usize * META);
        Node {
            centre: [self.cap[c], self.cap[c + 1], self.cap[c + 2]],
            radius: self.cap[c + 3],
            start: self.meta[m],
            len: self.meta[m + 1],
            ring: self.meta[m + 2],
        }
    }

    fn kids(&self, node: &Node) -> &[u32] {
        &self.kids[node.start as usize..(node.start + node.len) as usize]
    }

    fn cap(&self) -> Option<(Vec3, f64)> {
        (self.root != NONE).then(|| {
            let n = self.node(self.root);
            (n.centre, n.radius)
        })
    }

    /// A stored layer tree (see [`EdgeTree::layer_tree`]) over a layer of `count` features,
    /// checked to be one: every leaf a feature, every node's children before it, the root last.
    pub(crate) fn stored(
        count: usize,
        cap: Cow<'a, [f64]>,
        meta: Cow<'a, [u32]>,
        kids: Cow<'a, [u32]>,
    ) -> Result<Self, String> {
        if !cap.len().is_multiple_of(CAP)
            || !meta.len().is_multiple_of(META)
            || cap.len() / CAP != meta.len() / META
        {
            return Err(format!("{} cap values for {} node values", cap.len(), meta.len()));
        }
        let m = meta.len() / META;
        for (i, n) in meta.chunks_exact(META).enumerate() {
            let (start, len, ring) = (n[0] as usize, n[1] as usize, n[2]);
            let ok = if ring != NONE {
                len == 0 && start < count
            } else {
                len > 0
                    && start + len <= kids.len()
                    && kids[start..start + len].iter().all(|&k| (k as usize) < i)
            };
            if !ok {
                return Err(format!("node {i} is not a node of the tree"));
            }
        }
        Ok(Self {
            cap,
            meta,
            kids,
            root: if m == 0 { NONE } else { (m - 1) as u32 },
        })
    }

    /// The same tree owning its arrays.
    pub(crate) fn into_owned(self) -> Tree<'static> {
        Tree {
            cap: Cow::Owned(self.cap.into_owned()),
            meta: Cow::Owned(self.meta.into_owned()),
            kids: Cow::Owned(self.kids.into_owned()),
            root: self.root,
        }
    }

    /// Whether every array is borrowed.
    pub(crate) fn is_borrowed(&self) -> bool {
        matches!(
            (&self.cap, &self.meta, &self.kids),
            (Cow::Borrowed(_), Cow::Borrowed(_), Cow::Borrowed(_))
        )
    }

    /// Its arrays: caps (f8, m x [`CAP`]), nodes (u4, m x [`META`]) and children (u4).
    pub(crate) fn arrays(&self) -> (&[f64], &[u32], &[u32]) {
        (&self.cap, &self.meta, &self.kids)
    }
}

/// A vertex as a unit vector.
#[inline]
fn vertex(rings: &Rings<'_>, i: usize) -> Vec3 {
    unit(
        f64::from(rings.lat.get(i)) * 1e-7,
        f64::from(rings.lon.get(i)) * 1e-7,
    )
}

/// Feature f's own tree: a leaf per run of up to [`LEAF_EDGES`] consecutive borders of one ring,
/// grouped up to its root (NONE when it has no borders). The vertices' unit vectors are computed
/// here and dropped: a query computes those of the leaves it measures ([`arcs`]), so a layer
/// keeps only the caps, and its vertices are read where the pack holds them.
fn feature_tree(rings: &Rings<'_>, f: usize) -> Tree<'static> {
    let rs = rings.rings(f);
    let base = rings.ring[rs.start] as usize;
    let units: Vec<Vec3> = rings.vertices(f).map(|i| vertex(rings, i)).collect();
    let v = |i: usize| units[i - base];
    let (mut build, mut level) = (Build::default(), Vec::new());
    for r in rs {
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
            let caps = (start..i).map(|e| arc_cap(v(e), v(next(e))));
            let (centre, radius) = enclose(caps);
            level.push(build.nodes.len() as u32);
            build.nodes.push(Node {
                centre,
                radius,
                start: start as u32,
                len: (i - start) as u32,
                ring: r as u32,
            });
        }
    }
    build.group(level)
}

/// The nearest point to p of each border of a leaf of a feature's tree (`rings` holding that
/// feature's vertices), in order.
fn arcs<'r>(
    rings: &'r Rings<'_>,
    p: Vec3,
    leaf: &Node,
) -> impl Iterator<Item = crate::sphere::ArcPoint> + 'r {
    let r = leaf.ring as usize;
    let (vs, ve) = (rings.ring[r] as usize, rings.ring[r + 1] as usize);
    let start = leaf.start as usize;
    let mut a = vertex(rings, start);
    (start..start + leaf.len as usize).map(move |i| {
        let b = vertex(rings, if i + 1 == ve { vs } else { i + 1 });
        let near = nearest_on_arc(p, a, b);
        a = b;
        near
    })
}

/// Every feature's own tree as a pack stores them (docs/pack-format.md, "Prebuilt indexes"): the
/// arrays of one [`Tree`] over the whole layer (children by their number in it), feature f's nodes
/// `start[f]..start[f + 1]`, its root the last of them.
pub(crate) struct Features<'a> {
    start: Cow<'a, [u32]>,
    tree: Tree<'a>,
}

impl<'a> Features<'a> {
    /// The stored trees of a layer of `count` features, the arrays consistent with each other;
    /// each feature's nodes are checked when it is first used ([`Features::check`]).
    pub(crate) fn stored(
        count: usize,
        start: Cow<'a, [u32]>,
        cap: Cow<'a, [f64]>,
        meta: Cow<'a, [u32]>,
        kids: Cow<'a, [u32]>,
    ) -> Result<Self, String> {
        let m = meta.len() / META;
        if !cap.len().is_multiple_of(CAP) || !meta.len().is_multiple_of(META) || cap.len() / CAP != m {
            return Err(format!("{} cap values for {} node values", cap.len(), meta.len()));
        }
        if start.len() != count + 1
            || start.first().is_some_and(|&s| s != 0)
            || start.windows(2).any(|w| w[0] > w[1])
            || start.last().is_some_and(|&e| e as usize != m)
        {
            return Err("feature node offsets are not ascending over the nodes".into());
        }
        Ok(Self {
            start,
            tree: Tree {
                cap,
                meta,
                kids,
                root: NONE,
            },
        })
    }

    /// Trees [`Features::stored`] has checked already.
    pub(crate) fn trusted(
        start: Cow<'a, [u32]>,
        cap: Cow<'a, [f64]>,
        meta: Cow<'a, [u32]>,
        kids: Cow<'a, [u32]>,
    ) -> Self {
        Self {
            start,
            tree: Tree {
                cap,
                meta,
                kids,
                root: NONE,
            },
        }
    }

    /// Feature f's root, None when it has no borders.
    fn root(&self, f: usize) -> Option<u32> {
        let (s, e) = (self.start[f], self.start[f + 1]);
        (e > s).then(|| e - 1)
    }

    /// Whether feature f's nodes form a tree over its own borders (`offsets`: the layer's rings,
    /// no vertex is read): every leaf a run of one of its rings, every node's children among its
    /// nodes before it. A search then reads only f's vertices and always ends.
    fn check(&self, offsets: &Rings<'_>, f: usize) -> bool {
        let (s, e) = (self.start[f], self.start[f + 1]);
        let rs = offsets.rings(f);
        (s..e).all(|i| {
            let n = self.tree.node(i);
            if n.is_leaf() {
                let r = n.ring as usize;
                rs.contains(&r)
                    && n.len > 0
                    && i64::from(n.start) >= offsets.ring[r]
                    && i64::from(n.start) + i64::from(n.len) <= offsets.ring[r + 1]
            } else {
                let (k, len) = (n.start as usize, n.len as usize);
                len > 0
                    && k + len <= self.tree.kids.len()
                    && self.tree.kids[k..k + len].iter().all(|&c| s <= c && c < i)
            }
        })
    }

    /// Their arrays: node offsets (u4, count + 1), caps (f8, m x [`CAP`]), nodes (u4, m x
    /// [`META`]) and children (u4).
    pub(crate) fn arrays(&self) -> (&[u32], &[f64], &[u32], &[u32]) {
        (&self.start, &self.tree.cap, &self.tree.meta, &self.tree.kids)
    }

    /// Whether every array is borrowed.
    pub(crate) fn is_borrowed(&self) -> bool {
        matches!(self.start, Cow::Borrowed(_)) && self.tree.is_borrowed()
    }
}

/// The prebuilt trees a search may read instead of building them: the layer's tree, and every
/// feature's own.
#[derive(Clone, Copy, Default)]
pub(crate) struct Prebuilt<'t> {
    pub top: Option<&'t Tree<'t>>,
    pub features: Option<&'t Features<'t>>,
}

/// A feature's tree built on first use (None: it has no borders).
type Built = OnceLock<Option<Box<Tree<'static>>>>;

/// The borders of a polygon layer, ready for distance queries: each feature's tree read from the
/// pack or built on first use, the layer's tree over them on the first question about every
/// feature.
pub struct EdgeTree {
    count: usize,
    /// the features' trees built here
    features: OnceLock<Box<[Built]>>,
    /// the stored features' trees, checked on first use: 0 not yet, 1 good, 2 not (built instead)
    checked: OnceLock<Box<[AtomicU8]>>,
    layer: OnceLock<Tree<'static>>,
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

/// A cap to visit, nearest bound first (a min-heap on `bound`, then the cap, for determinism):
/// node `node` of feature `feature`'s tree, or of the layer's tree (feature NONE).
#[derive(PartialEq)]
struct Visit {
    bound: f64,
    feature: u32,
    node: u32,
}

impl Eq for Visit {}

impl Ord for Visit {
    fn cmp(&self, other: &Self) -> Ordering {
        other
            .bound
            .total_cmp(&self.bound)
            .then_with(|| other.feature.cmp(&self.feature))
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
    rings.lon.get(a).abs() == LON_180 && rings.lon.get(b).abs() == LON_180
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

/// A lower bound of the angle (radians) from p to everything in a node's cap. The angle between
/// p and the centre is 2 asin(c / 2) for their chord c, a series of positive terms, so its first
/// two, c + c³ / 24, never exceed it (they fall short by 3c⁵ / 640 and less: under a metre within
/// 500 km, 0.6% of the angle at 6,000 km); less the radius and SLACK. A query weighs ten nodes
/// for every edge it measures, and this costs a square root where the exact angle costs an
/// arctangent. A bound only ever below the exact one prunes no cap that could hold an answer; it
/// changes only the order caps are visited in, which no answer depends on (the nearest border
/// keeps the lowest angle, then the lowest rank, wherever it was found).
#[inline]
fn bound(p: Vec3, node: &Node) -> f64 {
    let c = node.centre;
    let d = [p[0] - c[0], p[1] - c[1], p[2] - c[2]];
    let chord = dot(d, d).sqrt();
    (chord + chord * chord * chord / 24.0 - node.radius - SLACK).max(0.0)
}

/// An upper bound of the angle (radians) from p to the nearest border inside a feature tree's
/// node: every node's cap holds a point of its borders (an arc's own cap is centred on its
/// midpoint, and a node's cap holds its children's centres), so the nearest border is no
/// farther than the centre's angle plus the radius. The angle 2 asin(x), x = c / 2, is at most 2 (x + x³/6 + 3x⁵ / (40 (1 - x²))):
/// the series' later coefficients only shrink, so its tail is below that geometric one; plus
/// SLACK, so rounding never makes it short.
#[inline]
fn reach(p: Vec3, node: &Node) -> f64 {
    let c = node.centre;
    let d = [p[0] - c[0], p[1] - c[1], p[2] - c[2]];
    let x = dot(d, d).sqrt() / 2.0;
    let x2 = x * x;
    let angle = if x < 0.9 {
        2.0 * (x + x * x2 / 6.0 + 0.075 * x * x2 * x2 / (1.0 - x2))
    } else {
        HALF_TURN
    };
    angle + node.radius + SLACK
}

impl EdgeTree {
    /// The (empty) tree of a layer of `count` features; everything is read or built on first use.
    pub fn new(count: usize) -> Self {
        Self {
            count,
            features: OnceLock::new(),
            checked: OnceLock::new(),
            layer: OnceLock::new(),
        }
    }

    fn built(&self) -> &[Built] {
        self.features
            .get_or_init(|| (0..self.count).map(|_| OnceLock::new()).collect())
    }

    /// Feature f's tree and its root, None when it has no borders (or its vertices can't be read):
    /// the pack's, once checked, else built on first use.
    fn feature<'t>(
        &'t self,
        rings: &dyn RingsOf,
        stored: Option<&'t Features<'t>>,
        f: usize,
    ) -> Option<(&'t Tree<'t>, u32)> {
        if let Some(st) = stored {
            let state = &self
                .checked
                .get_or_init(|| (0..self.count).map(|_| AtomicU8::new(0)).collect())[f];
            let mut s = state.load(AtomicOrdering::Relaxed);
            if s == 0 {
                s = if st.check(&rings.offsets(), f) { 1 } else { 2 };
                state.store(s, AtomicOrdering::Relaxed);
            }
            if s == 1 {
                return st.root(f).map(|root| (&st.tree, root));
            }
        }
        self.built()[f]
            .get_or_init(|| {
                let mut t = None;
                rings.with_feature(f, &mut |r| t = Some(feature_tree(r, f)));
                t.filter(|t| t.root != NONE).map(Box::new)
            })
            .as_deref()
            .map(|t| (t, t.root))
    }

    /// The layer's tree: a leaf per feature with borders, its cap the root cap of the
    /// feature's tree; the leaves ordered along a Z-curve of their centres so groups stay
    /// compact. The features' trees built for it are kept only when built already.
    fn layer(&self, rings: &dyn RingsOf) -> &Tree<'static> {
        self.layer.get_or_init(|| self.layer_tree(rings))
    }

    /// The layer's tree, as [`EdgeTree::layer`] builds it (a pack stores it as is: docs/pack-format.md,
    /// "Prebuilt indexes").
    pub(crate) fn layer_tree(&self, rings: &dyn RingsOf) -> Tree<'static> {
        let mut tree = Build::default();
        let built = self.features.get();
        for f in 0..self.count {
            let cap = match built.and_then(|b| b[f].get()) {
                Some(t) => t.as_ref().and_then(|t| t.cap()),
                None => {
                    let mut cap = None;
                    rings.with_feature_once(f, &mut |r| cap = feature_tree(r, f).cap());
                    cap
                }
            };
            if let Some((centre, radius)) = cap {
                tree.nodes.push(Node {
                    centre,
                    radius,
                    start: f as u32,
                    len: 0,
                    ring: f as u32, // a leaf (any value but NONE)
                });
            }
        }
        let mut leaves: Vec<u32> = (0..tree.nodes.len() as u32).collect();
        let key = |n: &u32| z_order(tree.nodes[*n as usize].centre);
        leaves.sort_by_cached_key(|n| (key(n), tree.nodes[*n as usize].start));
        tree.group(leaves)
    }

    /// Every feature's own tree as a pack stores them ([`Features`]), built from the vertices.
    pub(crate) fn feature_trees(rings: &dyn RingsOf, count: usize) -> Features<'static> {
        let (mut start, mut cap, mut meta, mut kids) = (vec![0u32], Vec::new(), Vec::new(), Vec::new());
        for f in 0..count {
            let mut tree = None;
            rings.with_feature_once(f, &mut |r| tree = Some(feature_tree(r, f)));
            if let Some(t) = tree.filter(|t| t.root != NONE) {
                let (base, kbase) = ((meta.len() / META) as u32, kids.len() as u32);
                let (c, m, k) = t.arrays();
                cap.extend_from_slice(c);
                for n in m.chunks_exact(META) {
                    let inner = n[2] == NONE;
                    meta.extend_from_slice(&[if inner { n[0] + kbase } else { n[0] }, n[1], n[2]]);
                }
                kids.extend(k.iter().map(|&x| x + base));
            }
            start.push((meta.len() / META) as u32);
        }
        Features {
            start: Cow::Owned(start),
            tree: Tree {
                cap: Cow::Owned(cap),
                meta: Cow::Owned(meta),
                kids: Cow::Owned(kids),
                root: NONE,
            },
        }
    }

    /// Use `tree` (read from a pack, owned) as the layer's tree; false when there is one already.
    pub(crate) fn set_layer(&self, tree: Tree<'static>) -> bool {
        self.layer.set(tree).is_ok()
    }

    /// Visit the leaves of feature trees nearest first, from feature `from`'s root (None: from
    /// the layer's root: `pre.top`, else the layer's own tree), while their bound is within
    /// `limit()`; `leaf` measures each, given rings holding its feature's vertices. `upper`: the
    /// caller wants only the nearest border, so a cap whose bound is beyond some feature cap's
    /// farthest reach ([`reach`]: a border lies within it) is never opened either. Its borders
    /// are all farther than one already in sight, so it can hold neither the nearest border nor
    /// one as near (no tie is lost).
    #[allow(clippy::too_many_arguments)]
    fn search<'t>(
        &'t self,
        rings: &dyn RingsOf,
        p: Vec3,
        from: Option<usize>,
        pre: Prebuilt<'t>,
        upper: bool,
        limit: impl Fn() -> f64,
        mut leaf: impl FnMut(usize, &Rings<'_>, &Node),
    ) {
        let mut heap = BinaryHeap::new();
        // the least reach of a feature cap considered so far: some border is within it
        let mut sure = f64::INFINITY;
        let push_feature = |heap: &mut BinaryHeap<Visit>, sure: &mut f64, f: usize, limit: f64| {
            if let Some((t, root)) = self.feature(rings, pre.features, f) {
                let node = t.node(root);
                if upper {
                    *sure = sure.min(reach(p, &node));
                }
                let b = bound(p, &node);
                if b <= limit.min(*sure) {
                    heap.push(Visit {
                        bound: b,
                        feature: f as u32,
                        node: root,
                    });
                }
            }
        };
        let top = match from {
            Some(f) => {
                push_feature(&mut heap, &mut sure, f, f64::INFINITY);
                None
            }
            None => {
                let top = pre.top.unwrap_or_else(|| self.layer(rings));
                if top.root != NONE {
                    heap.push(Visit {
                        bound: bound(p, &top.node(top.root)),
                        feature: NONE,
                        node: top.root,
                    });
                }
                Some(top)
            }
        };
        while let Some(Visit {
            bound: b,
            feature,
            node,
        }) = heap.pop()
        {
            if b > limit().min(sure) {
                break;
            }
            if feature == NONE {
                let top = top.expect("layer nodes come from the layer's tree");
                let node = top.node(node);
                if node.is_leaf() {
                    push_feature(&mut heap, &mut sure, node.start as usize, limit());
                    continue;
                }
                for &kid in top.kids(&node) {
                    let b = bound(p, &top.node(kid));
                    if b <= limit().min(sure) {
                        heap.push(Visit {
                            bound: b,
                            feature: NONE,
                            node: kid,
                        });
                    }
                }
                continue;
            }
            let f = feature as usize;
            let (t, _) = self
                .feature(rings, pre.features, f)
                .expect("only features with borders are visited");
            let node = t.node(node);
            if node.is_leaf() {
                rings.with_feature(f, &mut |r| leaf(f, r, &node));
                continue;
            }
            for &kid in t.kids(&node) {
                let kid_node = t.node(kid);
                if upper {
                    sure = sure.min(reach(p, &kid_node));
                }
                let b = bound(p, &kid_node);
                if b <= limit().min(sure) {
                    heap.push(Visit {
                        bound: b,
                        feature,
                        node: kid,
                    });
                }
            }
        }
    }

    /// Angle (radians) from p to feature f's borders (infinite when it has none) where it is at
    /// most `limit`; beyond, some angle over `limit` (infinity for none). Only the caps within
    /// `limit` are opened: an unlimited search opens every cap nearer than the border, far from
    /// a large feature thousands of them.
    pub(crate) fn feature_angle_within(
        &self,
        rings: &dyn RingsOf,
        p: Vec3,
        f: usize,
        limit: f64,
        pre: Prebuilt<'_>,
    ) -> f64 {
        let best = core::cell::Cell::new(f64::INFINITY);
        self.search(
            rings,
            p,
            Some(f),
            pre,
            true,
            || best.get().min(limit),
            |_, r, leaf| {
                for near in arcs(r, p, leaf) {
                    if near.angle < best.get() {
                        best.set(near.angle);
                    }
                }
            },
        );
        best.get()
    }

    /// Every feature with a border within `within(angle)` of p, each at its nearest angle,
    /// in feature order (by `rank` when given: a schema-3 layer's priority). `reach` bounds the
    /// angles `within` accepts.
    pub(crate) fn near(
        &self,
        rings: &dyn RingsOf,
        p: Vec3,
        reach: f64,
        within: impl Fn(f64) -> bool,
        rank: Option<&[u32]>,
        pre: Prebuilt<'_>,
    ) -> Vec<(usize, f64)> {
        let mut found: Vec<(usize, f64)> = Vec::new();
        self.search(
            rings,
            p,
            None,
            pre,
            false,
            || reach,
            |f, r, leaf| {
                let best = arcs(r, p, leaf).fold(f64::INFINITY, |b, n| b.min(n.angle));
                if within(best) {
                    found.push((f, best));
                }
            },
        );
        let r = |f: usize| rank.map_or(f as u64, |r| u64::from(r[f]));
        found.sort_by(|x, y| r(x.0).cmp(&r(y.0)).then(x.0.cmp(&y.0)).then(x.1.total_cmp(&y.1)));
        found.dedup_by_key(|x| x.0);
        found
    }

    /// The border nearest p within `limit` radians, ties to the lower feature (the lower
    /// `rank` when given).
    pub(crate) fn nearest(
        &self,
        rings: &dyn RingsOf,
        p: Vec3,
        limit: f64,
        rank: Option<&[u32]>,
        pre: Prebuilt<'_>,
    ) -> Option<Nearest> {
        let r = |f: usize| rank.map_or(f as u64, |r| u64::from(r[f]));
        let best: core::cell::Cell<Option<Nearest>> = core::cell::Cell::new(None);
        let bound = || best.get().map_or(limit, |b| b.angle);
        self.search(rings, p, None, pre, true, bound, |f, rr, leaf| {
            for near in arcs(rr, p, leaf) {
                let better = match best.get() {
                    None => near.angle <= limit,
                    Some(b) => near.angle < b.angle || (near.angle == b.angle && r(f) < r(b.feature)),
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
        let v = |i: usize| {
            unit(
                f64::from(rings.lat.get(i)) * 1e-7,
                f64::from(rings.lon.get(i)) * 1e-7,
            )
        };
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
        let rings = Rings::flat(&lat, &lon, &ring, &part, &feature);
        let tree = EdgeTree::new(count);
        // the layer's tree as a pack stores it, read in place by a tree that never builds its own
        let built = EdgeTree::new(count).layer_tree(&rings);
        let (cap, meta, kids) = built.arrays();
        let top = Tree::stored(
            count,
            Cow::Borrowed(cap),
            Cow::Borrowed(meta),
            Cow::Borrowed(kids),
        )
        .unwrap();
        assert!(top.is_borrowed() && top.root == built.root);
        let stored = EdgeTree::new(count);
        // every feature's tree as a pack stores them, read in place
        let made = EdgeTree::feature_trees(&rings, count);
        let (fs, fc, fm, fk) = made.arrays();
        let features = Features::stored(
            count,
            Cow::Borrowed(fs),
            Cow::Borrowed(fc),
            Cow::Borrowed(fm),
            Cow::Borrowed(fk),
        )
        .unwrap();
        assert!(features.is_borrowed() && (0..count).all(|f| features.check(&rings, f)));
        let mut wrong = fm.to_vec();
        let leaf = wrong.chunks(META).position(|n| n[2] != NONE).unwrap() * META;
        wrong[leaf + 1] = 100_000; // a leaf past its ring
        let wrong = Features::stored(
            count,
            Cow::Borrowed(fs),
            Cow::Borrowed(fc),
            Cow::Owned(wrong),
            Cow::Borrowed(fk),
        )
        .unwrap();
        assert!(!(0..count).all(|f| wrong.check(&rings, f)));
        let every = Prebuilt {
            top: Some(&top),
            features: Some(&features),
        };
        let (none, read_top) = (
            Prebuilt::default(),
            Prebuilt {
                top: Some(&top),
                features: None,
            },
        );
        let (from_pack, damaged) = (EdgeTree::new(count), EdgeTree::new(count));
        let with_wrong = Prebuilt {
            top: Some(&top),
            features: Some(&wrong),
        };
        let mut bad = meta.to_vec();
        let last = bad.len() - META;
        bad[last] = (kids.len() + 1) as u32; // the root's children past the end
        assert!(Tree::stored(count, Cow::Borrowed(cap), Cow::Owned(bad), Cow::Borrowed(kids)).is_err());
        assert!(
            Tree::stored(
                count - 1,
                Cow::Borrowed(cap),
                Cow::Borrowed(meta),
                Cow::Borrowed(kids)
            )
            .is_err()
        );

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
                assert_eq!(
                    tree.feature_angle_within(&rings, p, f, f64::INFINITY, none),
                    want,
                    "feature {f} from ({y}, {x})"
                );
                assert_eq!(
                    from_pack.feature_angle_within(&rings, p, f, f64::INFINITY, every),
                    want
                );
                for limit in [0.0, 1e-3, 0.05, 0.5] {
                    let got = tree.feature_angle_within(&rings, p, f, limit, none);
                    if want <= limit {
                        assert_eq!(got, want, "feature {f} from ({y}, {x}) within {limit}");
                    } else {
                        assert!(got > limit, "feature {f} from ({y}, {x}) within {limit}");
                    }
                }
            }
            let mut by = all.clone();
            by.sort_by(|a, b| a.1.total_cmp(&b.1).then(a.0.cmp(&b.0)));
            let got = tree.nearest(&rings, p, f64::INFINITY, None, none).unwrap();
            assert_eq!((got.feature, got.angle, got.at), by[0]);
            for (t, pre) in [(&stored, read_top), (&from_pack, every), (&damaged, with_wrong)] {
                let read = t.nearest(&rings, p, f64::INFINITY, None, pre).unwrap();
                assert_eq!((read.feature, read.angle, read.at), by[0]);
            }
            for km in [0.0, 50.0, 600.0, 3000.0] {
                let want: Vec<(usize, f64)> = all
                    .iter()
                    .filter(|b| angle_to_km(b.1) <= km)
                    .map(|b| (b.0, b.1))
                    .collect();
                let reach = km / crate::sphere::MEAN_RADIUS_KM * (1.0 + 1e-9) + 1e-12;
                assert_eq!(
                    tree.near(&rings, p, reach, |a| angle_to_km(a) <= km, None, none),
                    want
                );
                for (t, pre) in [(&stored, read_top), (&from_pack, every), (&damaged, with_wrong)] {
                    assert_eq!(
                        t.near(&rings, p, reach, |a| angle_to_km(a) <= km, None, pre),
                        want
                    );
                }
                let limited = tree
                    .nearest(&rings, p, reach, None, none)
                    .filter(|n| angle_to_km(n.angle) <= km);
                assert_eq!(limited.map(|n| n.feature), want.first().map(|_| by[0].0));
            }
        }
        assert!(stored.layer.get().is_none(), "a stored tree is read, not built");
        assert!(
            from_pack.features.get().is_none(),
            "stored feature trees are read, not built"
        );
        assert!(
            damaged
                .features
                .get()
                .is_some_and(|b| b.iter().any(|s| s.get().is_some()))
        );
        // on the shared edge: both at 0, the lower feature nearest; the cut is no border
        let p = unit(15.0, 170.0);
        assert_eq!(
            tree.nearest(&rings, p, 1.0, None, Prebuilt::default())
                .unwrap()
                .feature,
            count - 2
        );
        assert!(
            angle_to_km(tree.feature_angle_within(
                &rings,
                unit(15.0, 179.99),
                count - 2,
                f64::INFINITY,
                Prebuilt::default()
            )) > 500.0
        );
        let (at_lat, at_lon) = lat_lon(
            tree.nearest(&rings, unit(15.0, 175.0), 1.0, None, Prebuilt::default())
                .unwrap()
                .at,
        );
        assert!((at_lat - 15.0).abs() < 0.5 && (at_lon - 170.0).abs() < 1e-9);
    }
}
