//! Water: the sea or lake a point is on, and the sea, lake or river beside it
//! (placewise.engine._nearby.water; docs/water.md).
//!
//! Reads the `marine`, `lakes`, `reservoirs` and `rivers` layers of the first pack that has each.
//! Reservoirs are read exactly like lakes, after them.
//!
//! - On a lake: inside its outline and at least LAKE_SHORE_MARGIN_KM (by the row's `source`)
//!   from its shore; the distance and nearest point are the shore's (the lake's own, where
//!   another lake's shore is nearer: a lake on an island, with no nearest point).
//! - On the sea: in no country polygon, at least SEA_SHORE_MARGIN_KM from the nearest country,
//!   inside a marine polygon (else the one whose edge is within MARINE_SNAP_KM: snapped); the
//!   distance and nearest point are the coast's.
//! - Near, for points on neither: per layer, the feature whose edge is nearest within reach (a
//!   lake's reach by its area, LAKE_NEAR_KM; SEA_NEAR_KM; RIVER_NEAR_KM).

use placewise_pack::probe;
use placewise_pack::{Container, Error};

use crate::answer::{Coast, Rule};
use crate::catalog::{Catalog, LayerId, best_per_query};
use crate::consts::{
    COUNTRIES, ELEVATION, ELEVATION_NULL_BELOW_M, LAKE_LAYERS, LAKE_NEAR_KM, LAKE_SHORE_MARGIN_DEFAULT_KM,
    LAKE_SHORE_MARGIN_KM, MARINE, MARINE_SNAP_KM, RIVER_NEAR_KM, RIVERS, SEA_NEAR_KM, SEA_SHORE_MARGIN_KM,
    SEA_SURFACE_M,
};

/// A lake layer (lakes, reservoirs) and its per-row values.
struct Lakes {
    layer: LayerId,
    /// how far inside its shore a point must be to be on it
    margin: Vec<f64>,
    /// the surface in metres above sea level (NaN: unknown)
    surface: Vec<f64>,
    /// how close its shore must be to count as near
    near_km: Vec<f64>,
}

/// The water layers of the packs.
pub struct Water {
    marine: Option<LayerId>,
    lakes: Vec<Lakes>,
    rivers: Option<LayerId>,
}

/// Per point: the water body it is on (layer None: none), and per layer the one beside it.
#[derive(Clone, Debug, Default)]
pub struct Answer {
    pub layer: Vec<Option<LayerId>>,
    pub row: Vec<i64>,
    /// the distance to the shore or coast
    pub km: Vec<f64>,
    /// the nearest point of that shore (NaN, NaN: none)
    pub at: Vec<(f64, f64)>,
    /// a sea found by its edge within MARINE_SNAP_KM, not by its outline
    pub snapped: Vec<bool>,
    /// the water's surface in metres above sea level (NaN: unknown)
    pub surface: Vec<f64>,
    /// (layer, row and km per point: -1 and inf where none), lakes, reservoirs, marine, rivers
    pub near: Vec<(LayerId, Vec<i64>, Vec<f64>)>,
}

