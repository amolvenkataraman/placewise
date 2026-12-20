//! Exact point-in-polygon on the stored e7 integers.
//!
//! A query point is rounded to ×10⁷ degrees (half to even), as the stored vertices were, and every
//! test after that is integer arithmetic: even-odd over all rings of a feature, a ray to the east,
//! an edge counting when `min(ya, yb) <= y < max(ya, yb)` and its crossing lies strictly east of
//! the point. The crossing side is the sign of a 64-bit cross product, so no floating point (and
//! no platform) decides an answer. Coordinates are within ±1.8·10⁹, so each product is below
//! 3.6·10⁹ × 1.8·10⁹ ≈ 6.5·10¹⁸ < 2⁶³.

/// Degrees to e7, as packs store them: rounded half to even.
pub fn to_e7(degrees: f64) -> i32 {
    (degrees * 1e7).round_ties_even() as i32
}

/// A query point as the readers take it, or None when it can match nothing (non-finite, or a
/// latitude beyond ±90). Longitudes beyond ±180 are wrapped into [-180, 180); ±180 itself is
/// kept (polygons are planar, so the two differ).
pub fn e7_point(lat: f64, lon: f64) -> Option<(i32, i32)> {
    if !(lat.is_finite() && lon.is_finite() && lat.abs() <= 90.0) {
        return None;
    }
    let lon = if (-180.0..=180.0).contains(&lon) {
        lon
    } else {
        (lon + 180.0).rem_euclid(360.0) - 180.0
    };
    Some((to_e7(lat), to_e7(lon)))
}

/// Whether the edge a -> b crosses the eastward ray from p (all (lat, lon) e7).
#[inline]
pub fn crosses(p: (i32, i32), a: (i32, i32), b: (i32, i32)) -> bool {
    let (py, px) = (i64::from(p.0), i64::from(p.1));
    let (ya, xa, yb, xb) = (i64::from(a.0), i64::from(a.1), i64::from(b.0), i64::from(b.1));
    if (ya > py) == (yb > py) {
        return false;
    }
    // east of p: px < xa + (py - ya) (xb - xa) / (yb - ya), multiplied out by (yb - ya)
    let dy = yb - ya;
    let lhs = (px - xa) * dy;
    let rhs = (py - ya) * (xb - xa);
    if dy > 0 { lhs < rhs } else { lhs > rhs }
}

/// One coordinate of a polygon layer's vertices (latitudes or longitudes, e7), by vertex number.
#[derive(Clone, Copy)]
pub enum Coord<'g> {
    /// Every vertex's, in one slice.
    Slice(&'g [i32]),
    /// Vertices `base..base + data.len()`.
    Part { data: &'g [i32], base: usize },
    /// Some vertices', as decoded frames of a schema-3 section (docs/pack-format.md, "Codecs"):
    /// vertex i is element `i % per` of frame `i / per`, and `frames[0]` is frame `first`. Only
    /// the vertices those frames hold may be read.
    Frames {
        frames: &'g [std::sync::Arc<[u8]>],
        per: usize,
        first: usize,
    },
}

impl Coord<'_> {
    /// Vertex i's value.
    #[inline]
    pub fn get(&self, i: usize) -> i32 {
        match *self {
            Self::Slice(s) => s[i],
            Self::Part { data, base } => data[i - base],
            Self::Frames { frames, per, first } => {
                let at = (i % per) * 4;
                let b = &frames[i / per - first][at..at + 4];
                i32::from_le_bytes([b[0], b[1], b[2], b[3]])
            }
        }
    }
}

/// A polygon layer's flattened rings (docs/pack-format-schema2.md, "Polygon layers"): the offsets of
/// every feature, and the vertices of all of them or (read by range) of the features asked about.
#[derive(Clone, Copy)]
pub struct Rings<'g> {
    pub lat: Coord<'g>,
    pub lon: Coord<'g>,
    pub ring: &'g [i64],
    pub part: &'g [i64],
    pub feature: &'g [i64],
}

