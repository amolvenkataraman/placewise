//! What the per-country naming rules share (placewise.engine.naming._common): polygon lookups
//! that reach the shore, GeoNames places inside a boundary, and the per-point answer.

use placewise_pack::{Container, Error};

use super::{Make, Named, Pick};
use crate::admin::pick;
use crate::answer::{Cities as CitiesAnswer, Rule};
use crate::catalog::{Catalog, LayerId, best_per_query};
use crate::cities::Cities;

/// Feature pairs measured exactly per block of points (bounded memory).
const PAIRS_PER_BLOCK: usize = 4_000_000;

/// (feature or -1, rule) per point: the containing feature ("polygon"), else the one whose
/// boundary is nearest within snap_km ("nearest"), for shapes clipped to the shoreline.
pub fn polygon<C: Container>(
    cat: &Catalog<C>,
    key: LayerId,
    lat: &[f64],
    lon: &[f64],
    snap_km: f64,
) -> Result<(Vec<i64>, Vec<Rule>), Error> {
    let layer = cat.polygons(key)?;
    let mut rows = layer.query(lat, lon, true);
    let mut rule: Vec<Rule> = rows
        .iter()
        .map(|&r| if r >= 0 { Rule::Polygon } else { Rule::None })
        .collect();
    let miss: Vec<usize> = (0..rows.len()).filter(|&i| rows[i] < 0).collect();
    if !miss.is_empty() && snap_km > 0.0 {
        let (ml, mo) = pick(lat, lon, &miss);
        let (q, f, d) = near_features(cat, key, &ml, &mo, snap_km)?;
        let best = best_per_query(&q, &d, miss.len());
        for (j, &b) in best.iter().enumerate() {
            if b >= 0 {
                rows[miss[j]] = f[b as usize];
                rule[miss[j]] = Rule::Nearest;
            }
        }
    }
    Ok((rows, rule))
}

/// The cosine of a latitude in degrees, never below 0.01 (the longitude widening of a box).
fn cos_floor(lat_deg: f64) -> f64 {
    libm::cos(lat_deg.to_radians()).max(0.01)
}

fn in_lon(x: f64, west: f64, east: f64, w: f64) -> bool {
    if west > east {
        x >= west - w || x <= east + w // crosses the antimeridian
    } else {
        x >= west - w && x <= east + w
    }
}

/// (point, feature, km) for features whose boundary is within km of each point: bounding boxes
/// first, then the few candidates measured exactly.
pub(crate) fn near_features<C: Container>(
    cat: &Catalog<C>,
    key: LayerId,
    lat: &[f64],
    lon: &[f64],
    km: f64,
) -> Result<(Vec<i64>, Vec<i64>, Vec<f64>), Error> {
    let boxes = cat.bboxes(key)?;
    let dlat = km / 111.0;
    let (mut q, mut f) = (Vec::new(), Vec::new());
    let step = (PAIRS_PER_BLOCK / boxes.len().max(1)).max(1);
    let layer = cat.polygons(key)?;
    // the boxes pick the candidates by where the point is: an area probe checks every border
    layer.probe_near(lat, lon, km);
    let (mut qa, mut fa, mut da) = (Vec::new(), Vec::new(), Vec::new());
    for s in (0..lat.len()).step_by(step) {
        q.clear();
        f.clear();
        for i in s..(s + step).min(lat.len()) {
            let (y, x) = (lat[i], lon[i]);
            let w = dlat / cos_floor(y.abs());
            for (j, &[south, west, north, east]) in boxes.iter().enumerate() {
                if y >= south - dlat && y <= north + dlat && in_lon(x, west, east, w) {
                    q.push(i);
                    f.push(j as i64);
                }
            }
        }
        let (ql, qo) = pick(lat, lon, &q);
        let d = layer.nearest_edge_km_within(&ql, &qo, &f, Some(km))?;
        for ((&i, &fe), dd) in q.iter().zip(&f).zip(d) {
            if dd <= km {
                qa.push(i as i64);
                fa.push(fe);
                da.push(dd);
            }
        }
    }
    Ok((qa, fa, da))
}

