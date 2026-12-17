//! Parks and protected areas: the ones a point is inside (Result.within) and the ones near it
//! (placewise.engine._nearby.parks; docs/parks.md).
//!
//! Park packs carry outlines, polygon layers named `parks*` (a park may be several rows sharing
//! its `park` id), and `park_points`, parks known only by a point and `radius_km`: never within,
//! only near, at the distance to the circle's edge.
//!
//! - within: every park whose outline contains the point, most significant first: lower tier
//!   first, then the smaller park.
//! - near: parks the point is not inside whose outline comes within their tier's near distance;
//!   point parks whose circle does. Nearest first (lower tier on ties), at most PARKS_MAX_NEAR.
//! - one park, two packs: a point park whose folded name is the name or an alias of an outline
//!   park found for the same point is that park, so only the outline answers.
//!
//! What a name is (not generic, "Open Space") and how names fold (case and accents) are Python's
//! (`unicodedata`), handed in per call as [`Names`].

use std::sync::Arc;

use placewise_pack::{Container, Error, Kind};

use crate::catalog::{Catalog, LayerId, Strs};
use crate::consts::{PARK_POINT_NEIGHBOURS, PARK_POINTS, PARKS_MAX_NEAR, PARKS_POLYGON_PREFIX};
use crate::notable::cmp;

/// One park layer and the columns the rules read.
pub struct ParkLayer {
    pub layer: LayerId,
    /// a `park_points` layer (else outlines)
    pub point: bool,
    tier: Vec<usize>,
    /// area km², NaN read as infinite
    area: Vec<f64>,
    /// the park id of each row (`park`, else `id`)
    park: Arc<Strs>,
    /// the point parks' circle radius
    radius: Vec<f64>,
}

/// The park layers of the packs, in pack order then layer order.
pub struct Parks {
    pub layers: Vec<ParkLayer>,
}

/// Per park layer (in [`Parks::layers`]' order): whether each row has a name, not a generic one;
/// and the (row, id) pairs, sorted by row, of the folded names each row goes by: an outline's
/// name and aliases, a point park's name (ids the same for the same folded name).
pub struct Names<'a> {
    pub named: Vec<&'a [bool]>,
    pub keys: Vec<(&'a [i64], &'a [i64])>,
}

impl Names<'_> {
    fn keys(&self, l: usize, row: usize) -> &[i64] {
        let (rows, ids) = self.keys[l];
        let start = rows.partition_point(|&r| r < row as i64);
        let end = start + rows[start..].partition_point(|&r| r == row as i64);
        &ids[start..end]
    }
}

/// A park found for a point: its layer (position in [`Parks::layers`]) and row.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Found {
    pub layer: usize,
    pub row: usize,
    /// near: the km to the outline or the circle's edge
    pub km: f64,
}

/// Per point: the parks it is within, most significant first, and the parks near it.
#[derive(Clone, Debug, Default)]
pub struct Answer {
    pub within: Vec<Vec<Found>>,
    pub near: Vec<Vec<Found>>,
}

struct Inside<'s> {
    park: &'s str,
    tier: usize,
    area: f64,
    at: Found,
}

/// A park found near a point: its id, tier, place, and whether it is a point park.
type Close<'s> = (&'s str, usize, Found, bool);

/// Keep the nearer row of each park, in the place its first row took.
fn closest<'s>(found: &mut Vec<Close<'s>>, entry: Close<'s>) {
    match found.iter_mut().find(|e| e.0 == entry.0) {
        Some(old) if entry.2.km < old.2.km => *old = entry,
        Some(_) => {}
        None => found.push(entry),
    }
}

fn nan_max(values: impl Iterator<Item = f64>) -> f64 {
    values.fold(f64::NEG_INFINITY, |m, v| {
        if m.is_nan() || v.is_nan() {
            f64::NAN
        } else {
            m.max(v)
        }
    })
}

