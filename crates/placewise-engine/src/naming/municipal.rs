//! The town a point is really in, from borders (docs/naming.md, "Municipal units"): `locality` and
//! `city` from the units that are a country's municipalities.
//!
//! A municipal unit is a row of an `admin2`, `admin3` or `admin4` layer with `municipal` "1", or
//! any row of a `municipalities` layer (the towns drawn from open addresses and places where a
//! country publishes no borders: `method` "derived"). Which units a point may get is the admin 2
//! rule's ([`holders`]): those of the country it lies in on de facto ground, in a disputed area
//! only while the view reports that whole country.
//!
//! Of the units holding the point an official one beats a derived one, then the finer level wins
//! (admin4, admin3, admin2), then the layer's own order. In none, the point takes the nearest unit
//! within the shore snap, in the same order; never from a layer one of whose units, municipal or
//! not, holds it (ground that is no town's stays so), and never across a border.
//!
//! The town's Place is the world cities' row the unit names (`geonames`), so a town keeps its id
//! and its names in every language, else the unit's own Place as a locality. The city is the row
//! `city_geonames` names (the city a ward is part of), else the town.
//!
//! The rule runs before the world-towns outlines and beats them and the GeoNames city score. The
//! US and Canada packs' own rules keep their points; the India pack's keep a city they found by
//! its outline.

use std::collections::BTreeMap;

use placewise_pack::{Container, Error};

use super::common::skip_near;
use super::units::{Units, holders};
use super::{CITY, LOCALITY, Make, Named, Pick};
use crate::admin::Admin;
use crate::answer::{Admin as AdminAnswer, Cities as CitiesAnswer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::cities::Cities;
use crate::consts::{
    ADMIN2_LAYER, ADMIN3_LAYER, ADMIN4_LAYER, CITY_GEONAMES_FIELD, GEONAMES_FIELD, MUNICIPAL_FIELD,
    MUNICIPALITIES_LAYER,
};
use crate::worldview::Order;

/// The levels asked, finest first.
const LEVELS: [&str; 4] = [ADMIN4_LAYER, ADMIN3_LAYER, ADMIN2_LAYER, MUNICIPALITIES_LAYER];

struct Layer {
    units: Units,
    /// per row, whether it is a municipality
    municipal: Vec<bool>,
    /// per row, the cities row that is the town, and the one of the city it is part of (-1: none)
    town: Vec<i64>,
    city: Vec<i64>,
}

/// The municipal unit that named a point's locality and city.
#[derive(Clone, Debug, PartialEq)]
pub struct Town {
    pub layer: LayerId,
    pub row: usize,
    /// "polygon" or "nearest"; "derived" for a drawn unit, holding the point or not
    pub rule: Rule,
    /// how far outside the unit the point is; None: inside it
    pub km: Option<f64>,
    pub locality: Pick,
    pub city: Pick,
}

/// Every pack's layers with municipal units, by level.
pub struct Municipal {
    layers: Vec<Layer>,
    cities: LayerId,
}

impl Municipal {
    /// None when no pack has municipal units.
    pub fn new<C: Container>(cat: &Catalog<C>, cities: &Cities) -> Result<Option<Self>, Error> {
        let mut layers = Vec::new();
        for name in LEVELS {
            let mut found = Vec::new();
            for units in Units::layers(cat, name)? {
                let n = cat.count(units.key);
                let municipal = if name == MUNICIPALITIES_LAYER {
                    vec![true; n]
                } else {
                    crate::borders::truthy(cat, units.key, MUNICIPAL_FIELD)?.unwrap_or_default()
                };
                if municipal.contains(&true) {
                    found.push((units, municipal));
                }
            }
            // the user opted in to share-alike packs: their units first, as for admin 2
            found.sort_by_key(|(u, _)| !u.share_alike);
            layers.extend(found);
        }
        if layers.is_empty() {
            return Ok(None);
        }
        let ids = cat.strs_or_empty(cities.layer, "id")?;
        let row_of: BTreeMap<&str, i64> = ids.iter().enumerate().map(|(i, v)| (v, i as i64)).collect();
        let rows = |key: LayerId, field: &str| -> Result<Vec<i64>, Error> {
            let v = cat.strs_or_empty(key, field)?;
            Ok(v.iter().map(|s| row_of.get(s).copied().unwrap_or(-1)).collect())
        };
        let layers = layers
            .into_iter()
            .map(|(units, municipal)| {
                Ok(Layer {
                    town: rows(units.key, GEONAMES_FIELD)?,
                    city: rows(units.key, CITY_GEONAMES_FIELD)?,
                    units,
                    municipal,
                })
            })
            .collect::<Result<_, Error>>()?;
        Ok(Some(Self {
            layers,
            cities: cities.layer,
        }))
    }

    /// The town of row `r` of layer `l`, `km` outside it (None: inside).
    fn town(&self, l: &Layer, r: i64, km: Option<f64>) -> Town {
        let row = r as usize;
        let found = if km.is_some() {
            Rule::Nearest
        } else {
            Rule::Polygon
        };
        let rule = l.units.rule(r, found);
        let of = |city: i64| {
            usize::try_from(city).ok().map(|row| Pick {
                layer: self.cities,
                row,
                make: Make::Own,
                rule,
            })
        };
        let locality = of(l.town[row]).unwrap_or(Pick {
            layer: l.units.key,
            row,
            make: Make::Locality,
            rule,
        });
        Town {
            layer: l.units.key,
            row,
            rule,
            km,
            city: of(l.city[row]).unwrap_or_else(|| locality.clone()),
            locality,
        }
    }

    /// The town of each point; none where `skip` (points whose country pack names them itself).
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        order: &Order,
        a: &AdminAnswer,
        lat: &[f64],
        lon: &[f64],
        shore_km: f64,
        skip: &[bool],
    ) -> Result<Vec<Option<Town>>, Error> {
        let mut out: Vec<Option<Town>> = vec![None; lat.len()];
        let Some(code) = holders(admin, order, a) else {
            return Ok(out);
        };
        let asked: Vec<usize> = (0..lat.len())
            .filter(|&i| !skip[i])
            .filter(|&i| {
                let served = |c| self.layers.iter().any(|l| l.units.countries.contains(c));
                code[i].is_some_and(served)
            })
            .collect();
        let open = |out: &[Option<Town>], l: &Layer| -> Vec<usize> {
            let ours = |i: usize| code[i].is_some_and(|c| l.units.countries.contains(c));
            let left = asked.iter().copied();
            left.filter(|&i| out[i].is_none() && ours(i)).collect()
        };
        // official units first, then derived ones; a unit holding the point before any near it
        let passes = [false, true];
        // per layer, the points one of its units holds
        let mut held: Vec<Vec<bool>> = vec![Vec::new(); self.layers.len()];
        for derived in passes {
            for (l, held) in self.layers.iter().zip(&mut held) {
                let keep = |r: usize| l.municipal[r] && l.units.is_derived(r) == derived;
                let pts = open(&out, l);
                if pts.is_empty() || !(0..l.municipal.len()).any(keep) {
                    continue;
                }
                let found = l.units.holding(cat, lat, lon, &code, &pts, keep)?;
                held.resize(lat.len(), false);
                for (j, &p) in pts.iter().enumerate() {
                    held[p] = found.held[j];
                    if found.row[j] >= 0 {
                        out[p] = Some(self.town(l, found.row[j], None));
                    }
                }
            }
        }
        for derived in passes {
            for (l, held) in self.layers.iter().zip(&held) {
                let keep = |r: usize| l.municipal[r] && l.units.is_derived(r) == derived;
                let mut pts = open(&out, l);
                pts.retain(|&p| !held.get(p).copied().unwrap_or(false));
                if pts.is_empty() || !(0..l.municipal.len()).any(keep) {
                    continue;
                }
                let near = l.units.nearest(cat, lat, lon, &code, &pts, shore_km, keep)?;
                for (&p, (km, r)) in pts.iter().zip(near) {
                    if r >= 0 {
                        out[p] = Some(self.town(l, r, Some(km)));
                    }
                }
            }
        }
        Ok(out)
    }
}

