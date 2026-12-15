//! World postcodes: Result.postal outside the country packs, from the world-postal pack's
//! `postal` points (placewise.engine._nearby.postal; docs/postal.md).
//!
//! A point gets the code of the nearest postcode point of its own country within that point's
//! reach (`reach_km`, sized from how densely the country's points lie); in a country with a
//! single code, that code wherever the point is. The codes are points, not areas, so the answer
//! is always NEAR, at the distance to the code's point.

use std::collections::BTreeMap;

use placewise_pack::sphere::haversine_km;
use placewise_pack::{Container, Error, Kind};

use crate::catalog::{Catalog, LayerId};
use crate::consts::{POSTAL, POSTAL_NEIGHBOURS};

/// The `postal` point layer of the first pack that has a usable one.
pub struct Postal {
    pub layer: LayerId,
    /// per row, the code of its country string (rows of one country share it)
    country: Vec<u32>,
    reach: Vec<f64>,
    max_reach: f64,
    /// country string -> its code
    code_of: BTreeMap<String, u32>,
    /// country code -> the row of its only primary postcode
    only: BTreeMap<u32, usize>,
}

impl Postal {
    /// The first pack's `postal` layer that is a non-empty point layer with `reach_km`.
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let Some(layer) = cat.layers().find(|&id| {
            cat.name(id) == POSTAL
                && *cat.kind(id) == Kind::Point
                && cat.count(id) > 0
                && cat.has_field(id, "reach_km")
        }) else {
            return Ok(None);
        };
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
        let max_reach = reach.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        Ok(Some(Self {
            layer,
            country,
            reach,
            max_reach,
            code_of,
            only,
        }))
    }

    /// (row, km) per point: the postcode answering it and the distance to its point; -1 and inf
    /// where none, and wherever `todo` is false. `iso2`: the country each point is reported in.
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
        let k = POSTAL_NEIGHBOURS.min(self.country.len());
        for i in (0..n).filter(|&i| todo[i]) {
            let Some(&want) = self.code_of.get(iso2[i]) else {
                continue;
            };
            // candidates come nearest first: the first of the point's country within its reach
            let hit = index
                .nearest(lat[i], lon[i], k, Some(self.max_reach))
                .into_iter()
                .find(|f| self.country[f.index] == want && f.km <= self.reach[f.index]);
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
}
