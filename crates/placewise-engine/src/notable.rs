//! Notable places near a point (Result.near), from the world-notable pack's `notable` layers
//! (placewise.engine._nearby.notable).
//!
//! Each place reaches as far as its fame allows (NOTABLE_NEAR_KM_BY_FAME); fame is a percentile
//! within the place's kind. Of the places whose reach covers the point, the NOTABLE_MAX_NEAR with
//! the best score, fame x (1 - distance / reach), are listed nearest first. Airports are left out
//! (NOTABLE_NOT_NEAR: Result.airport names the airport).
//!
//! Each layer is split by fame into one point index per reach, so a world-famous place 2 km away
//! is found however many minor ones stand closer.

use placewise_pack::probe::{self, Limits, Region};
use placewise_pack::{Container, Error, Kind};

use crate::catalog::{Catalog, LayerId};
use crate::consts::{
    NOTABLE, NOTABLE_MAX_NEAR, NOTABLE_NEAR_KM_BY_FAME, NOTABLE_NEIGHBOURS, NOTABLE_NOT_NEAR,
};
use crate::index::RowIndex;
use crate::margins::{self, Span, clearly_below, stays_listed};

/// One fame band of one layer: its rows' index, its reach and each indexed row's fame.
struct Band {
    layer: LayerId,
    index: RowIndex,
    km: f64,
    /// fame per row of the layer
    fame: std::sync::Arc<Vec<f64>>,
    coords: std::sync::Arc<crate::catalog::Coords>,
}

/// The `notable` layers of the packs.
pub struct Notable {
    bands: Vec<Band>,
}

/// One place listed near a point.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Near {
    pub layer: LayerId,
    pub row: usize,
    pub km: f64,
}

impl Notable {
    /// Every pack's non-empty `notable` point layer, in pack order (None when there is none).
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let mut bands = Vec::new();
        for layer in cat.layers() {
            if cat.name(layer) != NOTABLE || *cat.kind(layer) != Kind::Point || cat.count(layer) == 0 {
                continue;
            }
            let n = cat.count(layer);
            let fame = cat
                .f64s(layer, "fame")?
                .ok_or_else(|| Error::Format(format!("layer {:?} has no fame", cat.key(layer))))?;
            let kind = cat.strs_or_empty(layer, "kind")?;
            let unlisted = kind.rows_where(|k| NOTABLE_NOT_NEAR.contains(&k));
            let coords = cat.coords(layer)?;
            let mut upper = f64::INFINITY;
            for (lowest, km) in NOTABLE_NEAR_KM_BY_FAME {
                let rows: Vec<usize> = (0..n)
                    .filter(|&r| !unlisted[r] && fame[r] >= lowest && fame[r] < upper)
                    .collect();
                upper = lowest;
                if !rows.is_empty() {
                    bands.push(Band {
                        layer,
                        index: RowIndex::new(&coords, rows)?,
                        km,
                        fame: fame.clone(),
                        coords: coords.clone(),
                    });
                }
            }
        }
        Ok((!bands.is_empty()).then_some(Self { bands }))
    }

    /// Per point, the places listed near it, nearest first.
    pub fn answer(&self, lat: &[f64], lon: &[f64]) -> Vec<Vec<Near>> {
        (0..lat.len())
            .map(|i| {
                let mut found: Vec<(f64, Near)> = Vec::new(); // (score, place)
                for b in &self.bands {
                    // an area probe proves the list itself (prove)
                    let near =
                        probe::quiet(|| b.index.nearest(lat[i], lon[i], NOTABLE_NEIGHBOURS, Some(b.km)));
                    for (row, d) in near {
                        let score = b.fame[row] * (1.0 - d / b.km);
                        found.push((
                            score,
                            Near {
                                layer: b.layer,
                                row,
                                km: d,
                            },
                        ));
                    }
                }
                // the best scores (nearer on ties), then nearest first; both sorts stable
                found.sort_by(|a, b| cmp(b.0, a.0).then(cmp(a.1.km, b.1.km)));
                found.truncate(NOTABLE_MAX_NEAR);
                found.sort_by(|a, b| cmp(a.1.km, b.1.km));
                let listed: Vec<Near> = found.into_iter().map(|(_, n)| n).collect();
                probe::check(&lat[i..=i], &lon[i..=i], |_, region, limits| {
                    self.prove(region, limits, &listed)
                });
                listed
            })
            .collect()
    }

    /// The places listed near a point (`listed`) are every point's, in the same order: each stays
    /// in reach and among its band's nearest, the listed places' least scores beat every other
    /// place's greatest (or, with fewer than NOTABLE_MAX_NEAR listed, no other is ever in reach),
    /// and their distances never cross.
    fn prove(&self, region: &Region, limits: &Limits, listed: &[Near]) -> Result<(), String> {
        let mut chosen: Vec<(Span, f64)> = Vec::new(); // (span, least score)
        let mut best_other = f64::NEG_INFINITY;
        for b in &self.bands {
            let at = |r: usize| (b.coords.lat[r], b.coords.lon[r]);
            let all = margins::spans(region, limits, b.km, |y, x, d| b.index.within(y, x, d), at)?;
            for s in &all {
                let fame = b.fame[s.row];
                if listed.iter().any(|n| n.layer == b.layer && n.row == s.row) {
                    if s.hi > b.km {
                        return Err(format!("notable: row {} may leave its reach", s.row));
                    }
                    let others = all.iter().filter(|o| o.row != s.row).map(|o| o.lo);
                    if !stays_listed(s.hi, NOTABLE_NEIGHBOURS, others) {
                        return Err(format!("notable: row {} may fall out of the candidates", s.row));
                    }
                    chosen.push((*s, fame * (1.0 - s.hi / b.km)));
                } else {
                    best_other = best_other.max(fame * (1.0 - s.lo / b.km));
                }
            }
        }
        if chosen.len() != listed.len() {
            return Err("notable: a listed place is out of reach".into());
        }
        if best_other > f64::NEG_INFINITY {
            let full = listed.len() == NOTABLE_MAX_NEAR;
            let least = chosen.iter().map(|c| c.1).fold(f64::INFINITY, f64::min);
            if !full || !clearly_below(best_other, least) {
                return Err("notable: another place may be listed".into());
            }
        }
        chosen.sort_by(|a, b| (a.0.lo + a.0.hi).total_cmp(&(b.0.lo + b.0.hi)));
        for w in chosen.windows(2) {
            if !clearly_below(w[0].0.hi, w[1].0.lo) {
                return Err("notable: two listed places may swap".into());
            }
        }
        Ok(())
    }
}

/// Numbers compared as Python compares them (0.0 equals -0.0; none is NaN).
pub(crate) fn cmp(a: f64, b: f64) -> std::cmp::Ordering {
    a.partial_cmp(&b).unwrap_or(std::cmp::Ordering::Equal)
}
