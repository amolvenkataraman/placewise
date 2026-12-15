//! Which airport a point is at or near (Result.airport; docs/naming.md, "Airports";
//! placewise.engine._nearby.airports).
//!
//! 1. AT: the nearest airport whose AT radius holds the point (AIRPORT_AT_KM by the airport's
//!    OurAirports `type`), with or without scheduled service.
//! 2. Otherwise NEAR: among the airports in reach (`large_km` for large airports, `reach_km` for
//!    the others), served when `scheduled_only`, the one with the smallest distance times its
//!    size's weight (AIRPORT_WEIGHT): a large airport wins unless a smaller one is several times
//!    nearer.
//!
//! Candidates per point: the AIRPORT_CANDIDATES nearest airports of any size within `reach_km`,
//! plus the nearest large airport within `large_km` (its own index, so a cluster of small fields
//! can't hide it). Packs without a `type` column read every airport as AIRPORT_DEFAULT_TYPE;
//! without `scheduled`, every airport as served.

use std::sync::OnceLock;

use placewise_pack::{Container, Error};

use crate::catalog::{Catalog, LayerId};
use crate::consts::{
    AIRPORT_AT_KM, AIRPORT_CANDIDATES, AIRPORT_DEFAULT_TYPE, AIRPORT_WEIGHT, AIRPORTS, LARGE_AIRPORT,
};
use crate::index::RowIndex;

/// The airports layer's sizes and service, read once.
pub struct Airports {
    pub layer: LayerId,
    large: Vec<bool>,
    at_km: Vec<f64>,
    weight: Vec<f64>,
    scheduled: Vec<bool>,
    /// the large airports' index: [any, scheduled only]
    large_index: [OnceLock<RowIndex>; 2],
}

/// Per point: the airport row (-1: none), the km to it and whether the point is AT it.
#[derive(Clone, Debug, Default)]
pub struct Answer {
    pub row: Vec<i64>,
    pub km: Vec<f64>,
    pub at: Vec<bool>,
}

fn by_type(table: &[(&str, f64)], t: &str) -> f64 {
    table.iter().find(|(k, _)| *k == t).map_or(0.0, |&(_, v)| v)
}

impl Airports {
    /// The airports of the first pack that has them (None when none has).
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let Some(layer) = cat.first(AIRPORTS) else {
            return Ok(None);
        };
        let types = cat.strs(layer, "type")?;
        let n = cat.count(layer);
        let size: Vec<&str> = (0..n)
            .map(|r| {
                let t = types.as_ref().map_or(AIRPORT_DEFAULT_TYPE, |s| s.get(r));
                if AIRPORT_AT_KM.iter().any(|(k, _)| *k == t) {
                    t
                } else {
                    AIRPORT_DEFAULT_TYPE
                }
            })
            .collect();
        let scheduled = match cat.f64s(layer, "scheduled")? {
            Some(s) => s.iter().map(|&v| v != 0.0).collect(),
            None => vec![true; n],
        };
        Ok(Some(Self {
            layer,
            large: size.iter().map(|&s| s == LARGE_AIRPORT).collect(),
            at_km: size.iter().map(|s| by_type(&AIRPORT_AT_KM, s)).collect(),
            weight: size.iter().map(|s| by_type(&AIRPORT_WEIGHT, s)).collect(),
            scheduled,
            large_index: [OnceLock::new(), OnceLock::new()],
        }))
    }

    fn large_index<C: Container>(&self, cat: &Catalog<C>, scheduled_only: bool) -> Result<&RowIndex, Error> {
        let slot = &self.large_index[usize::from(scheduled_only)];
        if let Some(i) = slot.get() {
            return Ok(i);
        }
        let rows = (0..self.large.len())
            .filter(|&r| self.large[r] && (self.scheduled[r] || !scheduled_only))
            .collect();
        let made = RowIndex::new(&*cat.coords(self.layer)?, rows)?;
        Ok(slot.get_or_init(|| made))
    }

    /// The airport of each point. `large_km` below `reach_km` reads as `reach_km`.
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        reach_km: f64,
        large_km: f64,
        scheduled_only: bool,
    ) -> Result<Answer, Error> {
        let n = lat.len();
        let large_km = large_km.max(reach_km);
        let k = AIRPORT_CANDIDATES.min(self.large.len()).max(1);
        let index = cat.point_index(self.layer)?;
        let large = self.large_index(cat, scheduled_only)?;
        let mut out = Answer {
            row: vec![-1; n],
            km: vec![f64::INFINITY; n],
            at: vec![false; n],
        };
        for i in 0..n {
            let mut cand: Vec<(usize, f64)> = index
                .nearest(lat[i], lon[i], k, Some(reach_km))
                .into_iter()
                .map(|f| (f.index, f.km))
                .collect();
            cand.extend(large.nearest(lat[i], lon[i], 1, Some(large_km)));
            // AT beats everything (nearest first); then the smallest weighted distance, nearest on
            // ties (the 1e-9 km term), the first candidate on exact ties
            let mut best: Option<(f64, usize, f64, bool)> = None;
            for (r, km) in cand {
                let reach = if self.large[r] { large_km } else { reach_km };
                if km > reach {
                    continue;
                }
                let at = km <= self.at_km[r].min(reach);
                let served = self.scheduled[r] || !scheduled_only;
                let cost = if at {
                    km - 1e6
                } else if served {
                    km * self.weight[r]
                } else {
                    continue;
                };
                let key = cost + km * 1e-9;
                if best.is_none_or(|(b, ..)| key < b) {
                    best = Some((key, r, km, at));
                }
            }
            if let Some((_, r, km, at)) = best {
                (out.row[i], out.km[i], out.at[i]) = (r as i64, km, at);
            }
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sizes_read_their_tables() {
        assert_eq!(by_type(&AIRPORT_AT_KM, LARGE_AIRPORT), 2.5);
        assert_eq!(by_type(&AIRPORT_WEIGHT, crate::consts::SMALL_AIRPORT), 6.0);
    }
}
