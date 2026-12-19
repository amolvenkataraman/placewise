//! Area probes (#12, `docs/area-lookup.md`): proofs that a query gives every point of an area the
//! answer it gives one.
//!
//! An area lookup runs the engine at one point of the area (its [`Region::at`]) inside [`run`].
//! While it runs, every position query the readers answer for that point (a polygon layer's
//! `query`, `query_every`, `contains`, `near_boundary`, `nearest_boundary`, `nearest_edge_km`;
//! a point index's `nearest` and `within`) is checked against the whole area:
//!
//! - which features contain a point: the same for every point of the area when no edge of the
//!   layer's features meets the area (exact integer tests on the e7 grid; a connected area with
//!   no edge in it lies wholly inside or wholly outside each feature), or, for the first feature
//!   (`query` with the grid's `inside` cells), when every grid cell the area touches is inside
//!   the same feature;
//! - which borders or points lie within a distance: nothing within it of any point of the area
//!   (on the sphere: the area covered by cells, each cell by a cap around its centre, the caps
//!   searched at the distance plus their radius);
//! - a distance at any range: never the same, so such a query fails its stage.
//!
//! A check that fails marks the stage the engine named last ([`stage`]); a field whose stages all
//! passed has one answer over the whole area. Queries at other points (a city's own position, say)
//! are not checked: what they answer doesn't depend on where in the area the lookup is.
//!
//! The work each check may do is capped ([`Limits`]), so a large area answers quickly and the
//! same way every time: past the cap the check fails.

use std::cell::RefCell;

use crate::sphere::angle_to_km;

/// The most stages a probe tells apart.
pub const STAGES: usize = 64;

/// One connected part of an area on the e7 grid (`(lat, lon)` × 10⁷, as packs store vertices):
/// a box, or a polygon with holes. A point belongs to it when its e7 rounding lies in it, edges
/// included.
#[derive(Clone, Debug, PartialEq)]
pub struct Region {
    /// (lat, lon) e7 rings: the outer ring, then its holes, none closed (a box: its 4 corners)
    pub rings: Vec<Vec<(i32, i32)>>,
    /// whether the region is the box [`Region::bbox`]
    pub boxed: bool,
    /// south, west, north, east (e7); west <= east
    pub bbox: [i32; 4],
    /// the point the engine looks up (degrees), in the region
    pub at: (f64, f64),
}

/// How much work one check may do before it fails.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Limits {
    /// features of a layer whose boxes meet the area
    pub features: usize,
    /// feature edges tested against the area, per check
    pub edges: usize,
    /// cells searched, per distance check
    pub cells: usize,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            features: 4_096,
            edges: 4_000_000,
            cells: 1_024,
        }
    }
}

/// What a probe found: the stages with a query that may answer differently somewhere in the area,
/// and why (the first reason per stage).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Report {
    pub failed: u64,
    pub why: Vec<(usize, String)>,
}

impl Report {
    /// Whether every query of stage `s` gave the whole area one answer.
    pub fn passed(&self, s: usize) -> bool {
        self.failed & (1u64 << s) == 0
    }

    /// Whether all the stages in the mask passed.
    pub fn passed_all(&self, mask: u64) -> bool {
        self.failed & mask == 0
    }

    fn fail(&mut self, stage: usize, why: String) {
        if self.passed(stage) {
            self.why.push((stage, why));
        }
        self.failed |= 1u64 << stage;
    }
}

struct State {
    region: Region,
    limits: Limits,
    stage: usize,
    report: Report,
}

thread_local! {
    static STATE: RefCell<Option<State>> = const { RefCell::new(None) };
}

/// Put back the state that was in force before [`run`], also when the body panics.
struct Restore(Option<Option<State>>);

impl Drop for Restore {
    fn drop(&mut self) {
        if let Some(prev) = self.0.take() {
            STATE.with(|s| *s.borrow_mut() = prev);
        }
    }
}

/// Run `body` (the engine at `region.at`) with its queries checked against `region`.
pub fn run<R>(region: Region, limits: Limits, body: impl FnOnce() -> R) -> (R, Report) {
    let state = State {
        region,
        limits,
        stage: 0,
        report: Report::default(),
    };
    let prev = STATE.with(|s| s.borrow_mut().replace(state));
    let mut restore = Restore(Some(prev));
    let out = body();
    let prev = restore.0.take().expect("set above");
    let mine = STATE.with(|s| std::mem::replace(&mut *s.borrow_mut(), prev));
    (out, mine.map(|m| m.report).unwrap_or_default())
}

