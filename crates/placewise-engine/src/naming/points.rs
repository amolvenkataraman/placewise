//! Named points that sit inside a country pack's polygons: CGNDB's populated places inside
//! census subdivisions (placewise.engine.naming._points).

use std::sync::Mutex;

use placewise_pack::{Container, Error, probe};

use super::Tables;
use super::common::rows_within;
use crate::admin::pick;
use crate::catalog::{Catalog, LayerId};
use crate::index::padded;
use crate::margins::{Candidates, Usable, pick_holds};

pub struct NamedPoints {
    pub key: LayerId,
    polygons: LayerId,
    locality_ok: Vec<bool>,
    sublocality_ok: Vec<bool>,
    radius: Vec<f64>,
    candidates: usize,
    inside: Mutex<Vec<i64>>,
}

impl NamedPoints {
    pub fn new<C: Container>(
        cat: &Catalog<C>,
        t: &Tables,
        key: LayerId,
        polygons: LayerId,
    ) -> Result<Self, Error> {
        let generic = cat.strs_or_empty(key, "generic")?;
        let flags = |terms: &[String]| generic.rows_where(|g| terms.iter().any(|x| x == g));
        let scale: Vec<f64> = match cat.f64s(key, "scale")? {
            Some(s) => s.to_vec(),
            None => vec![0.0; cat.count(key)],
        };
        let last = t.cgndb_sublocality_km.last().map_or(0.0, |&(_, km)| km);
        let radius = scale
            .iter()
            .map(|&s| {
                // the first (largest) threshold the scale reaches
                t.cgndb_sublocality_km
                    .iter()
                    .find(|&&(at_least, _)| s >= at_least)
                    .map_or(last, |&(_, km)| km)
            })
            .collect();
        Ok(Self {
            key,
            polygons,
            locality_ok: flags(&t.cgndb_locality_terms),
            sublocality_ok: flags(&t.cgndb_sublocality_terms),
            radius,
            candidates: t.cgndb_candidates.min(cat.count(key).max(1)),
            inside: Mutex::new(vec![-2; cat.count(key)]),
        })
    }

    /// The polygon each point row lies in (-1: none), asked once per row.
    fn inside<C: Container>(&self, cat: &Catalog<C>, rows: &[usize]) -> Result<Vec<i64>, Error> {
        let mut cache = self
            .inside
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        let mut todo: Vec<usize> = rows.iter().copied().filter(|&r| cache[r] == -2).collect();
        todo.sort_unstable();
        todo.dedup();
        if !todo.is_empty() {
            let coords = cat.coords(self.key)?;
            let (tl, to) = pick(&coords.lat, &coords.lon, &todo);
            for (&r, f) in todo
                .iter()
                .zip(cat.polygons(self.polygons)?.query(&tl, &to, true))
            {
                cache[r] = f;
            }
        }
        Ok(rows.iter().map(|&r| cache[r]).collect())
    }