/// What hands out a [`Rings`] view holding a feature's vertices: one view of every vertex, or a
/// pack reading each feature's on demand.
pub trait RingsOf {
    /// Call `body` with rings holding feature f's vertices; not at all when they can't be read
    /// (the reader keeps the error, `crate::Pack::take_read_error`). A reader that decodes them
    /// keeps them decoded: a distance asks for the same feature's again and again.
    fn with_feature(&self, f: usize, body: &mut dyn FnMut(&Rings<'_>));

    /// [`RingsOf::with_feature`] for a single pass over every feature (building a layer's tree):
    /// nothing kept.
    fn with_feature_once(&self, f: usize, body: &mut dyn FnMut(&Rings<'_>)) {
        self.with_feature(f, body);
    }

    /// The layer's offsets (rings, parts, features) without any vertex.
    fn offsets(&self) -> Rings<'_>;
}

impl RingsOf for Rings<'_> {
    fn with_feature(&self, _f: usize, body: &mut dyn FnMut(&Rings<'_>)) {
        body(self);
    }

    fn offsets(&self) -> Rings<'_> {
        *self
    }
}

impl<'g> Rings<'g> {
    /// Rings over whole arrays of vertices.
    pub fn flat(
        lat: &'g [i32],
        lon: &'g [i32],
        ring: &'g [i64],
        part: &'g [i64],
        feature: &'g [i64],
    ) -> Self {
        Self {
            lat: Coord::Slice(lat),
            lon: Coord::Slice(lon),
            ring,
            part,
            feature,
        }
    }
}

impl Rings<'_> {
    /// Feature f's rings, as ring numbers.
    pub fn rings(&self, f: usize) -> core::ops::Range<usize> {
        let p0 = self.feature[f] as usize;
        let p1 = self.feature[f + 1] as usize;
        self.part[p0] as usize..self.part[p1] as usize
    }

    /// Feature f's edges, as vertex pairs (rings closed implicitly).
    pub fn edges(&self, f: usize) -> impl Iterator<Item = (usize, usize)> + '_ {
        self.rings(f).flat_map(move |r| {
            let (vs, ve) = (self.ring[r] as usize, self.ring[r + 1] as usize);
            (vs..ve).map(move |i| (i, if i + 1 == ve { vs } else { i + 1 }))
        })
    }

    /// Number of edges of feature f.
    pub fn edge_count(&self, f: usize) -> usize {
        let r = self.rings(f);
        (self.ring[r.end] - self.ring[r.start]) as usize
    }

    #[inline]
    pub fn vertex(&self, i: usize) -> (i32, i32) {
        (self.lat.get(i), self.lon.get(i))
    }

    /// Feature f's vertices, as vertex numbers.
    pub fn vertices(&self, f: usize) -> core::ops::Range<usize> {
        let r = self.rings(f);
        self.ring[r.start] as usize..self.ring[r.end] as usize
    }

    /// Even-odd test of p against every edge of feature f.
    pub fn contains_scan(&self, f: usize, p: (i32, i32)) -> bool {
        self.edges(f)
            .filter(|&(a, b)| crosses(p, self.vertex(a), self.vertex(b)))
            .count()
            % 2
            == 1
    }

    /// Check the offsets are consistent with each other and with `vertices`, the number of
    /// vertices, so indexing by them can't fail.
    pub fn check(&self, count: usize, vertices: usize) -> Result<(), String> {
        let ascending = |a: &[i64], last: usize, what: &str| -> Result<(), String> {
            if a.first() != Some(&0) || a.windows(2).any(|w| w[0] > w[1]) {
                return Err(format!("geom/{what} is not ascending from 0"));
            }
            if *a.last().unwrap_or(&0) as usize != last {
                return Err(format!("geom/{what} doesn't end at {last}"));
            }
            Ok(())
        };
        if self.feature.len() != count + 1 {
            return Err(format!(
                "geom/feature has {} entries, expected {}",
                self.feature.len(),
                count + 1
            ));
        }
        ascending(self.ring, vertices, "ring")?;
        ascending(self.part, self.ring.len() - 1, "part")?;
        ascending(self.feature, self.part.len() - 1, "feature")
    }
}

/// Feature edges listed by latitude band, so a point's test reads only the edges whose latitude
/// span can cross its ray: built per feature on first use, or read from a pack that stores them
/// (docs/pack-format.md, "Prebuilt indexes": [`BandsRef`]).
///
/// An edge is stored as its first vertex a alone, the edge a -> a + 1 (4 bytes, not 8: the bands
/// are most of what a long batch keeps per process). A ring's closing edge, last vertex -> first,
/// has [`CLOSING`] set; its end is the ring's first vertex, found in the layer's ring offsets.
pub struct Bands {
    south: i64,
    height: i64,
    /// edges of band k: `edges[start[k]..start[k + 1]]`
    start: Vec<u32>,
    edges: Vec<u32>,
}

