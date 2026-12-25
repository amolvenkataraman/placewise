//! Town and city outlines world-wide from the world-towns pack (placewise.engine.naming.towns):
//! where no country pack names a point, the outline it is in names its locality and city.

use placewise_pack::{Container, Error, Kind};

use super::Tables;
use super::rules::rolls_up;
use crate::admin::{Admin, pick};
use crate::answer::{Admin as AdminAnswer, Cities as CitiesAnswer};
use crate::catalog::{Catalog, LayerId};
use crate::cities::Cities;

/// Per point: the outline (-1 for none), its city row, and the city rows the city and locality
/// fields name.
#[derive(Clone, Debug, Default)]
pub struct Answer {
    pub town: Vec<i64>,
    pub place: Vec<i64>,
    pub city: Vec<i64>,
    pub locality: Vec<i64>,
}

impl Answer {
    /// Put the localities found in `rows` (a cities row per point).
    pub fn over(&self, rows: &mut [i64]) {
        for (row, &r) in rows.iter_mut().zip(&self.locality) {
            if r >= 0 {
                *row = r;
            }
        }
    }

    /// Take back the answers of the points `of` holds for.
    pub fn clear(&mut self, of: impl Fn(usize) -> bool) {
        for field in [
            &mut self.town,
            &mut self.place,
            &mut self.city,
            &mut self.locality,
        ] {
            for (p, r) in field.iter_mut().enumerate() {
                if of(p) {
                    *r = -1;
                }
            }
        }
    }
}

pub struct Towns {
    pub key: LayerId,
    country: std::sync::Arc<crate::catalog::Strs>,
    place: Vec<i64>,
}

impl Towns {
    pub fn new<C: Container>(
        cat: &Catalog<C>,
        admin: &Admin,
        cities: &Cities,
        t: &Tables,
    ) -> Result<Option<Self>, Error> {
        let Some(p) =
            (0..cat.packs().len()).find(|&p| cat.pack_name(p) == t.towns_pack && cat.has(p, &t.towns_layer))
        else {
            return Ok(None);
        };
        let Some(key) = cat.in_pack(p, &t.towns_layer) else {
            return Ok(None);
        };
        if admin.worldviews.is_none() || !matches!(cat.kind(key), Kind::Polygon) || cat.count(key) == 0 {
            return Ok(None);
        }
        let ids = cat.strs_or_empty(cities.layer, "id")?;
        let row_of: std::collections::BTreeMap<&str, i64> =
            ids.iter().enumerate().map(|(i, v)| (v, i as i64)).collect();
        let geonames = cat.strs_or_empty(key, "geonames")?;
        Ok(Some(Self {
            key,
            country: cat.strs_or_empty(key, "country")?,
            place: (0..cat.count(key))
                .map(|r| row_of.get(geonames.get(r)).copied().unwrap_or(-1))
                .collect(),
        }))
    }

    /// `skip`: points a country pack's rules answered.
    #[allow(clippy::too_many_arguments)]
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        cities: &Cities,
        t: &Tables,
        a: &AdminAnswer,
        c: &CitiesAnswer,
        lat: &[f64],
        lon: &[f64],
        skip: &[bool],
    ) -> Result<Answer, Error> {
        let n = lat.len();
        let mut out = Answer {
            town: vec![-1; n],
            place: vec![-1; n],
            city: vec![-1; n],
            locality: vec![-1; n],
        };
        let Some(wv) = admin.worldviews.as_ref() else {
            return Ok(out);
        };
        let code = |i: usize| {
            if a.places_of(i) >= 0 {
                wv.code[a.places_of(i) as usize].as_str()
            } else {
                ""
            }
        };
        let pts: Vec<usize> = (0..n)
            .filter(|&i| {
                let c = code(i);
                !skip[i] && a.cidx[i] >= 0 && !c.is_empty() && !t.towns_left_out.iter().any(|l| l == c)
            })
            .collect();
        if pts.is_empty() {
            return Ok(out);
        }
        let (pl, po) = pick(lat, lon, &pts);
        let found = cat.polygons(self.key)?.query(&pl, &po, true);
        let hits: Vec<(usize, usize)> = pts
            .iter()
            .zip(found)
            .filter(|&(&p, f)| {
                f >= 0 && self.country.get(f as usize) == code(p) && self.place[f as usize] >= 0
            })
            .map(|(&p, f)| (p, f as usize))
            .collect();
        let scored: Vec<usize> = hits
            .iter()
            .filter(|&&(p, _)| c.city[p] >= 0)
            .map(|&(p, _)| c.city[p] as usize)
            .collect();
        let mut inside = cities.inside(cat, self.key, &scored)?.into_iter();
        for (p, f) in hits {
            let head = self.place[f];
            let s = c.city[p];
            let own = s >= 0 && inside.next() == Some(f as i64);
            let pop = |r: i64| {
                let v = cities.population[r as usize];
                (!v.is_nan()).then_some(v)
            };
            let keeps = own && s != head && !rolls_up(t, pop(s), pop(head));
            out.town[p] = f as i64;
            out.place[p] = head;
            out.locality[p] = if own { s } else { head };
            out.city[p] = if keeps { s } else { head };
        }
        Ok(out)
    }
}
