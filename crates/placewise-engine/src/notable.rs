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

use placewise_pack::{Container, Error, Kind};

use crate::catalog::{Catalog, LayerId};
use crate::consts::{
    NOTABLE, NOTABLE_MAX_NEAR, NOTABLE_NEAR_KM_BY_FAME, NOTABLE_NEIGHBOURS, NOTABLE_NOT_NEAR,
};
use crate::index::RowIndex;

/// One fame band of one layer: its rows' index, its reach and each indexed row's fame.
struct Band {
    layer: LayerId,
    index: RowIndex,
    km: f64,
    /// fame per row of the layer
    fame: std::sync::Arc<Vec<f64>>,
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
            let flags = kind.table_flags(|k| NOTABLE_NOT_NEAR.contains(&k));
            let unlisted = kind.by_row(&flags);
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
                    for (row, d) in b.index.nearest(lat[i], lon[i], NOTABLE_NEIGHBOURS, Some(b.km)) {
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
                found.into_iter().map(|(_, n)| n).collect()
            })
            .collect()
    }
}

/// Numbers compared as Python compares them (0.0 equals -0.0; none is NaN).
pub(crate) fn cmp(a: f64, b: f64) -> std::cmp::Ordering {
    a.partial_cmp(&b).unwrap_or(std::cmp::Ordering::Equal)
}
