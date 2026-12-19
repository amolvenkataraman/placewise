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

/// The distinct points of a batch, in order of first appearance. Points are the same when their
/// coordinates and altitudes are bit for bit (-0.0 is not 0.0; unknown altitudes are the same).
#[derive(Clone, Debug)]
pub struct Points {
    pub lat: Vec<f64>,
    pub lon: Vec<f64>,
    /// Metres above mean sea level (NaN: unknown); None when no point's is known.
    pub altitude: Option<Vec<f64>>,
    /// Per point of the batch, its distinct point; None when none repeats.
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
                return Err(format!(
                    "point {i} ({}, {}) is not a valid WGS84 latitude/longitude",
                    float(la),
                    float(lo)
                )
                .into());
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
        let pick = |v: &[f64]| first.iter().map(|&i| v[i]).collect::<Vec<_>>();
        Ok(Self {
            lat: pick(lat),
            lon: pick(lon),
            altitude: altitude.as_deref().map(pick),
            of: (first.len() < n).then_some(of),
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
    fn repeats_are_looked_up_once_in_order_of_appearance() {
        let p = Points::read(&[1.0, 0.0, 1.0, -0.0], &[2.0, 0.0, 2.0, 0.0], None).unwrap();
        assert_eq!(p.lat, [1.0, 0.0, 0.0]);
        assert!(p.lat[2].is_sign_negative());
        assert_eq!(p.of.as_deref(), Some(&[0, 1, 0, 2][..]));
        assert_eq!(p.spread(vec!["a", "b", "c"]), ["a", "b", "a", "c"]);
        assert!(Points::read(&[1.0, 2.0], &[0.0, 0.0], None).unwrap().of.is_none());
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
        assert_eq!(
            err(&[0.0, 91.0], &[0.0, 1.5], None),
            format!("point 1 (91.0, 1.5) {bad}")
        );
        assert_eq!(err(&[0.0], &[NAN], None), format!("point 0 (0.0, nan) {bad}"));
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
