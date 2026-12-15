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

/// A polygon layer's flattened rings (docs/pack-format.md, "Polygon layers").
#[derive(Clone, Copy)]
pub struct Rings<'g> {
    pub lat: &'g [i32],
    pub lon: &'g [i32],
    pub ring: &'g [i64],
    pub part: &'g [i64],
    pub feature: &'g [i64],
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
        (self.lat[i], self.lon[i])
    }

    /// Even-odd test of p against every edge of feature f.
    pub fn contains_scan(&self, f: usize, p: (i32, i32)) -> bool {
        self.edges(f)
            .filter(|&(a, b)| crosses(p, self.vertex(a), self.vertex(b)))
            .count()
            % 2
            == 1
    }

    /// Check the offsets are consistent with each other and the vertices, so indexing by them
    /// can't fail.
    pub fn check(&self, count: usize) -> Result<(), String> {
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
        if self.lat.len() != self.lon.len() {
            return Err("geom/lat and geom/lon differ in length".into());
        }
        ascending(self.ring, self.lat.len(), "ring")?;
        ascending(self.part, self.ring.len() - 1, "part")?;
        ascending(self.feature, self.part.len() - 1, "feature")
    }
}

/// Feature edges listed by latitude band, so a point's test reads only the edges whose latitude
/// span can cross its ray. Built per feature on first use.
pub struct Bands {
    south: i64,
    height: i64,
    /// edges of band k: `edges[start[k]..start[k + 1]]`
    start: Vec<u32>,
    edges: Vec<(u32, u32)>,
}

/// Features with at most this many edges are scanned whole.
pub const SCAN_EDGES: usize = 32;
/// Edges per band, on average, before long edges repeat.
const EDGES_PER_BAND: usize = 8;
const MAX_BANDS: usize = 1 << 16;

impl Bands {
    /// Bands over feature f, whose bbox spans latitudes south..=north.
    pub fn build(rings: &Rings<'_>, f: usize, south: i32, north: i32) -> Self {
        let (south, north) = (i64::from(south), i64::from(north));
        let count = (rings.edge_count(f) / EDGES_PER_BAND).clamp(1, MAX_BANDS);
        let height = ((north - south + 1) as u64).div_ceil(count as u64).max(1) as i64;
        let band = |y: i64| band_of(y, south, height, count);
        let span = |(a, b): (usize, usize)| {
            let (ya, yb) = (i64::from(rings.lat[a]), i64::from(rings.lat[b]));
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
        let mut edges = vec![(0, 0); start[count] as usize];
        for e in rings.edges(f) {
            if let Some((lo, hi)) = span(e) {
                for k in lo..=hi {
                    edges[fill[k] as usize] = (e.0 as u32, e.1 as u32);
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

    /// Even-odd test of p (inside the feature's bbox) against the edges of its band.
    pub fn contains(&self, rings: &Rings<'_>, p: (i32, i32)) -> bool {
        let k = band_of(i64::from(p.0), self.south, self.height, self.start.len() - 1);
        let edges = &self.edges[self.start[k] as usize..self.start[k + 1] as usize];
        edges
            .iter()
            .filter(|&&(a, b)| crosses(p, rings.vertex(a as usize), rings.vertex(b as usize)))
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
        let rings = Rings {
            lat: &lat,
            lon: &lon,
            ring: &ring,
            part: &part,
            feature: &feature,
        };
        rings.check(1).unwrap();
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
                assert_eq!(bands.contains(&rings, p), inside, "{p:?}");
            }
        }
    }

    #[test]
    fn checks_offsets() {
        let (lat, lon, ring, part, _) = square_with_hole();
        let feature = vec![0, 3];
        let rings = Rings {
            lat: &lat,
            lon: &lon,
            ring: &ring,
            part: &part,
            feature: &feature,
        };
        assert!(rings.check(1).is_err());
    }
}