/// A feature's bands as a test reads them: built ([`Bands::as_ref`]) or stored in a pack, where
/// `start` holds offsets into the layer's `edges`.
#[derive(Clone, Copy)]
pub struct BandsRef<'b> {
    south: i64,
    height: i64,
    start: &'b [u32],
    edges: &'b [u32],
}

/// The flag of a closing edge in [`Bands`]' edges (so a feature's vertices must number below it:
/// [`Bands::fits`]).
pub const CLOSING: u32 = 1 << 31;

/// Features with at most this many edges are scanned whole.
pub const SCAN_EDGES: usize = 32;
/// Edges per band, on average, before long edges repeat.
const EDGES_PER_BAND: usize = 8;
const MAX_BANDS: usize = 1 << 16;

/// How many bands a feature of `edges` edges spanning latitudes south..=north has, and how tall
/// each is (e7).
fn layout(edges: usize, south: i64, north: i64) -> (usize, i64) {
    let count = (edges / EDGES_PER_BAND).clamp(1, MAX_BANDS);
    let height = ((north - south + 1) as u64).div_ceil(count as u64).max(1) as i64;
    (count, height)
}

impl Bands {
    /// Bands over feature f, whose bbox spans latitudes south..=north.
    pub fn build(rings: &Rings<'_>, f: usize, south: i32, north: i32) -> Self {
        let (south, north) = (i64::from(south), i64::from(north));
        let (count, height) = layout(rings.edge_count(f), south, north);
        let band = |y: i64| band_of(y, south, height, count);
        let span = |(a, b): (usize, usize)| {
            let (ya, yb) = (i64::from(rings.lat.get(a)), i64::from(rings.lat.get(b)));
            (ya != yb).then(|| (band(ya.min(yb)), band(ya.max(yb))))
        };
        let mut start = vec![0u32; count + 1];
        for e in rings.edges(f) {
            if let Some((lo, hi)) = span(e) {
                for k in lo..=hi {
                    start[k + 1] += 1;
                }
            }
        }
        for k in 0..count {
            start[k + 1] += start[k];
        }
        let mut fill = start.clone();
        let mut edges = vec![0u32; start[count] as usize];
        for e in rings.edges(f) {
            if let Some((lo, hi)) = span(e) {
                let code = if e.1 == e.0 + 1 {
                    e.0 as u32
                } else {
                    e.0 as u32 | CLOSING
                };
                for k in lo..=hi {
                    edges[fill[k] as usize] = code;
                    fill[k] += 1;
                }
            }
        }
        Self {
            south,
            height,
            start,
            edges,
        }
    }

    /// Whether a layer of `vertices` vertices can be banded (each vertex number below [`CLOSING`]).
    pub fn fits(vertices: usize) -> bool {
        vertices < CLOSING as usize
    }

    /// The bands as a test reads them.
    pub fn as_ref(&self) -> BandsRef<'_> {
        BandsRef {
            south: self.south,
            height: self.height,
            start: &self.start,
            edges: &self.edges,
        }
    }

    /// Its band starts (from 0) and its edges, as a pack stores them.
    pub fn parts(&self) -> (&[u32], &[u32]) {
        (&self.start, &self.edges)
    }
}

impl<'b> BandsRef<'b> {
    /// Feature f's bands as a pack stores them: `start`, its band starts as offsets into `edges`
    /// (every edge code of the layer). None unless they are bands of feature f: as many as
    /// [`Bands::build`] makes, ascending within `edges`, every edge one of f's (by `rings`' offsets;
    /// no vertex is read), so a test reads within the feature's vertices and always ends.
    pub fn stored(
        rings: &Rings<'_>,
        f: usize,
        south: i32,
        north: i32,
        start: &'b [u32],
        edges: &'b [u32],
    ) -> Option<Self> {
        Self::check(rings, f, south, north, start, edges)
            .then(|| Self::of(rings, f, south, north, start, edges))
    }

    /// [`BandsRef::stored`] once checked.
    pub(crate) fn of(
        rings: &Rings<'_>,
        f: usize,
        south: i32,
        north: i32,
        start: &'b [u32],
        edges: &'b [u32],
    ) -> Self {
        let south = i64::from(south);
        let (_, height) = layout(rings.edge_count(f), south, i64::from(north));
        Self {
            south,
            height,
            start,
            edges,
        }
    }

