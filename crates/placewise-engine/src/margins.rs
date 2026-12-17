//! Score margins over an area (#12, `docs/area-lookup.md`, "Scores and nearest places"): the
//! proofs a step chosen by score or by nearness makes inside an area probe, in place of the
//! readers' own checks (which fail whenever a candidate is within reach of the area).
//!
//! Every score here is monotone in a distance, and a distance changes by no more than the
//! distance moved (1-Lipschitz on the sphere). So over the area each candidate's distance lies
//! in a range ([`Span`], [`placewise_pack::probe::distance_range`]) and its score in the range
//! those distances give. A winner is proven when its worst score beats every rival's best (a
//! strict margin, so float rounding and ties can't turn it), and it stays among the candidates
//! the step reads at every point of the area. Anything else fails the stage.

use placewise_pack::probe::{self, Limits, Region};

/// How close (km) a distance range's bounds are refined to the true least and greatest distance.
pub const TOL_KM: f64 = 0.005;

/// Room left on a comparison of distances or scores, for rounding (relative).
pub const ROUNDING: f64 = 1e-9;

/// A candidate over an area: its row, and the least and greatest distance (km) from any point of
/// the area to it.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Span {
    pub row: usize,
    pub lo: f64,
    pub hi: f64,
}

/// How far (km) any point of `region` can be from the point looked up in it.
pub fn spread(region: &Region) -> f64 {
    crate::area::spread(region)
}

/// The least and greatest distance (km) from any point of the region to (lat, lon).
pub fn range(region: &Region, limits: &Limits, lat: f64, lon: f64) -> (f64, f64) {
    probe::distance_range(region, limits, lat, lon, TOL_KM)
}

/// The rows that may lie within `km` of some point of the region, with their distance ranges.
/// `within(lat, lon, km)`: the rows within km of a point, with the km to it (unchecked: called
/// inside [`probe::check`]); `at(row)`: a row's point.
pub fn spans(
    region: &Region,
    limits: &Limits,
    km: f64,
    within: impl Fn(f64, f64, f64) -> Vec<(usize, f64)>,
    at: impl Fn(usize) -> (f64, f64),
) -> Result<Vec<Span>, String> {
    if km.is_nan() || km < 0.0 {
        return Ok(Vec::new());
    }
    if !km.is_finite() {
        return Err("candidates at any distance".into());
    }
    let r = spread(region);
    let (lat, lon) = region.at;
    let reach = km + r + 1e-6;
    let found = within(lat, lon, reach);
    if found.len() > limits.features {
        return Err(format!(
            "more than {} candidates within {reach:.1} km",
            limits.features
        ));
    }
    let mut out = Vec::new();
    for (row, d) in found {
        if d - r > km + 1e-6 {
            continue;
        }
        let (y, x) = at(row);
        let (lo, hi) = range(region, limits, y, x);
        if lo <= km {
            out.push(Span { row, lo, hi });
        }
    }
    Ok(out)
}

/// Whether `a` is below `b` by more than rounding could close.
pub fn clearly_below(a: f64, b: f64) -> bool {
    a.is_finite() && b.is_finite() && a < b - (a.abs().max(b.abs()) * ROUNDING + 1e-9)
}

/// Whether a candidate whose distance is at most `hi` everywhere stays among the `k` nearest the
/// step reads: fewer than `k` other rows of the same index (`others`: their least distances) can
/// be as near.
pub fn stays_listed(hi: f64, k: usize, others: impl Iterator<Item = f64>) -> bool {
    others.filter(|&lo| !clearly_below(hi, lo)).count() < k
}

/// The nearest row within `reach` gives every point the same value: the row found (`found`,
/// None: none) is within reach everywhere and every row that may be as near somewhere has its
/// value (`same(row)`); with none found, no row may be within reach anywhere.
pub fn nearest_holds(
    region: &Region,
    limits: &Limits,
    reach: f64,
    within: impl Fn(f64, f64, f64) -> Vec<(usize, f64)>,
    at: impl Fn(usize) -> (f64, f64),
    found: Option<usize>,
    same: impl Fn(usize) -> bool,
) -> Result<(), String> {
    let Some(f) = found else {
        return match spans(region, limits, reach, within, at)?.first() {
            None => Ok(()),
            Some(s) => Err(format!("row {} may be within {reach} km", s.row)),
        };
    };
    let (y, x) = at(f);
    let (_, hi) = range(region, limits, y, x);
    if hi > reach {
        return Err(format!("row {f} may be beyond {reach} km"));
    }
    match spans(region, limits, hi, within, at)?
        .into_iter()
        .find(|s| !same(s.row))
    {
        None => Ok(()),
        Some(s) => Err(format!("row {} may be nearer than row {f}", s.row)),
    }
}

/// The stage the queries now belong to, put back when dropped (a step that marks the stages of
/// its own proofs).
pub struct Stage(Option<usize>);

impl Stage {
    pub fn set(s: usize) -> Self {
        let was = probe::current();
        probe::stage(s);
        Self(was)
    }
}

impl Drop for Stage {
    fn drop(&mut self) {
        if let Some(s) = self.0 {
            probe::stage(s);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn margins_need_room_beyond_rounding() {
        assert!(clearly_below(1.0, 1.1));
        assert!(!clearly_below(1.0, 1.0));
        assert!(!clearly_below(1.0, 1.0 + 1e-12));
        assert!(stays_listed(5.0, 2, [1.0, 6.0, 7.0].into_iter()));
        assert!(!stays_listed(5.0, 2, [1.0, 4.0, 7.0].into_iter()));
    }

    #[test]
    fn the_nearest_row_holds_only_when_no_rival_may_be_nearer() {
        let region = Region::rect([0, 0, 1_000_000, 1_000_000]); // 0.1° square
        let limits = Limits::default();
        let rows = [(0.05, 0.3), (0.05, 0.6), (0.05, 0.35)];
        let within = |y: f64, x: f64, km: f64| {
            (0..rows.len())
                .map(|r| {
                    (
                        r,
                        placewise_pack::sphere::haversine_km(y, x, rows[r].0, rows[r].1),
                    )
                })
                .filter(|&(_, d)| d <= km)
                .collect()
        };
        let at = |r: usize| rows[r];
        // row 0 is nearest everywhere and row 2, close behind, has the same value
        assert!(nearest_holds(&region, &limits, 100.0, within, at, Some(0), |r| r != 1).is_ok());
        assert!(nearest_holds(&region, &limits, 100.0, within, at, Some(0), |r| r == 0).is_err());
        assert!(nearest_holds(&region, &limits, 20.0, within, at, Some(0), |_| true).is_err());
        assert!(nearest_holds(&region, &limits, 25.0, within, at, None, |_| true).is_err());
        assert!(nearest_holds(&region, &limits, 1.0, |_, _, _| vec![], at, None, |_| true).is_ok());
    }
}