impl Water {
    /// The water layers (None when no pack has any).
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let mut lakes = Vec::new();
        for name in LAKE_LAYERS {
            if let Some(layer) = cat.first(name) {
                lakes.push(Lakes::new(cat, layer)?);
            }
        }
        let (marine, rivers) = (cat.first(MARINE), cat.first(RIVERS));
        if marine.is_none() && rivers.is_none() && lakes.is_empty() {
            return Ok(None);
        }
        Ok(Some(Self {
            marine,
            lakes,
            rivers,
        }))
    }

    /// Whether the sea is answered (a marine layer); it reads the nearest country's border of
    /// every point outside the country polygons.
    pub fn has_sea(&self) -> bool {
        self.marine.is_some()
    }

    /// The water of each point. `cmode`: how its country was found (the sea only where not
    /// inside one); `water_km`, `water_at`: the nearest country's boundary where already known
    /// (far offshore; inf elsewhere); `coast`: the nearest country border at any distance where
    /// it was measured (empty: nowhere). `near`: the water beside points on none (`Answer::near`),
    /// which only `near` reads; without it, none is searched.
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        cmode: &[Rule],
        water_km: &[f64],
        water_at: &[(f64, f64)],
        coast: &[Option<Coast>],
        near: bool,
    ) -> Result<Answer, Error> {
        let n = lat.len();
        let mut a = Answer {
            layer: vec![None; n],
            row: vec![-1; n],
            km: vec![f64::NAN; n],
            at: vec![(f64::NAN, f64::NAN); n],
            snapped: vec![false; n],
            surface: vec![f64::NAN; n],
            near: Vec::new(),
        };
        for lakes in &self.lakes {
            lakes.on(cat, &mut a, lat, lon)?;
        }
        self.on_sea(cat, &mut a, lat, lon, cmode, water_km, water_at, coast)?;
        let rest: Vec<usize> = (0..n).filter(|&i| a.layer[i].is_none()).collect();
        if rest.is_empty() || !near {
            return Ok(a);
        }
        let lake_km = LAKE_NEAR_KM.iter().map(|&(_, km)| km).fold(0.0, f64::max);
        let mut searches: Vec<(LayerId, f64, Option<&[f64]>)> = self
            .lakes
            .iter()
            .map(|l| (l.layer, lake_km, Some(&l.near_km[..])))
            .collect();
        searches.extend(self.marine.map(|m| (m, SEA_NEAR_KM, None)));
        searches.extend(self.rivers.map(|r| (r, RIVER_NEAR_KM, None)));
        let (rl, ro) = crate::admin::pick(lat, lon, &rest);
        // only `near` reads these
        probe::stage(crate::area::stage::WATER_NEAR);
        for (layer, radius, limit) in searches {
            let (q, f, d) = cat.polygons(layer)?.near_boundary(&rl, &ro, radius);
            let keep: Vec<usize> = (0..q.len())
                .filter(|&j| limit.is_none_or(|l| d[j] <= l[f[j] as usize]))
                .collect();
            let q: Vec<i64> = keep.iter().map(|&j| q[j]).collect();
            let d: Vec<f64> = keep.iter().map(|&j| d[j]).collect();
            let (mut rows, mut kms) = (vec![-1i64; n], vec![f64::INFINITY; n]);
            for (j, b) in best_per_query(&q, &d, rest.len()).into_iter().enumerate() {
                if b >= 0 {
                    (rows[rest[j]], kms[rest[j]]) = (f[keep[b as usize]], d[b as usize]);
                }
            }
            a.near.push((layer, rows, kms));
        }
        Ok(a)
    }

    fn on_sea<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
        cmode: &[Rule],
        water_km: &[f64],
        water_at: &[(f64, f64)],
        coast: &[Option<Coast>],
    ) -> Result<(), Error> {
        let (Some(marine), Some(countries)) = (self.marine, cat.first(COUNTRIES)) else {
            return Ok(());
        };
        let cand: Vec<usize> = (0..lat.len())
            .filter(|&i| cmode[i] != Rule::Polygon && a.layer[i].is_none())
            .collect();
        if cand.is_empty() {
            return Ok(());
        }
        let mut km: Vec<f64> = cand.iter().map(|&i| water_km[i]).collect();
        let mut at: Vec<(f64, f64)> = cand.iter().map(|&i| water_at[i]).collect();
        for (j, &i) in cand.iter().enumerate() {
            if let (false, Some(c)) = (km[j].is_finite(), coast.get(i).copied().flatten()) {
                // the same search, made once already
                (km[j], at[j]) = (c.km, c.at);
            }
        }
        let todo: Vec<usize> = (0..cand.len()).filter(|&j| !km[j].is_finite()).collect();
        if !todo.is_empty() {
            let pts: Vec<usize> = todo.iter().map(|&j| cand[j]).collect();
            let (tl, to) = crate::admin::pick(lat, lon, &pts);
            // at any distance: an area probe proves the margin itself (below)
            let polygons = cat.polygons(countries)?;
            let near = probe::quiet(|| polygons.nearest_boundary(&tl, &to, None));
            for (t, &j) in todo.iter().enumerate() {
                (km[j], at[j]) = (near.km[t], (near.lat[t], near.lon[t]));
            }
        }
        for (j, &i) in cand.iter().enumerate() {
            margin_holds(lat, lon, i, km[j], SEA_SHORE_MARGIN_KM, "the coast");
        }
        let keep: Vec<usize> = (0..cand.len())
            .filter(|&j| km[j] >= SEA_SHORE_MARGIN_KM)
            .collect();
        let sea: Vec<usize> = keep.iter().map(|&j| cand[j]).collect();
        let (sl, so) = crate::admin::pick(lat, lon, &sea);
        let polygons = cat.polygons(marine)?;
        let mut row = polygons.query(&sl, &so, true);
        let mut snapped = vec![false; sea.len()];
        let miss: Vec<usize> = (0..sea.len()).filter(|&s| row[s] < 0).collect();
        if !miss.is_empty() {
            let (ml, mo) = (
                miss.iter().map(|&s| sl[s]).collect::<Vec<_>>(),
                miss.iter().map(|&s| so[s]).collect::<Vec<_>>(),
            );
            let (q, f, d) = polygons.near_boundary(&ml, &mo, MARINE_SNAP_KM);
            for (m, b) in best_per_query(&q, &d, miss.len()).into_iter().enumerate() {
                if b >= 0 {
                    row[miss[m]] = f[b as usize];
                    snapped[miss[m]] = true;
                }
            }
        }
        for (s, &i) in sea.iter().enumerate() {
            if row[s] >= 0 {
                let j = keep[s];
                a.layer[i] = Some(marine);
                (a.row[i], a.km[i], a.at[i]) = (row[s], km[j], at[j]);
                (a.snapped[i], a.surface[i]) = (snapped[s], SEA_SURFACE_M);
            }
        }
        Ok(())
    }
}