    /// Whether they are feature f's bands, as [`BandsRef::stored`] checks them.
    pub(crate) fn check(
        rings: &Rings<'_>,
        f: usize,
        south: i32,
        north: i32,
        start: &[u32],
        edges: &[u32],
    ) -> bool {
        let (south, north) = (i64::from(south), i64::from(north));
        let (count, _) = layout(rings.edge_count(f), south, north);
        if start.len() != count + 1
            || start.windows(2).any(|w| w[0] > w[1])
            || start.last().is_some_and(|&e| e as usize > edges.len())
        {
            return false;
        }
        let rs = rings.rings(f);
        let (vs, ve) = (rings.ring[rs.start], rings.ring[rs.end]);
        edges[start[0] as usize..start[count] as usize]
            .iter()
            .all(|&code| {
                let a = i64::from(code & !CLOSING);
                if code & CLOSING == 0 {
                    // a -> a + 1 within one ring of f
                    vs <= a && a + 1 < ve && rings.ring[rs.clone()].binary_search(&(a + 1)).is_err()
                } else {
                    // a is the last vertex of one of f's rings
                    vs <= a && a < ve && rings.ring[rs.start + 1..=rs.end].binary_search(&(a + 1)).is_ok()
                }
            })
    }

    /// The edge `code` stands for.
    #[inline]
    fn edge(rings: &Rings<'_>, code: u32) -> (usize, usize) {
        if code & CLOSING == 0 {
            return (code as usize, code as usize + 1);
        }
        let a = code & !CLOSING;
        let r = rings.ring.partition_point(|&x| x <= i64::from(a));
        (a as usize, rings.ring[r - 1] as usize)
    }

    /// Even-odd test of p (inside the feature's bbox) against the edges of its band.
    pub fn contains(&self, rings: &Rings<'_>, p: (i32, i32)) -> bool {
        let k = band_of(i64::from(p.0), self.south, self.height, self.start.len() - 1);
        let edges = &self.edges[self.start[k] as usize..self.start[k + 1] as usize];
        edges
            .iter()
            .filter(|&&code| {
                let (a, b) = Self::edge(rings, code);
                crosses(p, rings.vertex(a), rings.vertex(b))
            })
            .count()
            % 2
            == 1
    }
}

