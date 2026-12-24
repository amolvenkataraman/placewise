//! The points of a lookup: checked, each distinct one kept once, and looked up in passes.

use std::collections::BTreeMap;
use std::ops::Range;

use crate::error::Error;

/// Distinct points one pass of the engine takes with `near` and everything else on (every
/// distance index answers each point): a batch of any size stays within bounded memory. Measured
/// on 100,000 points with all 14 packs (docs/naming.md, "Batches"): one pass peaked at +1.1 GB and
/// 1,900 points/s, passes of 10,000 at +0.16 GB and 2,950 points/s, passes of 5,000 at 2,200/s.
pub const PASS_POINTS_NEAR: usize = 10_000;
/// The same without `near` (100,000 points: 28 s in passes of 50,000, 30 s in one).
pub const PASS_POINTS: usize = 50_000;

/// The distinct points of a batch, in map order (along a Z-order curve, so a pack's frames are
/// decoded while their features are being tested: twice the cold speed on 10,000 US and Canada
/// points, docs/naming.md "Batches"). Points are the same when their coordinates and altitudes
/// are bit for bit (-0.0 is not 0.0; unknown altitudes are the same).
#[derive(Clone, Debug)]
pub struct Points {
    pub lat: Vec<f64>,
    pub lon: Vec<f64>,
    /// Metres above mean sea level (NaN: unknown); None when no point's is known.
    pub altitude: Option<Vec<f64>>,
    /// Per point of the batch, its distinct point; None when none repeats and they came in map
    /// order.
    pub of: Option<Vec<usize>>,
}

impl Points {
    /// `altitude`: one per point, or one for them all.
    pub fn read(lat: &[f64], lon: &[f64], altitude: Option<&[f64]>) -> Result<Self, Error> {
        let n = lat.len();
        if n != lon.len() {
            return Err(format!("{n} latitudes but {} longitudes", lon.len()).into());
        }
        let altitude = match altitude {
            Some(a) => altitudes(a, n)?,
            None => None,
        };
        for (i, (&la, &lo)) in lat.iter().zip(lon).enumerate() {
            if !(la.abs() <= 90.0 && lo.abs() <= 180.0) {
                // by position only: errors end up in logs, and a location is private
                return Err(format!("point {i} is not a valid WGS84 latitude/longitude").into());
            }
        }
        let alt = |i: usize| altitude.as_ref().map_or(0, |a| a[i].to_bits());
        let mut seen: BTreeMap<(u64, u64, u64), usize> = BTreeMap::new();
        let mut first = Vec::new();
        let mut of = Vec::with_capacity(n);
        for i in 0..n {
            let k = *seen
                .entry((lat[i].to_bits(), lon[i].to_bits(), alt(i)))
                .or_insert_with(|| {
                    first.push(i);
                    first.len() - 1
                });
            of.push(k);
        }
        // map order: neighbours one after another, so each frame of a pack is decoded while its
        // features are being tested instead of once per point that needs it
        let mut order: Vec<usize> = (0..first.len()).collect();
        let keys: Vec<u64> = first.iter().map(|&i| z_order(lat[i], lon[i])).collect();
        order.sort_by_key(|&k| keys[k]);
        let mut rank = vec![0; order.len()];
        for (r, &k) in order.iter().enumerate() {
            rank[k] = r;
        }
        let moved = order.iter().enumerate().any(|(r, &k)| r != k);
        let pick = |v: &[f64]| order.iter().map(|&k| v[first[k]]).collect::<Vec<_>>();
        Ok(Self {
            lat: pick(lat),
            lon: pick(lon),
            altitude: altitude.as_deref().map(pick),
            of: (first.len() < n || moved).then(|| of.iter().map(|&k| rank[k]).collect()),
        })
    }

    /// The passes the distinct points are looked up in: `near` and `everything` as the engine's
    /// settings have them.
    pub fn passes(&self, near: bool, everything: bool) -> impl Iterator<Item = Range<usize>> + use<> {
        let size = if near && everything {
            PASS_POINTS_NEAR
        } else {
            PASS_POINTS
        };
        let n = self.lat.len();
        (0..n).step_by(size).map(move |i| i..(i + size).min(n))
    }

    /// An answer per point of the batch, from one per distinct point.
    pub fn spread<T: Clone>(&self, distinct: Vec<T>) -> Vec<T> {
        match &self.of {
            Some(of) => of.iter().map(|&k| distinct[k].clone()).collect(),
            None => distinct,
        }
    }
}

/// Cells per axis of the grid points are ordered on (about 2.4 m of latitude).
const Z_BITS: u32 = 24;

/// A point's place along the Z-order curve of a `Z_BITS` grid: latitude and longitude bits
/// interleaved, so points near each other on the map are mostly near each other in the order.
fn z_order(lat: f64, lon: f64) -> u64 {
    let cells = f64::from((1u32 << Z_BITS) - 1);
    // valid points only (`Points::read` refuses the rest first), so both fit in Z_BITS
    let cell = |v: f64, half: f64| ((v + half) / (2.0 * half) * cells) as u64;
    let (x, y) = (cell(lon, 180.0), cell(lat, 90.0));
    (0..Z_BITS).fold(0, |key, b| {
        key | ((x >> b) & 1) << (2 * b) | ((y >> b) & 1) << (2 * b + 1)
    })
}

