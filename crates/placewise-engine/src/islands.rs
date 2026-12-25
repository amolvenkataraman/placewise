//! Islands the world pack doesn't draw: an official municipal unit whose outline holds a point
//! outside every country polygon is land of its country (Phi Phi and Koh Tao are in no polygon of
//! Natural Earth's 1:10m countries, and answered "Offshore" with no country or no town).
//!
//! Only where nothing else is known or contradicts it:
//!
//! - official units (never one drawn from other data) that are municipalities, so their outline
//!   is the land people live on and not a sea area;
//! - never where the nearest country within the territorial sea is another one, nor where units of
//!   two countries hold the point;
//! - never within the territorial sea's reach of a disputed area (Kalayaan, the Senkaku Islands),
//!   nor in an admin 1 the worldview tables have entries about: a register decides those;
//! - only a unit of a country that is answered de facto as itself.
//!
//! The worldview then maps the country as it does any land of that country. The admin 1 is the one
//! holding most of the unit's outline (the island's district is drawn on the mainland, 40 km away),
//! else the rule for points off a coast.

use std::collections::BTreeMap;
use std::sync::{Mutex, PoisonError};

use placewise_pack::{Container, Error, probe};

use crate::admin::{Admin, pick};
use crate::answer::{Admin as Answer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::consts::{ADMIN2_LAYER, ADMIN3_LAYER, ADMIN4_LAYER, MUNICIPAL_FIELD, TERRITORIAL_KM};
use crate::naming::units::Units;

/// The levels asked, finest first.
const LEVELS: [&str; 3] = [ADMIN4_LAYER, ADMIN3_LAYER, ADMIN2_LAYER];

struct Layer {
    key: LayerId,
    /// per row, the countries row of an official municipality (-1: any other unit)
    country: Vec<i64>,
}

/// The packs' official municipal units, as evidence of land.
pub struct Islands {
    layers: Vec<Layer>,
    /// the admin 1 of the units asked for, kept: (layer, row) -> admin1 row or -1
    admin1: Mutex<BTreeMap<(LayerId, usize), i64>>,
}

impl Islands {
    /// None when no pack has municipal units.
    pub fn new<C: Container>(cat: &Catalog<C>, admin: &Admin) -> Result<Option<Self>, Error> {
        let Some(wv) = &admin.worldviews else {
            return Ok(None);
        };
        let row_of = |code: &String| {
            let row = wv.row_of_iso2.get(code.as_str()).copied().unwrap_or(-1);
            let itself = usize::try_from(row).is_ok_and(|r| wv.de_facto_row[r] == row);
            if itself { row } else { -1 }
        };
        let mut layers = Vec::new();
        for name in LEVELS {
            if !cat
                .layers()
                .any(|k| cat.name(k) == name && cat.has_field(k, MUNICIPAL_FIELD))
            {
                continue;
            }
            for units in Units::layers(cat, name)? {
                let Some(municipal) = crate::borders::truthy(cat, units.key, MUNICIPAL_FIELD)? else {
                    continue;
                };
                let of = |(r, m): (usize, bool)| {
                    if m && !units.is_derived(r) {
                        row_of(&units.country[r])
                    } else {
                        -1
                    }
                };
                let country: Vec<i64> = municipal.into_iter().enumerate().map(of).collect();
                if country.iter().any(|&c| c >= 0) {
                    layers.push(Layer {
                        key: units.key,
                        country,
                    });
                }
            }
        }
        Ok((!layers.is_empty()).then(|| Self {
            layers,
            admin1: Mutex::new(BTreeMap::new()),
        }))
    }

    /// Give the points on such an island their country (`a.csrc` names the unit's layer) and the
    /// unit's admin 1 (`a.island_admin1`).
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<(), Error> {
        let pts: Vec<usize> = (0..lat.len())
            .filter(|&i| a.cmode[i] != Rule::Polygon && a.area[i] < 0)
            .collect();
        if pts.is_empty() {
            return Ok(());
        }
        let (pl, po) = pick(lat, lon, &pts);
        // per point, the unit holding it, and whether another country's does too
        let mut unit: Vec<Option<(LayerId, usize, i64)>> = vec![None; pts.len()];
        let mut torn = vec![false; pts.len()];
        for l in &self.layers {
            let (q, f) = cat.polygons(l.key)?.query_every(&pl, &po);
            for (&j, &r) in q.iter().zip(&f) {
                let (j, r) = (j as usize, r as usize);
                let c = l.country[r];
                match unit[j] {
                    _ if c < 0 => {}
                    None => unit[j] = Some((l.key, r, c)),
                    Some((_, _, other)) => torn[j] |= other != c,
                }
            }
        }
        let mut found: Vec<(usize, (LayerId, usize, i64))> = Vec::new();
        for (j, &i) in pts.iter().enumerate() {
            let Some(u) = unit[j].filter(|_| !torn[j]) else {
                continue;
            };
            if a.cidx[i] < 0 || a.cidx[i] == u.2 {
                found.push((i, u));
            }
        }
        if found.is_empty() {
            return Ok(());
        }
        let ask: Vec<usize> = found.iter().map(|f| f.0).collect();
        let mut disputed = vec![false; ask.len()];
        if let Some(areas) = admin.areas {
            let (al, ao) = pick(lat, lon, &ask);
            let layer = cat.polygons(areas)?;
            for (d, r) in disputed.iter_mut().zip(layer.query(&al, &ao, true)) {
                *d = r >= 0;
            }
            for j in layer.near_boundary(&al, &ao, TERRITORIAL_KM).0 {
                disputed[j as usize] = true;
            }
        }
        for ((i, (key, row, country)), disputed) in found.into_iter().zip(disputed) {
            if disputed {
                continue;
            }
            let admin1 = self.admin1_of(cat, admin, key, row, country)?;
            if usize::try_from(admin1).is_ok_and(|r| admin.subs.contains_key(&r)) {
                continue;
            }
            a.cidx[i] = country;
            a.cmode[i] = Rule::Polygon;
            a.csrc[i] = Some(key);
            if admin1 >= 0 {
                if a.island_admin1.is_empty() {
                    a.island_admin1 = vec![-1; lat.len()];
                }
                a.island_admin1[i] = admin1;
            }
        }
        Ok(())
    }

    /// The admin1 row of `country` holding the most points of the unit's outline (-1: none holds
    /// any); of two with as many, the first.
    fn admin1_of<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        key: LayerId,
        row: usize,
        country: i64,
    ) -> Result<i64, Error> {
        let kept = || self.admin1.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(&r) = kept().get(&(key, row)) {
            return Ok(r);
        }
        let mut best = -1;
        if let Some(admin1) = admin.admin1 {
            let rings = cat.polygons(key)?.rings_of(row).unwrap_or_default();
            let (y, x): (Vec<f64>, Vec<f64>) = rings.into_iter().flatten().unzip();
            // about the unit, whatever the point looked up
            let rows = probe::quiet(|| Ok::<_, Error>(cat.polygons(admin1)?.query(&y, &x, true)))?;
            let mut votes: BTreeMap<i64, usize> = BTreeMap::new();
            for r in rows {
                if r >= 0 && admin.admin1_country[r as usize] == country {
                    *votes.entry(r).or_default() += 1;
                }
            }
            let most = votes.values().copied().max().unwrap_or(0);
            best = votes.iter().find(|v| *v.1 == most).map_or(-1, |v| *v.0);
        }
        kept().insert((key, row), best);
        Ok(best)
    }
}