/// Name the stage the queries that follow belong to (no-op outside [`run`]).
pub fn stage(s: usize) {
    debug_assert!(s < STAGES);
    STATE.with(|st| {
        if let Some(x) = st.borrow_mut().as_mut() {
            x.stage = s;
        }
    });
}

/// The stage the queries now belong to (None outside [`run`]).
pub fn current() -> Option<usize> {
    STATE.with(|st| st.borrow().as_ref().map(|x| x.stage))
}

/// Run `f` with none of its queries checked: a step that proves its own answer over the area
/// ([`check`]) reads its candidates this way.
pub fn quiet<R>(f: impl FnOnce() -> R) -> R {
    let taken = STATE.with(|st| st.borrow_mut().take());
    let restore = Restore(Some(taken));
    let out = f();
    drop(restore);
    out
}

/// Whether a probe is running and the batch holds its point.
pub fn holds(lat: &[f64], lon: &[f64]) -> bool {
    STATE.with(|st| {
        st.borrow()
            .as_ref()
            .is_some_and(|x| !positions(lat, lon, x.region.at).is_empty())
    })
}

fn positions(lat: &[f64], lon: &[f64], at: (f64, f64)) -> Vec<usize> {
    let (y, x) = (at.0.to_bits(), at.1.to_bits());
    lat.iter()
        .zip(lon)
        .enumerate()
        .filter(|(_, (a, b))| a.to_bits() == y && b.to_bits() == x)
        .map(|(i, _)| i)
        .collect()
}

/// When a probe is running and the batch holds its point: `eval(positions of the point in the
/// batch, region, limits)`, a failure (its reason) marking the current stage. Queries `eval` makes
/// are not checked themselves.
pub fn check(lat: &[f64], lon: &[f64], eval: impl FnOnce(&[usize], &Region, &Limits) -> Result<(), String>) {
    let taken = STATE.with(|st| {
        let mut b = st.borrow_mut();
        let found = b.as_ref().map(|x| positions(lat, lon, x.region.at));
        match found {
            Some(at) if !at.is_empty() => b.take().map(|s| (s, at)),
            _ => None,
        }
    });
    let Some((mut state, at)) = taken else { return };
    if let Err(why) = eval(&at, &state.region, &state.limits) {
        state.report.fail(state.stage, why);
    }
    STATE.with(|st| *st.borrow_mut() = Some(state));
}

/// Fail the current stage when the batch holds the probe's point.
pub fn fail(lat: &[f64], lon: &[f64], why: &str) {
    check(lat, lon, |_, _, _| Err(why.to_string()));
}

// -- exact integer geometry on the e7 grid ------------------------------------------------------

type P = (i32, i32);

/// Sign of the cross product (b - a) × (c - a), x = lon, y = lat.
fn orient(a: P, b: P, c: P) -> i32 {
    let (ay, ax) = (i128::from(a.0), i128::from(a.1));
    let v = (i128::from(b.1) - ax) * (i128::from(c.0) - ay) - (i128::from(b.0) - ay) * (i128::from(c.1) - ax);
    v.signum() as i32
}

fn on_segment(a: P, b: P, p: P) -> bool {
    orient(a, b, p) == 0
        && a.0.min(b.0) <= p.0
        && p.0 <= a.0.max(b.0)
        && a.1.min(b.1) <= p.1
        && p.1 <= a.1.max(b.1)
}

/// Whether closed segments ab and cd meet.
pub fn segments_meet(a: P, b: P, c: P, d: P) -> bool {
    let (o1, o2, o3, o4) = (orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b));
    if o1 * o2 < 0 && o3 * o4 < 0 {
        return true;
    }
    on_segment(a, b, c) || on_segment(a, b, d) || on_segment(c, d, a) || on_segment(c, d, b)
}