impl Lakes {
    fn new<C: Container>(cat: &Catalog<C>, layer: LayerId) -> Result<Self, Error> {
        let n = cat.count(layer);
        let margin = match cat.strs(layer, "source")? {
            Some(s) => s
                .iter()
                .map(|src| {
                    LAKE_SHORE_MARGIN_KM
                        .iter()
                        .find(|(k, _)| *k == src)
                        .map_or(LAKE_SHORE_MARGIN_DEFAULT_KM, |&(_, km)| km)
                })
                .collect(),
            None => vec![LAKE_SHORE_MARGIN_DEFAULT_KM; n],
        };
        let surface = match cat.f64s(layer, ELEVATION)? {
            Some(e) => e
                .iter()
                .map(|&m| if m < ELEVATION_NULL_BELOW_M { f64::NAN } else { m })
                .collect(),
            None => vec![f64::NAN; n],
        };
        let area = cat
            .f64s(layer, "area_km2")?
            .map_or_else(|| vec![0.0; n], |a| a.to_vec());
        let mut bands = LAKE_NEAR_KM;
        bands.sort_by(|a, b| a.0.total_cmp(&b.0));
        let near_km = area
            .iter()
            .map(|&a| {
                bands
                    .iter()
                    .rfind(|&&(min, _)| a >= min)
                    .map_or(0.0, |&(_, km)| km)
            })
            .collect();
        Ok(Self {
            layer,
            margin,
            surface,
            near_km,
        })
    }

    /// The points on none yet that are on one of these lakes.
    fn on<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<(), Error> {
        let todo: Vec<usize> = (0..lat.len()).filter(|&i| a.layer[i].is_none()).collect();
        if cat.count(self.layer) == 0 || todo.is_empty() {
            return Ok(());
        }
        let polygons = cat.polygons(self.layer)?;
        let (tl, to) = crate::admin::pick(lat, lon, &todo);
        let found = polygons.query(&tl, &to, true);
        let (hit, row): (Vec<usize>, Vec<i64>) = todo
            .iter()
            .zip(&found)
            .filter(|(_, f)| **f >= 0)
            .map(|(&i, &f)| (i, f))
            .unzip();
        if hit.is_empty() {
            return Ok(());
        }
        let (hl, ho) = crate::admin::pick(lat, lon, &hit);
        // at any distance: an area probe proves the margin itself (margin_holds)
        let shore = probe::quiet(|| polygons.nearest_boundary(&hl, &ho, None));
        for (j, &i) in hit.iter().enumerate() {
            let r = row[j];
            let (km, at) = if shore.feature[j] == r {
                (shore.km[j], (shore.lat[j], shore.lon[j]))
            } else {
                // another lake's shore is nearer (a lake on an island)
                let km = probe::quiet(|| polygons.nearest_edge_km(&[lat[i]], &[lon[i]], &[r]))?[0];
                (km, (f64::NAN, f64::NAN))
            };
            margin_holds(lat, lon, i, km, self.margin[r as usize], "the shore");
            if km >= self.margin[r as usize] {
                a.layer[i] = Some(self.layer);
                (a.row[i], a.km[i], a.at[i]) = (r, km, at);
                a.surface[i] = self.surface[r as usize];
            }
        }
        Ok(())
    }
}

/// For an area probe: a point `km` from a shore (the distance to it moves by no more than the
/// point does) is on the same side of `margin` everywhere in the area.
fn margin_holds(lat: &[f64], lon: &[f64], i: usize, km: f64, margin: f64, what: &str) {
    probe::check(&lat[i..=i], &lon[i..=i], |_, region, _| {
        let r = crate::margins::spread(region) + 1e-6;
        if km - r >= margin || km + r < margin {
            Ok(())
        } else {
            Err(format!("the area may come within {margin} km of {what}"))
        }
    });
}