    /// (rows, km, usable) of each point's nearest candidates within max_km: usable where `ok`
    /// for that row's kind and inside the point's own `feature`.
    #[allow(clippy::type_complexity)]
    fn candidates<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        feature: &[i64],
        ok: &[bool],
        max_km: f64,
    ) -> Result<Vec<Vec<(usize, f64, bool)>>, Error> {
        let index = cat.point_index(self.key)?;
        let mut out = Vec::with_capacity(lat.len());
        let mut ask = Vec::new();
        for i in 0..lat.len() {
            let (rows, km) = padded(
                // an area probe proves what is picked of them itself (prove)
                probe::quiet(|| index.nearest(lat[i], lon[i], self.candidates, Some(max_km))),
                self.candidates,
            );
            let row: Vec<(usize, f64, bool)> = rows
                .iter()
                .zip(&km)
                .map(|(&r, &d)| {
                    let safe = r.max(0) as usize;
                    (safe, d, r >= 0 && ok[safe] && feature[i] >= 0)
                })
                .collect();
            for (s, c) in row.iter().enumerate() {
                if c.2 {
                    ask.push((i, s));
                }
            }
            out.push(row);
        }
        if !ask.is_empty() {
            let rows: Vec<usize> = ask.iter().map(|&(i, s)| out[i][s].0).collect();
            for (&(i, s), f) in ask.iter().zip(self.inside(cat, &rows)?) {
                out[i][s].2 = f == feature[i];
            }
        }
        Ok(out)
    }

    /// For an area probe: the row `found` (-1: none) is picked at every point of the area, all
    /// in the same `feature`. `reach(row)`: the km within which a row of kind `ok` in the feature
    /// may be picked, the deepest inside it winning (None: never).
    #[allow(clippy::too_many_arguments)]
    fn prove<C: Container>(
        &self,
        cat: &Catalog<C>,
        (lat, lon): (f64, f64),
        feature: i64,
        ok: &[bool],
        max_km: f64,
        found: i64,
        mut reach: impl FnMut(usize) -> Option<f64>,
    ) -> Result<(), Error> {
        if feature < 0 {
            return Ok(()); // no row is in it
        }
        let index = cat.point_index(self.key)?;
        probe::check(&[lat], &[lon], |_, region, limits| {
            let c = Candidates {
                k: self.candidates,
                km: max_km,
                within: |y, x, d| rows_within(&index, y, x, d),
            };
            pick_holds(region, limits, &c, usize::try_from(found).ok(), |r| {
                if !ok[r] || self.inside(cat, &[r]).map_err(|e| e.to_string())? != [feature] {
                    return Ok(None);
                }
                Ok(reach(r).map(|reach| Usable { tier: 0, reach }))
            })
            .map_err(|why| format!("named points: {why}"))
        });
        Ok(())
    }

    /// Per point, the nearest settlement within cgndb_locality_km inside its `feature`; -1 for none.
    pub fn locality<C: Container>(
        &self,
        cat: &Catalog<C>,
        t: &Tables,
        lat: &[f64],
        lon: &[f64],
        feature: &[i64],
    ) -> Result<Vec<i64>, Error> {
        let km = t.cgndb_locality_km;
        let found = self.candidates(cat, lat, lon, feature, &self.locality_ok, km)?;
        let out: Vec<i64> = found
            .iter()
            .map(|row| row.iter().find(|c| c.2).map_or(-1, |c| c.0 as i64))
            .collect();
        for i in 0..lat.len() {
            let at = (lat[i], lon[i]);
            self.prove(cat, at, feature[i], &self.locality_ok, km, out[i], |_| Some(km))?;
        }
        Ok(out)
    }

    /// Per point, the neighbourhood inside its `feature` whose reach (by its scale) the point is
    /// deepest inside; skip(i, name) drops a name. -1 for none.
    pub fn sublocality<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        feature: &[i64],
        mut skip: impl FnMut(usize, &str) -> bool,
    ) -> Result<Vec<i64>, Error> {
        let reach = self.radius.iter().copied().fold(0.0, f64::max);
        let found = self.candidates(cat, lat, lon, feature, &self.sublocality_ok, reach)?;
        let names = cat.strs_or_empty(self.key, "name")?;
        let mut out = vec![-1i64; lat.len()];
        for (i, row) in found.iter().enumerate() {
            let mut depth: Vec<(f64, usize)> = row
                .iter()
                .filter(|c| c.2 && c.1 <= self.radius[c.0])
                .map(|c| (c.1 / self.radius[c.0], c.0))
                .collect();
            depth.sort_by(|a, b| a.0.total_cmp(&b.0)); // stable: nearer first on a tie
            if let Some(&(_, r)) = depth.iter().find(|&&(_, r)| !skip(i, names.get(r))) {
                out[i] = r as i64;
            }
        }
        for i in 0..lat.len() {
            let at = (lat[i], lon[i]);
            let usable = |r: usize| (!skip(i, names.get(r))).then_some(self.radius[r]);
            self.prove(cat, at, feature[i], &self.sublocality_ok, reach, out[i], usable)?;
        }
        Ok(out)
    }
}
