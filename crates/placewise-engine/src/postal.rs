//! World postcodes: Result.postal outside the country packs, from the `postal` points of
//! world-postal or of the regional postal packs (placewise.engine._nearby.postal; docs/postal.md).
//!
//! A point gets the code of the nearest postcode point of its own country within that point's
//! reach (`reach_km`, sized from how densely the country's points lie); in a country with a
//! single code, that code wherever the point is. The codes are points, not areas, so the answer
//! is always NEAR, at the distance to the code's point.

use std::collections::BTreeMap;

use placewise_pack::probe::{self, Limits, Region};
use placewise_pack::sphere::haversine_km;
use placewise_pack::{Container, Error, Kind};

use crate::catalog::{Catalog, LayerId};
use crate::consts::{POSTAL, POSTAL_NEIGHBOURS};
use crate::margins::{self, clearly_below};

/// Every pack's `postal` point layer: world-postal's, or those of the regional postal packs the
/// planner splits it into (asia-postal, jpn-postal ...), each holding whole countries. A point is
/// answered from the first layer holding its country.
pub struct Postal {
    pub parts: Vec<Part>,
}

/// One pack's `postal` layer.
pub struct Part {
    pub layer: LayerId,
    /// per row, the code of its country string (rows of one country share it)
    country: Vec<u32>,
    reach: Vec<f64>,
    /// country code -> the farthest any of its codes reaches
    max_reach: BTreeMap<u32, f64>,
    /// country string -> its code
    code_of: BTreeMap<String, u32>,
    /// country code -> the row of its only primary postcode
    only: BTreeMap<u32, usize>,
}

/// Whether `id` is a postal layer the engine answers from: a non-empty point layer named
/// `postal` with `reach_km` (results/makers.rs makes its Places).
pub fn is_postal<C: Container>(cat: &Catalog<C>, id: LayerId) -> bool {
    cat.name(id) == POSTAL
        && *cat.kind(id) == Kind::Point
        && cat.count(id) > 0
        && cat.has_field(id, "reach_km")
}

/// Per point, the postcode answering it: its layer and row (-1: none) and the distance to it.
pub struct Answer {
    pub layer: Vec<Option<LayerId>>,
    pub row: Vec<i64>,
    pub km: Vec<f64>,
}

impl Postal {
    /// Every postal layer (is_postal), in catalogue order; None when there is none.
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let layers: Vec<LayerId> = cat.layers().filter(|&id| is_postal(cat, id)).collect();
        let parts = layers
            .into_iter()
            .map(|layer| Part::new(cat, layer))
            .collect::<Result<Vec<_>, _>>()?;
        Ok((!parts.is_empty()).then_some(Self { parts }))
    }

    /// The postcode of each point with `todo` set, from the first layer holding its country
    /// (`iso2`: the country whose codes each point takes, [`crate::admin::Admin::postal_country`]).
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        iso2: &[&str],
        todo: &[bool],
    ) -> Result<Answer, Error> {
        let n = lat.len();
        let mut out = Answer {
            layer: vec![None; n],
            row: vec![-1; n],
            km: vec![f64::INFINITY; n],
        };
        let mut left = todo.to_vec();
        for part in &self.parts {
            let mine: Vec<bool> = (0..n)
                .map(|i| left[i] && part.code_of.contains_key(iso2[i]))
                .collect();
            if !mine.contains(&true) {
                continue;
            }
            let (rows, kms) = part.answer(cat, lat, lon, iso2, &mine)?;
            for i in (0..n).filter(|&i| mine[i]) {
                left[i] = false;
                if rows[i] >= 0 {
                    (out.layer[i], out.row[i], out.km[i]) = (Some(part.layer), rows[i], kms[i]);
                }
            }
        }
        Ok(out)
    }
}