/// Whether closed segment ab meets the closed box [south, west, north, east] (separating axes:
/// the box's two, and the segment's normal).
pub fn segment_meets_box(a: P, b: P, [s, w, n, e]: [i32; 4]) -> bool {
    if a.0.max(b.0) < s || a.0.min(b.0) > n || a.1.max(b.1) < w || a.1.min(b.1) > e {
        return false;
    }
    let corners = [(s, w), (s, e), (n, w), (n, e)];
    let sides: Vec<i32> = corners.iter().map(|&c| orient(a, b, c)).collect();
    !(sides.iter().all(|&v| v > 0) || sides.iter().all(|&v| v < 0))
}

fn boxes_meet(a: [i32; 4], b: [i32; 4]) -> bool {
    a[0] <= b[2] && b[0] <= a[2] && a[1] <= b[3] && b[1] <= a[3]
}

/// A feature box (south, west, north, east; west > east across the antimeridian) as plain boxes.
pub fn plain_boxes([s, w, n, e]: [i32; 4]) -> Vec<[i32; 4]> {
    if w <= e {
        vec![[s, w, n, e]]
    } else {
        vec![[s, w, n, 1_800_000_000], [s, -1_800_000_000, n, e]]
    }
}

impl Region {
    /// The box [south, west, north, east] (e7, west <= east, south <= north), looked up at its
    /// centre.
    pub fn rect(bbox: [i32; 4]) -> Self {
        let [s, w, n, e] = bbox;
        let mid = |a: i32, b: i32| ((i64::from(a) + i64::from(b)).div_euclid(2)) as i32;
        let at = (f64::from(mid(s, n)) / 1e7, f64::from(mid(w, e)) / 1e7);
        Self {
            rings: vec![vec![(s, w), (s, e), (n, e), (n, w)]],
            boxed: true,
            bbox,
            at,
        }
    }

    /// A polygon: an outer ring, then its holes ((lat, lon) e7, closed or not). Each ring needs 3
    /// distinct vertices; no ring may meet itself or another, and each hole must lie inside the
    /// outer ring and outside the other holes, so the polygon is one connected piece.
    pub fn polygon(rings: Vec<Vec<P>>, max_vertices: usize) -> Result<Self, String> {
        let mut out: Vec<Vec<P>> = Vec::with_capacity(rings.len());
        for (k, mut ring) in rings.into_iter().enumerate() {
            ring.dedup();
            if ring.len() > 1 && ring.first() == ring.last() {
                ring.pop();
            }
            if ring.len() < 3 {
                return Err(format!("ring {k} needs at least 3 distinct vertices"));
            }
            out.push(ring);
        }
        if out.is_empty() {
            return Err("a polygon needs an outer ring".into());
        }
        let total: usize = out.iter().map(Vec::len).sum();
        if total > max_vertices {
            return Err(format!(
                "a polygon may have at most {max_vertices} vertices ({total} given)"
            ));
        }
        let (mut s, mut w, mut n, mut e) = (i32::MAX, i32::MAX, i32::MIN, i32::MIN);
        for &(y, x) in &out[0] {
            (s, w, n, e) = (s.min(y), w.min(x), n.max(y), e.max(x));
        }
        let mut region = Self {
            rings: out,
            boxed: false,
            bbox: [s, w, n, e],
            at: (0.0, 0.0),
        };
        region.simple()?;
        for k in 1..region.rings.len() {
            let v = region.rings[k][0];
            if !ring_contains(&region.rings[0], v) {
                return Err(format!("hole {k} is not inside the outer ring"));
            }
            for (j, other) in region.rings.iter().enumerate().skip(1) {
                if j != k && ring_contains(other, v) {
                    return Err(format!("hole {k} lies inside hole {j}"));
                }
            }
        }
        let at = region
            .inner_point()
            .ok_or_else(|| "a polygon needs an area".to_string())?;
        region.at = (f64::from(at.0) / 1e7, f64::from(at.1) / 1e7);
        Ok(region)
    }