/// The altitudes of `n` points, every unknown one the same NaN; None when none is known.
fn altitudes(a: &[f64], n: usize) -> Result<Option<Vec<f64>>, Error> {
    if a.len() != n && a.len() != 1 {
        return Err(format!("{n} points but {} altitudes", a.len()).into());
    }
    if let Some(i) = a.iter().position(|v| v.is_infinite()) {
        return Err(format!("altitude {i} ({}) is not a number of metres", float(a[i])).into());
    }
    if a.iter().all(|v| v.is_nan()) {
        return Ok(None);
    }
    let known = |i: usize| if a[i].is_nan() { f64::NAN } else { a[i] };
    Ok(Some(
        (0..n).map(|i| known(if a.len() == 1 { 0 } else { i })).collect(),
    ))
}

/// A float as messages write it ("91.0", "nan").
fn float(v: f64) -> String {
    if v.is_nan() {
        "nan".into()
    } else {
        format!("{v:?}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const NAN: f64 = f64::NAN;

    #[test]
    fn repeats_are_looked_up_once() {
        let p = Points::read(&[1.0, 0.0, 1.0, -0.0], &[2.0, 0.0, 2.0, 0.0], None).unwrap();
        assert_eq!(p.lat.len(), 3);
        assert_eq!(p.lat.iter().filter(|v| v.is_sign_negative()).count(), 1);
        let answers: Vec<_> = p
            .lat
            .iter()
            .zip(&p.lon)
            .map(|(a, b)| format!("{a:?},{b:?}"))
            .collect();
        assert_eq!(p.spread(answers), ["1.0,2.0", "0.0,0.0", "1.0,2.0", "-0.0,0.0"]);
    }

    #[test]
    fn neighbours_on_the_map_are_looked_up_together() {
        // Toronto, Sydney, Ottawa, Melbourne, Hamilton: a pack's features lie in frames by place,
        // so the Ontario points run one after another and decode their frames once
        let lat = [43.65, -33.87, 45.42, -37.81, 43.26];
        let lon = [-79.38, 151.21, -75.70, 144.96, -79.87];
        let p = Points::read(&lat, &lon, None).unwrap();
        let ontario: Vec<usize> = (0..5).filter(|&k| p.lat[k] > 0.0).collect();
        assert_eq!(ontario.len(), 3);
        assert_eq!(ontario[2] - ontario[0], 2, "{:?}", p.lat);
        let answers: Vec<_> = p.lat.iter().zip(&p.lon).map(|(a, b)| (*a, *b)).collect();
        assert_eq!(
            p.spread(answers),
            lat.iter().copied().zip(lon).collect::<Vec<_>>()
        );
    }

    #[test]
    fn points_already_in_map_order_need_no_spreading() {
        assert!(Points::read(&[1.0, 2.0], &[0.0, 0.0], None).unwrap().of.is_none());
        assert!(Points::read(&[5.0], &[5.0], None).unwrap().of.is_none());
        let p = Points::read(&[2.0, 1.0], &[0.0, 0.0], None).unwrap();
        assert_eq!((p.lat.clone(), p.of.clone()), (vec![1.0, 2.0], Some(vec![1, 0])));
    }

    #[test]
    fn altitudes_follow_their_points() {
        let p = Points::read(&[2.0, 1.0], &[0.0, 0.0], Some(&[20.0, 10.0])).unwrap();
        assert_eq!(p.lat, [1.0, 2.0]);
        assert_eq!(p.altitude, Some(vec![10.0, 20.0]));
    }

    #[test]
    fn the_altitude_tells_points_apart() {
        let (lat, lon) = ([1.0; 4], [2.0; 4]);
        let p = Points::read(&lat, &lon, Some(&[5.0, NAN, 5.0, -NAN])).unwrap();
        assert_eq!(p.of.as_deref(), Some(&[0, 1, 0, 1][..]));
        assert_eq!(p.altitude.as_ref().unwrap()[0], 5.0);
        let p = Points::read(&lat, &lon, Some(&[7.0])).unwrap();
        assert_eq!((p.lat.len(), p.altitude), (1, Some(vec![7.0])));
        assert!(Points::read(&lat, &lon, Some(&[NAN])).unwrap().altitude.is_none());
    }

    #[test]
    fn bad_input_is_refused_by_position() {
        let err = |lat: &[f64], lon: &[f64], alt: Option<&[f64]>| {
            Points::read(lat, lon, alt).unwrap_err().to_string()
        };
        assert_eq!(err(&[0.0], &[], None), "1 latitudes but 0 longitudes");
        let bad = "is not a valid WGS84 latitude/longitude";
        assert_eq!(err(&[0.0, 91.0], &[0.0, 1.5], None), format!("point 1 {bad}"));
        assert_eq!(err(&[0.0], &[NAN], None), format!("point 0 {bad}"));
        let two = [0.0, 1.0];
        assert_eq!(err(&two, &two, Some(&[1.0; 3])), "2 points but 3 altitudes");
        assert_eq!(
            err(&two, &two, Some(&[1.0, f64::INFINITY])),
            "altitude 1 (inf) is not a number of metres"
        );
    }

    #[test]
    fn passes_cover_every_point() {
        let lat: Vec<f64> = (0..25_000).map(|i| f64::from(i) / 1000.0).collect();
        let p = Points::read(&lat, &lat, None).unwrap();
        let near: Vec<_> = p.passes(true, true).collect();
        assert_eq!(near, [0..10_000, 10_000..20_000, 20_000..25_000]);
        assert!(p.passes(false, true).eq(std::iter::once(0..25_000)));
        assert_eq!(
            Points::read(&[], &[], None).unwrap().passes(true, true).count(),
            0
        );
    }
}