impl Named {
    /// Point i's locality and city are the municipal unit's `t`.
    pub fn set_town(&mut self, i: usize, t: &Town) {
        self.fields[LOCALITY][i] = Some(t.locality.clone());
        self.fields[CITY][i] = Some(t.city.clone());
        self.town[i] = Some(t.clone());
    }

    /// The layer that chose point i's `field`, which its source names: the municipal unit's for the
    /// locality and city it named (their places are the world cities'), else the place's own.
    pub fn chosen_by(&self, field: usize, i: usize, pick: &Pick) -> LayerId {
        match &self.town[i] {
            Some(t) if field == LOCALITY || field == CITY => t.layer,
            _ => pick.layer,
        }
    }

    /// The municipal units' towns, where no country pack's rules ran.
    pub fn set_towns(&mut self, towns: &[Option<Town>]) {
        for (i, t) in towns.iter().enumerate() {
            if let Some(t) = t.as_ref().filter(|_| !self.answered[i]) {
                self.set_town(i, t);
            }
        }
    }

    /// GeoNames' notable cities whose point lies in the municipal unit a point is in are that
    /// town, not near it.
    pub fn skip_near_towns<C: Container>(
        &self,
        cat: &Catalog<C>,
        cities: &Cities,
        c: &mut CitiesAnswer,
    ) -> Result<(), Error> {
        let mut by_layer: BTreeMap<LayerId, (Vec<usize>, Vec<i64>)> = BTreeMap::new();
        for (i, t) in self.town.iter().enumerate() {
            if let Some(t) = t.as_ref().filter(|t| t.km.is_none()) {
                let (pts, rows) = by_layer.entry(t.layer).or_default();
                pts.push(i);
                rows.push(t.row as i64);
            }
        }
        for (key, (pts, rows)) in by_layer {
            skip_near(cat, cities, key, c, &pts, &rows, &rows)?;
        }
        Ok(())
    }
}