/// Per point, whether it lies within km (roughly, never too strict) of the bounding box of its
/// feature `rows[i]` (false where -1): the cheap test before an exact distance.
pub fn near_bbox(boxes: &[[f64; 4]], rows: &[i64], lat: &[f64], lon: &[f64], km: f64) -> Vec<bool> {
    let dlat = km / 110.0;
    // an area probe: the test must come out the same everywhere in the area
    placewise_pack::probe::check(lat, lon, |at, region, _| {
        let [s, _, n, _] = region.degrees();
        let low = if s <= 0.0 && n >= 0.0 {
            0.0
        } else {
            s.abs().min(n.abs())
        };
        let high = s.abs().max(n.abs());
        let narrow = dlat / cos_floor((low + dlat).min(89.9));
        let wide = dlat / cos_floor((high + dlat).min(89.9));
        for &i in at {
            let Ok(r) = usize::try_from(rows[i]) else { continue };
            if !crate::area::box_decided(region, boxes[r], dlat, narrow, wide) {
                return Err("near a feature's box".into());
            }
        }
        Ok(())
    });
    rows.iter()
        .enumerate()
        .map(|(i, &r)| {
            if r < 0 {
                return false;
            }
            let [south, west, north, east] = boxes[r as usize];
            let w = dlat / cos_floor((lat[i].abs() + dlat).min(89.9));
            lat[i] >= south - dlat && lat[i] <= north + dlat && in_lon(lon[i], west, east, w)
        })
        .collect()
}

/// `rows` (one per point) set to -1 where the point is farther than km from that feature's
/// boundary, and each point's km to it (inf for none).
pub fn within<C: Container>(
    cat: &Catalog<C>,
    key: LayerId,
    lat: &[f64],
    lon: &[f64],
    rows: &[i64],
    km: f64,
) -> Result<(Vec<i64>, Vec<f64>), Error> {
    let near = near_bbox(&cat.bboxes(key)?, rows, lat, lon, km);
    let mut out: Vec<i64> = rows
        .iter()
        .zip(&near)
        .map(|(&r, &n)| if n { r } else { -1 })
        .collect();
    let group: Vec<usize> = (0..out.len()).filter(|&i| out[i] >= 0).collect();
    let mut dist = vec![f64::INFINITY; out.len()];
    if !group.is_empty() {
        let (gl, go) = pick(lat, lon, &group);
        let feats: Vec<i64> = group.iter().map(|&i| out[i]).collect();
        // at any distance: an area probe proves the side of km itself (the distance to an edge
        // moves by no more than the point does)
        let layer = cat.polygons(key)?;
        let d = placewise_pack::probe::quiet(|| layer.nearest_edge_km(&gl, &go, &feats))?;
        for (&i, dd) in group.iter().zip(d) {
            placewise_pack::probe::check(&lat[i..=i], &lon[i..=i], |_, region, _| {
                let r = crate::margins::spread(region) + 1e-6;
                if dd - r > km || dd + r <= km {
                    Ok(())
                } else {
                    Err(format!("the area may come within {km} km of a boundary"))
                }
            });
            dist[i] = dd;
            if dd > km {
                out[i] = -1;
            }
        }
    }
    Ok((out, dist))
}