fn band_of(y: i64, south: i64, height: i64, count: usize) -> usize {
    (((y - south) / height).max(0) as usize).min(count - 1)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bands_answer_as_the_scan() {
        // a star with a hole, then a tiny ring: closing edges in every ring
        let (mut lat, mut lon, mut ring) = (Vec::new(), Vec::new(), vec![0i64]);
        for (n, r0, r1) in [(90, 4.0, 9.0), (40, 1.0, 2.0), (3, 0.1, 0.1)] {
            for i in 0..n {
                let t = i as f64 / n as f64 * core::f64::consts::TAU;
                let r = if i % 2 == 0 { r0 } else { r1 };
                lat.push((r * libm::sin(t) * 1e7) as i32 + if n == 3 { 120_000_000 } else { 0 });
                lon.push((r * libm::cos(t) * 1e7) as i32);
            }
            ring.push(lat.len() as i64);
        }
        let (part, feature) = (vec![0i64, 3], vec![0i64, 1]);
        let rings = Rings::flat(&lat, &lon, &ring, &part, &feature);
        let (south, north) = (*lat.iter().min().unwrap(), *lat.iter().max().unwrap());
        let bands = Bands::build(&rings, 0, south, north);
        assert!(bands.edges.iter().any(|&c| c & CLOSING != 0));
        let (start, edges) = bands.parts();
        let stored = BandsRef::stored(&rings, 0, south, north, start, edges).expect("its own bands");
        let mut bad = edges.to_vec();
        bad[0] = 999 | CLOSING; // not a ring's last vertex
        assert!(BandsRef::stored(&rings, 0, south, north, start, &bad).is_none());
        assert!(BandsRef::stored(&rings, 0, south, north, &start[1..], edges).is_none());
        for y in (-100..=130).step_by(3) {
            for x in (-100..=100).step_by(3) {
                let p = (y * 1_000_000 + 12_345, x * 1_000_000 + 6_789);
                if (south..=north).contains(&p.0) {
                    let want = rings.contains_scan(0, p);
                    assert_eq!(bands.as_ref().contains(&rings, p), want, "{p:?}");
                    assert_eq!(stored.contains(&rings, p), want, "{p:?}");
                }
            }
        }
    }

    #[test]
    fn rounds_half_to_even_like_numpy() {
        assert_eq!(to_e7(1.0), 10_000_000);
        assert_eq!(to_e7(0.000_000_05), 0); // 0.5 e7 -> 0
        assert_eq!(to_e7(0.000_000_15), 2); // 1.5 e7 -> 2
        assert_eq!(to_e7(-180.0), -1_800_000_000);
        assert_eq!(e7_point(0.0, 190.0), Some((0, -1_700_000_000)));
        assert_eq!(e7_point(0.0, 180.0), Some((0, 1_800_000_000)));
        assert_eq!(e7_point(0.0, -540.0), Some((0, -1_800_000_000)));
        assert_eq!(e7_point(90.5, 0.0), None);
        assert_eq!(e7_point(f64::NAN, 0.0), None);
    }

    #[test]
    fn crossings_are_exact_at_the_extremes() {
        // an edge from the south pole to the north pole along the antimeridian's west side
        let a = (-900_000_000, -1_800_000_000);
        let b = (900_000_000, 1_800_000_000);
        assert!(crosses((0, -1), a, b)); // the crossing is at lon 0: east of -1e-7
        assert!(!crosses((0, 0), a, b)); // at the point itself: not east
        assert!(!crosses((0, 1), a, b));
        assert!(crosses((0, -1), b, a)); // orientation doesn't matter
        assert!(!crosses((900_000_000, -5), a, b)); // ymax is outside the span
        // the largest products: 3.6e9 x 1.8e9, no overflow
        assert!(!crosses((-900_000_000, 1_800_000_000), a, b));
        assert!(crosses((899_999_999, -1_800_000_000), a, b));
    }

    #[allow(clippy::type_complexity)]
    fn square_with_hole() -> (Vec<i32>, Vec<i32>, Vec<i64>, Vec<i64>, Vec<i64>) {
        let e = 10_000_000;
        let lat = vec![0, 0, 10 * e, 10 * e, 4 * e, 6 * e, 6 * e, 4 * e];
        let lon = vec![0, 10 * e, 10 * e, 0, 4 * e, 4 * e, 6 * e, 6 * e];
        (lat, lon, vec![0, 4, 8], vec![0, 2], vec![0, 1])
    }

    #[test]
    fn even_odd_with_a_hole_scanned_and_banded() {
        let (lat, lon, ring, part, feature) = square_with_hole();
        let rings = Rings::flat(&lat, &lon, &ring, &part, &feature);
        rings.check(1, lat.len()).unwrap();
        let bands = Bands::build(&rings, 0, 0, 100_000_000);
        let e = 10_000_000;
        for (p, inside) in [
            ((e, e), true),
            ((5 * e, 5 * e), false),
            ((5 * e, 3 * e), true),
            ((11 * e, e), false),
            ((5 * e, -e), false),
        ] {
            assert_eq!(rings.contains_scan(0, p), inside, "{p:?}");
            if (0..=10 * e).contains(&p.0) {
                assert_eq!(bands.as_ref().contains(&rings, p), inside, "{p:?}");
            }
        }
    }

    #[test]
    fn checks_offsets() {
        let (lat, lon, ring, part, _) = square_with_hole();
        let feature = vec![0, 3];
        let rings = Rings::flat(&lat, &lon, &ring, &part, &feature);
        assert!(rings.check(1, lat.len()).is_err());
    }

    #[test]
    fn framed_coordinates_read_as_slices() {
        let (lat, lon, ring, part, feature) = square_with_hole();
        let frames = |v: &[i32], per: usize| -> Vec<std::sync::Arc<[u8]>> {
            v.chunks(per)
                .map(|c| c.iter().flat_map(|x| x.to_le_bytes()).collect::<Vec<u8>>().into())
                .collect()
        };
        let (fl, fo) = (frames(&lat, 3), frames(&lon, 3));
        // frames 1 and 2 only: vertices 3..8
        let rings = Rings {
            lat: Coord::Frames {
                frames: &fl[1..],
                per: 3,
                first: 1,
            },
            lon: Coord::Frames {
                frames: &fo[1..],
                per: 3,
                first: 1,
            },
            ..Rings::flat(&lat, &lon, &ring, &part, &feature)
        };
        for i in 3..8 {
            assert_eq!(rings.vertex(i), (lat[i], lon[i]));
        }
    }
}