    fn edges(&self) -> impl Iterator<Item = (P, P)> + '_ {
        self.rings
            .iter()
            .flat_map(|r| (0..r.len()).map(move |i| (r[i], r[(i + 1) % r.len()])))
    }

    /// No ring meets itself (but at the vertices its neighbouring edges share) or another ring.
    fn simple(&self) -> Result<(), String> {
        let edges: Vec<(usize, usize, P, P)> = self
            .rings
            .iter()
            .enumerate()
            .flat_map(|(k, r)| (0..r.len()).map(move |i| (k, i, r[i], r[(i + 1) % r.len()])))
            .collect();
        for (x, &(k1, i1, a, b)) in edges.iter().enumerate() {
            for &(k2, i2, c, d) in &edges[x + 1..] {
                let len = self.rings[k1].len();
                let neighbours = k1 == k2 && (i2 == i1 + 1 || (i1 == 0 && i2 == len - 1));
                if neighbours {
                    // they share one vertex; they may not fold back along each other
                    let shared = if i2 == i1 + 1 { b } else { a };
                    let (p, q) = if i2 == i1 + 1 { (a, d) } else { (b, c) };
                    if orient(p, shared, q) == 0 && on_segment(shared, p, q) | on_segment(shared, q, p) {
                        return Err(format!("ring {k1} folds back on itself at vertex {}", i2));
                    }
                    continue;
                }
                if segments_meet(a, b, c, d) {
                    return Err(if k1 == k2 {
                        format!("ring {k1} crosses itself")
                    } else {
                        format!("rings {k1} and {k2} meet")
                    });
                }
            }
        }
        Ok(())
    }

    /// Whether e7 point p lies in the region, edges included.
    pub fn contains(&self, p: P) -> bool {
        let [s, w, n, e] = self.bbox;
        if p.0 < s || p.0 > n || p.1 < w || p.1 > e {
            return false;
        }
        if self.boxed {
            return true;
        }
        if self.edges().any(|(a, b)| on_segment(a, b, p)) {
            return true;
        }
        self.rings.iter().filter(|r| ring_contains(r, p)).count() % 2 == 1
    }

    /// Whether closed segment ab meets the region.
    pub fn meets_segment(&self, a: P, b: P) -> bool {
        if !segment_meets_box(a, b, self.bbox) {
            return false;
        }
        if self.boxed {
            return true;
        }
        self.contains(a) || self.edges().any(|(c, d)| segments_meet(a, b, c, d))
    }

    /// Whether the closed box [south, west, north, east] (west <= east) meets the region.
    pub fn meets_box(&self, b: [i32; 4]) -> bool {
        if !boxes_meet(b, self.bbox) {
            return false;
        }
        if self.boxed {
            return true;
        }
        let [s, w, n, e] = b;
        self.rings[0]
            .iter()
            .any(|&(y, x)| s <= y && y <= n && w <= x && x <= e)
            || self.edges().any(|(c, d)| segment_meets_box(c, d, b))
            || self.contains((s, w))
    }

    /// Whether the two regions have a point in common, edges included.
    pub fn meets(&self, other: &Region) -> bool {
        // with no edge of one meeting the other, one holds all of the other or none of it
        boxes_meet(self.bbox, other.bbox)
            && (other.contains(self.rings[0][0])
                || self.contains(other.rings[0][0])
                || self.edges().any(|(a, b)| other.meets_segment(a, b)))
    }

    /// Whether every point of the region lies in the closed box (west <= east).
    pub fn inside_box(&self, [s, w, n, e]: [i32; 4]) -> bool {
        let [rs, rw, rn, re] = self.bbox;
        s <= rs && rn <= n && w <= rw && re <= e
    }

    /// A point well inside: the middle of the widest run of a scanline across the middle (else
    /// across a quarter, or three quarters, of the height).
    fn inner_point(&self) -> Option<P> {
        let [s, _, n, _] = self.bbox;
        let h = i64::from(n) - i64::from(s);
        for frac in [(1, 2), (1, 4), (3, 4), (1, 8), (7, 8)] {
            let y = (i64::from(s) + h * frac.0 / frac.1) as i32;
            let mut xs: Vec<f64> = Vec::new();
            for (a, b) in self.edges() {
                if (a.0 > y) != (b.0 > y) {
                    let t = (f64::from(y) - f64::from(a.0)) / (f64::from(b.0) - f64::from(a.0));
                    xs.push(f64::from(a.1) + t * (f64::from(b.1) - f64::from(a.1)));
                }
            }
            xs.sort_by(f64::total_cmp);
            let best = xs
                .chunks_exact(2)
                .map(|c| (c[1] - c[0], (c[0] + c[1]) / 2.0))
                .max_by(|a, b| a.0.total_cmp(&b.0));
            if let Some((width, mid)) = best {
                let p = (y, mid.round() as i32);
                if width > 0.0 && self.contains(p) {
                    return Some(p);
                }
            }
        }
        None
    }

    /// The region's bounding box in degrees: (south, west, north, east).
    pub fn degrees(&self) -> [f64; 4] {
        self.bbox.map(|v| f64::from(v) / 1e7)
    }
}