/// Per point (positions `pts` of the batch, nearest-first candidates in `c`), the nearest
/// GeoNames candidate within max_km whose point lies in the point's own `feature` of layer
/// `key`, whose feature code isn't excluded and whose name `skip(j, name)` doesn't drop.
#[allow(clippy::too_many_arguments)]
pub fn geonames_inside<C: Container>(
    cat: &Catalog<C>,
    cities: &Cities,
    (lat, lon): (&[f64], &[f64]),
    key: LayerId,
    pts: &[usize],
    feature: &[i64],
    c: &CitiesAnswer,
    max_km: f64,
    excluded: &[String],
    mut skip: impl FnMut(usize, &str) -> bool,
) -> Result<Vec<i64>, Error> {
    let k = c.local.len() / c.city.len().max(1);
    let mut out = vec![-1i64; pts.len()];
    let eligible = |r: usize| !excluded.iter().any(|e| e == cities.feature_code.get(r));
    let mut ask: Vec<(usize, usize)> = Vec::new();
    for (j, &p) in pts.iter().enumerate() {
        if feature[j] < 0 {
            continue;
        }
        for s in 0..k {
            let (r, km) = (c.local[p * k + s], c.local_km[p * k + s]);
            if r >= 0 && km <= max_km && eligible(r as usize) {
                ask.push((j, s));
            }
        }
    }
    let rows: Vec<usize> = ask
        .iter()
        .map(|&(j, s)| c.local[pts[j] * k + s] as usize)
        .collect();
    let inside = if rows.is_empty() {
        Vec::new()
    } else {
        cities.inside(cat, key, &rows)?
    };
    let names = cat.strs_or_empty(cities.layer, "name")?;
    for ((&(j, _), &r), f) in ask.iter().zip(&rows).zip(inside) {
        if out[j] >= 0 || f != feature[j] {
            continue;
        }
        if !skip(j, names.get(r)) {
            out[j] = r as i64;
        }
    }
    // an area probe: the place found (or none) is every point's: it stays within max_km and
    // among the nearest read, and every other eligible place in the feature is farther everywhere
    for (j, &p) in pts.iter().enumerate() {
        if feature[j] < 0 {
            continue;
        }
        let _s = crate::margins::Stage::set(crate::area::stage::LOCAL);
        placewise_pack::probe::check(&lat[p..=p], &lon[p..=p], |_, region, limits| {
            let all = cities.spans(
                cat,
                region,
                limits,
                crate::consts::CITY_RADIUS_KM.max(max_km),
                None,
            )?;
            let near: Vec<&crate::margins::Span> = all
                .iter()
                .filter(|s| s.lo <= max_km && eligible(s.row) && s.row as i64 != out[j])
                .collect();
            let rows: Vec<usize> = near.iter().map(|s| s.row).collect();
            let inside = if rows.is_empty() {
                Vec::new()
            } else {
                cities.inside(cat, key, &rows).map_err(|e| e.to_string())?
            };
            let rivals = near
                .iter()
                .zip(inside)
                .filter(|(s, f)| *f == feature[j] && !skip(j, names.get(s.row)));
            let Ok(w) = usize::try_from(out[j]) else {
                return match rivals.map(|(s, _)| s.row).next() {
                    None => Ok(()),
                    Some(r) => Err(format!("local: place {r} may be within {max_km} km")),
                };
            };
            let me = all
                .iter()
                .find(|s| s.row == w)
                .ok_or("local: the place is out of reach")?;
            let others = all.iter().filter(|s| s.row != w).map(|s| s.lo);
            // the list read holds the k nearest within CITY_RADIUS_KM
            let reach = max_km.min(crate::consts::CITY_RADIUS_KM);
            if me.hi > reach || !crate::margins::stays_listed(me.hi, k, others) {
                return Err(format!("local: place {w} may be beyond {max_km} km or unlisted"));
            }
            for (s, _) in rivals {
                if !crate::margins::clearly_below(me.hi, s.lo) {
                    return Err(format!("local: place {} may be nearer than {w}", s.row));
                }
            }
            Ok(())
        });
    }
    Ok(out)
}

/// GeoNames' notable cities whose point lies in the locality's or city's own feature of layer
/// `key` are that place, not "near" it (New York City in New York): dropped from `c.notable`.
pub fn skip_near<C: Container>(
    cat: &Catalog<C>,
    cities: &Cities,
    key: LayerId,
    c: &mut CitiesAnswer,
    pts: &[usize],
    locality: &[i64],
    city: &[i64],
) -> Result<(), Error> {
    let k = c.k_notable;
    let at: Vec<(usize, usize)> = pts
        .iter()
        .enumerate()
        .flat_map(|(j, &p)| (0..k).map(move |s| (j, p * k + s)))
        .filter(|&(_, x)| c.notable[x] >= 0)
        .collect();
    if at.is_empty() {
        return Ok(());
    }
    let rows: Vec<usize> = at.iter().map(|&(_, x)| c.notable[x] as usize).collect();
    for (&(j, x), f) in at.iter().zip(cities.inside(cat, key, &rows)?) {
        if f >= 0 && (f == locality[j] || f == city[j]) {
            c.notable[x] = -1;
        }
    }
    Ok(())
}

/// The layer's population column, None for nulls and when it has none.
pub fn population<C: Container>(cat: &Catalog<C>, key: LayerId) -> Result<Vec<Option<f64>>, Error> {
    if !cat.has_field(key, "population") {
        return Ok(vec![None; cat.count(key)]);
    }
    (0..cat.count(key))
        .map(|r| cat.number(key, "population", r))
        .collect()
}

/// A Place's name as the makers give it: its `name`, else its id.
pub fn place_name<C: Container>(cat: &Catalog<C>, key: LayerId, row: usize) -> Result<String, Error> {
    let name = cat.strs_or_empty(key, "name")?;
    let n = name.get(row);
    if !n.is_empty() {
        return Ok(n.to_string());
    }
    Ok(cat.strs_or_empty(key, "id")?.get(row).to_string())
}

impl Named {
    /// Point i's `field` is row `row` of layer `key` (none where -1).
    pub fn put(&mut self, field: usize, i: usize, key: LayerId, row: i64, rule: Rule, make: Make) {
        self.fields[field][i] = (row >= 0).then_some(Pick {
            layer: key,
            row: row as usize,
            make,
            rule,
        });
    }
}