impl Part {
    fn new<C: Container>(cat: &Catalog<C>, layer: LayerId) -> Result<Self, Error> {
        let n = cat.count(layer);
        let strs = cat.strs_or_empty(layer, "country")?;
        let country: Vec<u32> = (0..n).map(|r| strs.code(r)).collect();
        let mut code_of = BTreeMap::new();
        for (r, s) in strs.iter().enumerate() {
            code_of.entry(s.to_string()).or_insert(country[r]);
        }
        let secondary = match cat.f64s(layer, "secondary")? {
            Some(s) => s.iter().map(|&v| v != 0.0).collect(),
            None => vec![false; n],
        };
        let mut primaries: BTreeMap<u32, (usize, usize)> = BTreeMap::new(); // code -> (count, first)
        for r in (0..n).filter(|&r| !secondary[r]) {
            primaries.entry(country[r]).or_insert((0, r)).0 += 1;
        }
        let only = primaries
            .into_iter()
            .filter(|(_, (count, _))| *count == 1)
            .map(|(c, (_, r))| (c, r))
            .collect();
        let reach = cat
            .f64s(layer, "reach_km")?
            .map_or_else(|| vec![0.0; n], |v| v.to_vec());
        let mut max_reach = BTreeMap::new();
        for (c, &km) in country.iter().zip(&reach) {
            let most = max_reach.entry(*c).or_insert(km);
            *most = km.max(*most);
        }
        Ok(Self {
            layer,
            country,
            reach,
            max_reach,
            code_of,
            only,
        })
    }

    /// (row, km) per point: the postcode answering it and the distance to its point; -1 and inf
    /// where none, and wherever `todo` is false. `iso2`: the country whose codes each takes.
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        iso2: &[&str],
        todo: &[bool],
    ) -> Result<(Vec<i64>, Vec<f64>), Error> {
        let n = lat.len();
        let (mut rows, mut kms) = (vec![-1i64; n], vec![f64::INFINITY; n]);
        let index = cat.point_index(self.layer)?;
        let coords = cat.coords(self.layer)?;
        for i in (0..n).filter(|&i| todo[i]) {
            let Some(&want) = self.code_of.get(iso2[i]) else {
                continue;
            };
            // candidates come nearest first: the first of the point's country within its reach,
            // reading more while a neighbour's fill the list (an area probe proves it itself: prove)
            let most = self.max_reach[&want];
            let mut k = POSTAL_NEIGHBOURS;
            let hit = loop {
                let near = probe::quiet(|| index.nearest(lat[i], lon[i], k, Some(most)));
                let all = near.len() < k;
                let hit = near
                    .into_iter()
                    .find(|f| self.country[f.index] == want && f.km <= self.reach[f.index]);
                if hit.is_some() || all {
                    break hit;
                }
                k *= 4;
            };
            let found = hit.as_ref().map_or(-1, |f| f.index as i64);
            probe::check(&lat[i..=i], &lon[i..=i], |_, region, limits| {
                self.prove(cat, region, limits, want, found)
            });
            if let Some(f) = hit {
                (rows[i], kms[i]) = (f.index as i64, f.km);
            } else if let Some(&r) = self.only.get(&want) {
                // a country with one code: that code anywhere in it
                rows[i] = r as i64;
                kms[i] = haversine_km(lat[i], lon[i], coords.lat[r], coords.lon[r]);
            }
        }
        Ok((rows, kms))
    }

    /// The postcode a point of country `want` gets by nearness (row `found`, -1: none, then its
    /// country's only code or nothing) is every point's: it is in its reach everywhere, and no
    /// other code of the country may be as near and in reach.
    fn prove<C: Container>(
        &self,
        cat: &Catalog<C>,
        region: &Region,
        limits: &Limits,
        want: u32,
        found: i64,
    ) -> Result<(), String> {
        let text = |e: Error| e.to_string();
        let index = cat.point_index(self.layer).map_err(text)?;
        let coords = cat.coords(self.layer).map_err(text)?;
        let within = |y, x, d| {
            index
                .within(y, x, d)
                .into_iter()
                .map(|f| (f.index, f.km))
                .collect()
        };
        let all = margins::spans(region, limits, self.max_reach[&want], within, |r| {
            (coords.lat[r], coords.lon[r])
        })?;
        let mine = |r: usize| self.country[r] == want;
        if found < 0 {
            return match all.iter().find(|s| mine(s.row) && s.lo <= self.reach[s.row]) {
                None => Ok(()),
                Some(s) => Err(format!("postal: row {} may be in reach", s.row)),
            };
        }
        let w = found as usize;
        let me = all
            .iter()
            .find(|s| s.row == w)
            .copied()
            .ok_or("postal: the code is out of reach")?;
        if me.hi > self.reach[w] {
            return Err(format!("postal: row {w} may be beyond its reach"));
        }
        for s in all
            .iter()
            .filter(|s| s.row != w && mine(s.row) && s.lo <= self.reach[s.row])
        {
            if !clearly_below(me.hi, s.lo) {
                return Err(format!("postal: row {} may be nearer than row {w}", s.row));
            }
        }
        Ok(())
    }
}