/// Even-odd test of p against one ring (half-open, as [`crate::geometry::crosses`]).
fn ring_contains(ring: &[P], p: P) -> bool {
    (0..ring.len())
        .filter(|&i| crate::geometry::crosses(p, ring[i], ring[(i + 1) % ring.len()]))
        .count()
        % 2
        == 1
}

/// `cell` (a box meeting the region) cut in up to four, the parts that meet the region, the
/// south-west one first; empty when it is too small to cut.
fn quarters(region: &Region, [s, w, n, e]: [i32; 4]) -> Vec<[i32; 4]> {
    let (h, wd) = (i64::from(n) - i64::from(s), i64::from(e) - i64::from(w));
    if h < 2 && wd < 2 {
        return Vec::new();
    }
    let my = (i64::from(s) + h / 2) as i32;
    let mx = (i64::from(w) + wd / 2) as i32;
    let rows = if h >= 2 {
        vec![(s, my), (my, n)]
    } else {
        vec![(s, n)]
    };
    let cols = if wd >= 2 {
        vec![(w, mx), (mx, e)]
    } else {
        vec![(w, e)]
    };
    let mut out = Vec::with_capacity(4);
    for &(rs, rn) in &rows {
        for &(cw, ce) in &cols {
            let c = [rs, cw, rn, ce];
            if region.boxed || region.meets_box(c) {
                out.push(c);
            }
        }
    }
    out
}

/// Prove something of every point of `region`, cell by cell: `measure(lat, lon, radius_km)`
/// reads what the proof needs at a cell's centre, for a cap of that radius holding the cell, and
/// `holds(&measured, radius_km)` proves it of every point within the radius of the centre. A cell
/// it can't be proven of is cut in four, until the cells are `tol` km small or `cells` were
/// measured (Err, the reason). A centre in the region of which it can't be proven alone ends the
/// search: no cell around it can pass.
///
/// Sound as long as `holds` is: the cells cover the region, and each must pass.
pub fn by_cells<M>(
    region: &Region,
    cells: usize,
    tol: f64,
    mut measure: impl FnMut(f64, f64, f64) -> Result<M, String>,
    mut holds: impl FnMut(&M, f64) -> Result<(), String>,
) -> Result<(), String> {
    let mut queue = std::collections::VecDeque::from([region.bbox]);
    let mut seen = 0usize;
    while let Some(cell) = queue.pop_front() {
        seen += 1;
        let (lat, lon, radius_km) = cap(cell);
        let measured = measure(lat, lon, radius_km)?;
        let Err(why) = holds(&measured, radius_km) else {
            continue;
        };
        if crate::geometry::e7_point(lat, lon).is_some_and(|p| region.contains(p)) {
            holds(&measured, 0.0)?;
        }
        let parts = if radius_km <= tol {
            Vec::new()
        } else {
            quarters(region, cell)
        };
        if parts.is_empty() || seen + queue.len() + parts.len() > cells {
            return Err(why);
        }
        queue.extend(parts);
    }
    Ok(())
}

/// Whether some point of `region` lies within `km` of whatever `near(lat, lon, reach_km)` finds
/// within reach of a point: the region's box cut into cells (those meeting the region), each
/// searched from its centre at `km` plus the radius of a cap holding it, cells with a find cut in
/// four until none finds anything (Ok) or a cell can't be cut or the cap is reached (Err).
pub fn reaches(
    region: &Region,
    limits: &Limits,
    km: f64,
    mut near: impl FnMut(f64, f64, f64) -> bool,
) -> Result<(), String> {
    if km.is_nan() || km < 0.0 {
        return Ok(());
    }
    if !km.is_finite() {
        return Err("a search at any distance".into());
    }
    let mut stack = vec![region.bbox];
    let mut searched = 0usize;
    while let Some(cell) = stack.pop() {
        if !region.boxed && !region.meets_box(cell) {
            continue;
        }
        searched += 1;
        if searched > limits.cells {
            return Err(format!(
                "more than {} cells searched within {km} km",
                limits.cells
            ));
        }
        let (lat, lon, radius_km) = cap(cell);
        if !near(lat, lon, km + radius_km) {
            continue;
        }
        let parts = quarters(region, cell);
        if parts.is_empty() {
            return Err(format!("something within {km} km of the area"));
        }
        // pushed in reverse, so the south-west cell is searched first
        stack.extend(parts.into_iter().rev());
    }
    Ok(())
}