impl Parks {
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let mut layers = Vec::new();
        for id in cat.layers() {
            let name = cat.name(id);
            let point = match cat.kind(id) {
                Kind::Polygon if name.starts_with(PARKS_POLYGON_PREFIX) => false,
                Kind::Point if name == PARK_POINTS => true,
                _ => continue,
            };
            let column = |field: &str| -> Result<Arc<Vec<f64>>, Error> {
                cat.f64s(id, field)?
                    .ok_or_else(|| Error::Format(format!("layer {:?} has no {field}", cat.key(id))))
            };
            let park = match cat.strs(id, "park")? {
                Some(p) => p,
                None => cat.strs_or_empty(id, "id")?,
            };
            layers.push(ParkLayer {
                layer: id,
                point,
                tier: column("tier")?.iter().map(|&t| t.max(0.0) as usize).collect(),
                area: column("area_km2")?
                    .iter()
                    .map(|&a| if a.is_nan() { f64::INFINITY } else { a })
                    .collect(),
                park,
                radius: if point {
                    column("radius_km")?.to_vec()
                } else {
                    Vec::new()
                },
            });
        }
        Ok((!layers.is_empty()).then_some(Self { layers }))
    }

    /// The parks of each point. `tier_km[t]`: how near a park of tier t counts (the last entry
    /// for any higher tier; 0: never near); `near`: whether to look for parks near at all.
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        near: bool,
        tier_km: &[f64],
        names: &Names<'_>,
    ) -> Result<Answer, Error> {
        let n = lat.len();
        let near_km = |l: &ParkLayer, row: usize| {
            tier_km
                .get(l.tier[row].min(tier_km.len().saturating_sub(1)))
                .copied()
                .unwrap_or(0.0)
        };
        let mut inside: Vec<Vec<Inside<'_>>> = (0..n).map(|_| Vec::new()).collect();
        // park id, tier, place: replaced in place by a nearer row of the same park
        let mut close: Vec<Vec<Close<'_>>> = (0..n).map(|_| Vec::new()).collect();
        for (l, o) in self.layers.iter().enumerate().filter(|(_, o)| !o.point) {
            let polygons = cat.polygons(o.layer)?;
            let named = names.named[l];
            placewise_pack::probe::stage(crate::area::stage::PARKS);
            let (pts, features) = polygons.query_every(lat, lon);
            for (&q, &f) in pts.iter().zip(&features) {
                let (q, row) = (q as usize, f as usize);
                if named[row] && !inside[q].iter().any(|e| e.park == o.park.get(row)) {
                    inside[q].push(Inside {
                        park: o.park.get(row),
                        tier: o.tier[row],
                        area: o.area[row],
                        at: Found {
                            layer: l,
                            row,
                            km: 0.0,
                        },
                    });
                }
            }
            let radius = if o.tier.is_empty() {
                0.0
            } else {
                nan_max((0..o.tier.len()).map(|r| near_km(o, r)))
            };
            placewise_pack::probe::stage(crate::area::stage::PARKS_NEAR);
            if near && radius > 0.0 {
                let (pts, features, km) = polygons.near_boundary(lat, lon, radius);
                for ((&q, &f), &d) in pts.iter().zip(&features).zip(&km) {
                    let row = f as usize;
                    if d <= near_km(o, row) && named[row] {
                        let at = Found { layer: l, row, km: d };
                        closest(&mut close[q as usize], (o.park.get(row), o.tier[row], at, false));
                    }
                }
            }
        }
        placewise_pack::probe::stage(crate::area::stage::PARKS_NEAR);
        if near {
            // per point, the folded names of the outline parks found for it, when first needed
            let mut drawn: Vec<Option<Vec<i64>>> = vec![None; n];
            for (l, pt) in self.layers.iter().enumerate().filter(|(_, o)| o.point) {
                let count = pt.tier.len();
                if count == 0 {
                    continue;
                }
                let index = cat.point_index(pt.layer)?;
                let reach = nan_max((0..count).map(|r| pt.radius[r] + near_km(pt, r)));
                for q in 0..n {
                    for f in index.nearest(lat[q], lon[q], PARK_POINT_NEIGHBOURS.min(count), Some(reach)) {
                        let row = f.index;
                        let edge = f.km - pt.radius[row];
                        let edge = if edge.is_nan() { edge } else { edge.max(0.0) };
                        if !(edge <= near_km(pt, row) && names.named[l][row]) {
                            continue;
                        }
                        let seen = drawn[q].get_or_insert_with(|| {
                            let mut ids: Vec<i64> = inside[q]
                                .iter()
                                .map(|e| e.at)
                                .chain(close[q].iter().filter(|e| !e.3).map(|e| e.2))
                                .flat_map(|at| names.keys(at.layer, at.row).iter().copied())
                                .collect();
                            ids.sort_unstable();
                            ids
                        });
                        if names.keys(l, row).iter().any(|k| seen.binary_search(k).is_ok()) {
                            continue; // an outline pack draws this park
                        }
                        let at = Found {
                            layer: l,
                            row,
                            km: edge,
                        };
                        closest(&mut close[q], (pt.park.get(row), pt.tier[row], at, true));
                    }
                }
            }
        }
        let mut out = Answer::default();
        for (mut ins, mut cl) in inside.into_iter().zip(close) {
            ins.sort_by(|a, b| a.tier.cmp(&b.tier).then(cmp(a.area, b.area)));
            cl.retain(|e| !ins.iter().any(|i| i.park == e.0));
            cl.sort_by(|a, b| cmp(a.2.km, b.2.km).then(a.1.cmp(&b.1)));
            cl.truncate(PARKS_MAX_NEAR);
            out.within.push(ins.into_iter().map(|e| e.at).collect());
            out.near.push(cl.into_iter().map(|e| e.2).collect());
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn at(row: usize, km: f64) -> Found {
        Found { layer: 0, row, km }
    }

    #[test]
    fn closest_keeps_the_nearer_row_in_the_first_rows_place() {
        let mut found = Vec::new();
        closest(&mut found, ("a", 2, at(0, 3.0), false));
        closest(&mut found, ("b", 1, at(1, 2.0), false));
        closest(&mut found, ("a", 2, at(2, 1.0), true));
        closest(&mut found, ("a", 2, at(3, 1.0), false)); // a tie keeps the first
        assert_eq!(found, [("a", 2, at(2, 1.0), true), ("b", 1, at(1, 2.0), false)]);
    }

    #[test]
    fn names_give_each_rows_keys() {
        let (rows, ids) = ([0i64, 2, 2, 5], [7i64, 1, 3, 9]);
        let names = Names {
            named: vec![&[true; 6]],
            keys: vec![(&rows, &ids)],
        };
        assert_eq!(names.keys(0, 2), [1, 3]);
        assert_eq!(names.keys(0, 5), [9]);
        assert!(names.keys(0, 1).is_empty() && names.keys(0, 9).is_empty());
    }

    #[test]
    fn nan_max_is_nan_with_any_nan() {
        assert_eq!(nan_max([1.0, 3.0, 2.0].into_iter()), 3.0);
        assert!(nan_max([1.0, f64::NAN, 2.0].into_iter()).is_nan());
    }
}
