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
//! not, holds it (ground that is no town's stays so), and never across a border. A drawn unit
//! reaches only points on the coast, at sea or on a lake: inland, drawn towns don't cover the
//! country, and a gap between them keeps the world's answer.
//!
//! The town's Place is the world cities' row the unit names (`geonames`), so a town keeps its id
//! and its names in every language, else the unit's own Place as a locality. The city is the row
//! `city_geonames` names (the city a ward is part of), else the unit `city_unit` names (the city
//! where the world pack has no such place), else the town. The smaller place people name inside the
//! town is its sublocality ([`super::smaller`]).
//!
//! A unit may hold a town that governs itself and has no outline (`own_towns`: Pattaya, in Bang
//! Lamung district). Where the point answers that town without the unit, the unit says nothing, and the point
//! answers as it does without units.
//!
//! The rule runs before the world-towns outlines and beats them and the GeoNames city score. The
//! US and Canada packs' own rules keep their points; the India pack's keep a city they found by
//! its outline.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::{Container, Error};

use super::common::{near_features, skip_near};
use super::units::{Units, holders};
use super::{CITY, LOCALITY, Make, Named, Pick};
use crate::admin::{Admin, pick};
use crate::answer::{Admin as AdminAnswer, Cities as CitiesAnswer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::cities::Cities;
use crate::consts::{
    ADMIN2_LAYER, ADMIN3_LAYER, ADMIN4_LAYER, CITY_GEONAMES_FIELD, CITY_UNIT_FIELD, GEONAMES_FIELD,
    LAKE_LAYERS, LIST_SEPARATOR, MUNICIPAL_FIELD, MUNICIPALITIES_LAYER, OWN_TOWNS_FIELD,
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
    /// the unit that is the city of a row, where no cities row is
    city_unit: BTreeMap<usize, (LayerId, usize)>,
    /// the cities rows inside a row that are towns of their own
    own_towns: BTreeMap<usize, Vec<i64>>,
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
    /// the lakes and reservoirs, where any unit is drawn
    lakes: Vec<LayerId>,
    /// the cities rows that are the town of a unit
    pub towns: BTreeSet<i64>,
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
        let mut layers: Vec<Layer> = layers
            .into_iter()
            .map(|(units, municipal)| {
                let own = cat.strs_or_empty(units.key, OWN_TOWNS_FIELD)?;
                let own_towns = own.iter().enumerate().filter(|(_, v)| !v.is_empty());
                let of = |ids: &str| -> Vec<i64> {
                    let ids = ids.split(LIST_SEPARATOR);
                    ids.filter_map(|id| row_of.get(id).copied()).collect()
                };
                Ok(Layer {
                    town: rows(units.key, GEONAMES_FIELD)?,
                    city: rows(units.key, CITY_GEONAMES_FIELD)?,
                    city_unit: BTreeMap::new(),
                    own_towns: own_towns.map(|(r, v)| (r, of(v))).collect(),
                    units,
                    municipal,
                })
            })
            .collect::<Result<_, Error>>()?;
        link_city_units(cat, &mut layers, &row_of)?;
        let linked = layers.iter().flat_map(|l| {
            let rows = l.town.iter().zip(&l.municipal);
            rows.filter(|&(&t, &m)| m && t >= 0).map(|(&t, _)| t)
        });
        let towns = linked.collect();
        let lakes = if layers.iter().any(|l| l.units.any_derived()) {
            LAKE_LAYERS
                .into_iter()
                .filter_map(|name| cat.first(name))
                .collect()
        } else {
            Vec::new()
        };
        Ok(Some(Self {
            layers,
            cities: cities.layer,
            lakes,
            towns,
        }))
    }

    /// Those of `pts` at sea (outside every country's outline), on the coast (within `shore_km` of
    /// the border of one country only) or on a lake.
    fn by_water<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        a: &AdminAnswer,
        lat: &[f64],
        lon: &[f64],
        pts: &[usize],
        shore_km: f64,
    ) -> Result<Vec<usize>, Error> {
        let (pl, po) = pick(lat, lon, pts);
        let mut water: Vec<bool> = pts.iter().map(|&p| a.cmode[p] == Rule::Offshore).collect();
        if let Some(countries) = admin.countries {
            // per point, the only country whose border is near (-1: none, -2: several)
            let mut near = vec![-1i64; pts.len()];
            let (q, f, _) = near_features(cat, countries, &pl, &po, shore_km)?;
            for (&j, &c) in q.iter().zip(&f) {
                let one = &mut near[j as usize];
                *one = if *one == -1 || *one == c { c } else { -2 };
            }
            for (w, c) in water.iter_mut().zip(near) {
                *w |= c >= 0;
            }
        }
        for &lake in &self.lakes {
            for (w, f) in water.iter_mut().zip(cat.polygons(lake)?.query(&pl, &po, true)) {
                *w |= f >= 0;
            }
        }
        let kept = pts.iter().zip(water).filter(|(_, w)| *w);
        Ok(kept.map(|(&p, _)| p).collect())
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
            city: of(l.city[row])
                .or_else(|| {
                    l.city_unit.get(&row).map(|&(layer, row)| Pick {
                        layer,
                        row,
                        make: Make::Locality,
                        rule,
                    })
                })
                .unwrap_or_else(|| locality.clone()),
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
                if derived {
                    pts = self.by_water(cat, admin, a, lat, lon, &pts, shore_km)?;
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

impl Municipal {
    /// Take back the units holding a point that answers a town of its own inside them without the
    /// unit (`without`, a cities row per point). Per point, whether its unit has such towns.
    pub fn leave_own_towns(&self, towns: &mut [Option<Town>], without: &[i64]) -> Vec<bool> {
        if self.layers.iter().all(|l| l.own_towns.is_empty()) {
            return Vec::new();
        }
        let of = |t: &Town| -> Option<&Vec<i64>> {
            let l = self.layers.iter().find(|l| l.units.key == t.layer)?;
            l.own_towns.get(&t.row)
        };
        let points = towns.iter_mut().zip(without);
        points
            .map(|(town, without)| {
                let Some(own) = town.as_ref().and_then(of) else {
                    return false;
                };
                if own.contains(without) {
                    *town = None;
                }
                true
            })
            .collect()
    }
}

/// Resolve the layers' `city_unit` ids: a unit of the same country in any pack, which is the city by
/// its own link to the world's cities where it has one. An id no pack has counts as none.
fn link_city_units<C: Container>(
    cat: &Catalog<C>,
    layers: &mut [Layer],
    cities: &BTreeMap<&str, i64>,
) -> Result<(), Error> {
    let mut asked: Vec<(usize, usize, String)> = Vec::new();
    for (k, l) in layers.iter().enumerate() {
        if let Some(ids) = cat.strs(l.units.key, CITY_UNIT_FIELD)? {
            let given = ids.iter().enumerate().filter(|(_, id)| !id.is_empty());
            asked.extend(given.map(|(r, id)| (k, r, id.to_string())));
        }
    }
    if asked.is_empty() {
        return Ok(());
    }
    let wanted: BTreeSet<&str> = asked.iter().map(|a| a.2.as_str()).collect();
    // id -> (layer, row, country, its cities row or -1); the first pack's
    let mut units: BTreeMap<String, (LayerId, usize, String, i64)> = BTreeMap::new();
    for name in LEVELS {
        for u in Units::layers(cat, name)? {
            let ids = cat.strs_or_empty(u.key, "id")?;
            let links = cat.strs_or_empty(u.key, GEONAMES_FIELD)?;
            for (r, id) in ids.iter().enumerate().filter(|(_, id)| wanted.contains(id)) {
                let city = cities.get(links.get(r)).copied().unwrap_or(-1);
                units
                    .entry(id.to_string())
                    .or_insert_with(|| (u.key, r, u.country[r].clone(), city));
            }
        }
    }
    for (k, row, id) in &asked {
        let l = &mut layers[*k];
        let Some((layer, unit, country, city)) = units.get(id) else {
            continue;
        };
        if *country != l.units.country[*row] || l.city[*row] >= 0 {
            continue;
        }
        if *city >= 0 {
            l.city[*row] = *city;
        } else {
            l.city_unit.insert(*row, (*layer, *unit));
        }
    }
    Ok(())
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