/// The least and greatest distance (km, on the mean sphere, as point indexes measure it) from
/// any point of `region` to (lat, lon): bounds that hold every distance the engine computes from a
/// point of the region, each within `tol` km of the true one unless `limits.cells` cells were
/// spent (then wider, still bounds).
pub fn distance_range(region: &Region, limits: &Limits, lat: f64, lon: f64, tol: f64) -> (f64, f64) {
    let target = crate::sphere::unit(lat, lon);
    let slack = |km: f64| km * 1e-9 + 1e-6;
    let measure = |cell: [i32; 4]| {
        let (clat, clon, r) = cap(cell);
        let d = angle_to_km(crate::sphere::angle(crate::sphere::unit(clat, clon), target));
        (d - r - slack(d), d + r + slack(d), r)
    };
    // best-first refinement, once for the least distance and once for the greatest
    let bound = |least: bool| {
        let key = |m: (f64, f64, f64)| if least { m.0 } else { -m.1 };
        let mut open: Vec<(f64, [i32; 4], f64)> = Vec::new();
        let first = measure(region.bbox);
        open.push((key(first), region.bbox, first.2));
        let mut spent = 1usize;
        loop {
            // the open cell with the best bound: the answer once it is fine enough
            let (at, _) = open
                .iter()
                .enumerate()
                .min_by(|a, b| a.1.0.total_cmp(&b.1.0))
                .map(|(i, c)| (i, c.0))
                .expect("a region meets its own box");
            let (k, cell, r) = open.swap_remove(at);
            let children = if r <= tol || spent >= limits.cells {
                Vec::new()
            } else {
                quarters(region, cell)
            };
            if children.is_empty() {
                return if least { k } else { -k };
            }
            for c in children {
                spent += 1;
                let m = measure(c);
                open.push((key(m), c, m.2));
            }
        }
    };
    let lo = bound(true).max(0.0);
    let hi = bound(false);
    (lo, hi)
}

/// A cell's centre (degrees) and the radius (km) of a cap around it holding every point of the
/// cell, and every point within 2·10⁻⁷ degrees of it (a point given in degrees rounds into the
/// cell): along the meridian to the point's latitude, then along its parallel.
fn cap([s, w, n, e]: [i32; 4]) -> (f64, f64, f64) {
    let deg = |v: i32| f64::from(v) / 1e7;
    let (s, w, n, e) = (deg(s), deg(w), deg(n), deg(e));
    let slack = 2e-7;
    let half_lat = ((n - s) / 2.0 + slack).to_radians();
    let half_lon = ((e - w) / 2.0 + slack).to_radians();
    let low = if s <= 0.0 && n >= 0.0 {
        0.0
    } else {
        s.abs().min(n.abs()) - slack
    };
    let cos_max = libm::cos(low.max(0.0).to_radians()).min(1.0);
    let radius = angle_to_km(half_lat + half_lon * cos_max) * (1.0 + 1e-9) + 1e-9;
    ((s + n) / 2.0, (w + e) / 2.0, radius)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn e7(v: f64) -> i32 {
        crate::geometry::to_e7(v)
    }

    fn square(s: f64, w: f64, n: f64, e: f64) -> Vec<P> {
        vec![(e7(s), e7(w)), (e7(s), e7(e)), (e7(n), e7(e)), (e7(n), e7(w))]
    }

    #[test]
    fn segments() {
        let b = [0, 0, 10, 10];
        assert!(segment_meets_box((5, -5), (5, 15), b)); // through
        assert!(segment_meets_box((10, 10), (20, 20), b)); // corner
        assert!(segment_meets_box((2, 2), (3, 3), b)); // inside
        assert!(!segment_meets_box((11, -5), (11, 15), b)); // above
        assert!(!segment_meets_box((-1, 12), (12, 23), b)); // diagonal past the corner
        assert!(segments_meet((0, 0), (10, 10), (0, 10), (10, 0)));
        assert!(segments_meet((0, 0), (10, 10), (10, 10), (20, 0)));
        assert!(!segments_meet((0, 0), (10, 10), (0, 1), (10, 11)));
        assert!(segments_meet((0, 0), (10, 0), (5, 0), (20, 0))); // collinear overlap
    }

    #[test]
    fn polygons() {
        let r = Region::polygon(vec![square(0.0, 0.0, 1.0, 1.0)], 100).unwrap();
        assert!(r.contains((e7(0.5), e7(0.5))));
        assert!(r.contains((0, 0)));
        assert!(!r.contains((e7(1.5), e7(0.5))));
        let (lat, lon) = r.at;
        assert!(r.contains((e7(lat), e7(lon))));
        // a hole
        let h = Region::polygon(
            vec![square(0.0, 0.0, 1.0, 1.0), square(0.25, 0.25, 0.75, 0.75)],
            100,
        )
        .unwrap();
        assert!(!h.contains((e7(0.5), e7(0.5))));
        assert!(h.contains((e7(0.25), e7(0.5))));
        assert!(h.contains((e7(h.at.0), e7(h.at.1))));
        assert!(h.meets_segment((e7(0.5), e7(-1.0)), (e7(0.5), e7(0.1))));
        assert!(!h.meets_segment((e7(0.4), e7(0.4)), (e7(0.6), e7(0.6))));
        // bad polygons
        let bow = vec![(0, 0), (10, 10), (0, 10), (10, 0)];
        assert!(Region::polygon(vec![bow], 100).is_err());
        assert!(Region::polygon(vec![square(0.0, 0.0, 1.0, 1.0), square(2.0, 2.0, 3.0, 3.0)], 100).is_err());
        assert!(Region::polygon(vec![square(0.0, 0.0, 1.0, 1.0), square(0.5, 0.5, 1.5, 1.5)], 100).is_err());
        assert!(Region::polygon(vec![vec![(0, 0), (0, 10), (0, 20)]], 100).is_err());
        assert!(Region::polygon(vec![square(0.0, 0.0, 1.0, 1.0)], 3).is_err());
    }

    #[test]
    fn regions_meet() {
        let rect = |s, w, n, e| Region::rect([e7(s), e7(w), e7(n), e7(e)]);
        let ring = vec![square(0.0, 0.0, 1.0, 1.0), square(0.25, 0.25, 0.75, 0.75)];
        let holed = Region::polygon(ring, 100).unwrap();
        for (other, want) in [
            (rect(0.4, 0.4, 0.6, 0.6), false),  // in the hole
            (rect(0.1, 0.1, 0.2, 0.2), true),   // inside
            (rect(0.5, 0.5, 0.8, 0.8), true),   // across the hole's edge
            (rect(-1.0, -1.0, 2.0, 2.0), true), // around it
            (rect(1.0, 1.0, 2.0, 2.0), true),   // at a corner
            (rect(1.1, 0.0, 2.0, 1.0), false),
            (rect(0.5, -1.0, 0.5, 2.0), true), // a line through it
        ] {
            assert_eq!(holed.meets(&other), want, "{:?}", other.bbox);
            assert_eq!(other.meets(&holed), want, "{:?}", other.bbox);
        }
    }

    #[test]
    fn distance_ranges_hold_and_are_tight() {
        let km = |a: (f64, f64), b: (f64, f64)| {
            angle_to_km(crate::sphere::angle(
                crate::sphere::unit(a.0, a.1),
                crate::sphere::unit(b.0, b.1),
            ))
        };
        let e7 = |v: f64| (v * 1e7).round() as i32;
        let boxes = [
            [e7(10.0), e7(20.0), e7(10.1), e7(20.2)],
            [e7(-60.0), e7(-170.0), e7(-58.0), e7(-165.0)],
            [e7(89.0), e7(-180.0), e7(90.0), 1_799_999_999],
        ];
        let tri = Region::polygon(
            vec![vec![(e7(0.0), e7(0.0)), (e7(0.0), e7(1.0)), (e7(1.0), e7(0.5))]],
            100,
        )
        .unwrap();
        let mut regions: Vec<Region> = boxes.iter().map(|&b| Region::rect(b)).collect();
        regions.push(tri);
        let limits = Limits::default();
        for region in &regions {
            let [s, w, n, e] = region.degrees();
            for target in [
                (10.05, 20.1),
                (11.0, 21.0),
                (-59.0, 179.0),
                (0.2, 0.5),
                (45.0, 0.0),
                (-89.0, 0.0),
            ] {
                let (lo, hi) = distance_range(region, &limits, target.0, target.1, 0.005);
                let (mut least, mut most) = (f64::INFINITY, 0.0f64);
                for i in 0..=40 {
                    for j in 0..=40 {
                        let y = s + (n - s) * f64::from(i) / 40.0;
                        let x = w + (e - w) * f64::from(j) / 40.0;
                        if !region.contains((e7(y), e7(x))) {
                            continue;
                        }
                        let d = km((y, x), target);
                        assert!(lo <= d && d <= hi, "{d} outside {lo}..{hi}");
                        least = least.min(d);
                        most = most.max(d);
                    }
                }
                // tight: within the tolerance and the sampling's own spacing
                let step = km((s, w), (s + (n - s) / 40.0, w + (e - w) / 40.0));
                assert!(least - lo <= 0.02 + step, "{least} vs {lo}");
                assert!(hi - most <= 0.02 + step, "{most} vs {hi}");
            }
        }
    }

    #[test]
    fn cells_prove_what_holds_in_every_part_only() {
        // "north of the equator", of a box the cells must be cut to show it of
        let margin = |lat: f64, _: f64, _: f64| Ok(lat);
        let north = |lat: &f64, r: f64| {
            if lat * 111.0 > r {
                Ok(())
            } else {
                Err("may be south".to_string())
            }
        };
        let above = Region::rect([e7(0.01), 0, e7(1.0), e7(1.0)]);
        assert!(by_cells(&above, 1024, 0.005, margin, north).is_ok());
        assert!(by_cells(&above, 8, 0.005, margin, north).is_err()); // too few cells
        for s in [-0.5, -0.001, 0.0] {
            let across = Region::rect([e7(s), 0, e7(1.0), e7(1.0)]);
            assert!(by_cells(&across, 1024, 0.005, margin, north).is_err());
        }
        // a polygon's cells off it don't count
        let tri = Region::polygon(
            vec![vec![(e7(0.1), 0), (e7(1.0), e7(1.0)), (e7(1.0), e7(-1.0))]],
            100,
        )
        .unwrap();
        assert!(by_cells(&tri, 1024, 0.005, margin, north).is_ok());
    }

    #[test]
    fn quiet_checks_nothing() {
        let region = Region::rect([0, 0, 10, 10]);
        let at = region.at;
        let (_, report) = run(region, Limits::default(), || {
            stage(3);
            quiet(|| fail(&[at.0], &[at.1], "quiet"));
            assert_eq!(current(), Some(3));
            fail(&[at.0], &[at.1], "loud");
        });
        assert_eq!(report.why, vec![(3, "loud".to_string())]);
    }

    #[test]
    fn caps_hold_their_cells() {
        for cell in [
            [0, 0, 10_000_000, 10_000_000],
            [890_000_000, -1_800_000_000, 900_000_000, 1_800_000_000],
        ] {
            let (lat, lon, r) = cap(cell);
            let [s, w, n, e] = cell.map(|v| f64::from(v) / 1e7);
            for i in 0..=10 {
                for j in 0..=10 {
                    let y = s + (n - s) * f64::from(i) / 10.0;
                    let x = w + (e - w) * f64::from(j) / 10.0;
                    assert!(crate::sphere::haversine_km(lat, lon, y, x) <= r + 1e-6);
                }
            }
        }
    }

    #[test]
    fn stages_and_reports() {
        let region = Region::rect([0, 0, 10, 10]);
        let at = region.at;
        let ((), report) = run(region, Limits::default(), || {
            stage(3);
            fail(&[at.0], &[at.1], "no");
            stage(4);
            fail(&[1.0], &[1.0], "elsewhere");
        });
        assert!(!report.passed(3));
        assert!(report.passed(4));
        assert!(!holds(&[at.0], &[at.1]));
    }
}
