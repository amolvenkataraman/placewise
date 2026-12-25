//! Indian naming over the India pack (placewise.engine.naming.ind, docs/naming.md): PIN areas,
//! states and districts (ground only India's view gives India hidden from the others), the
//! city containing the point, and its nearest neighbourhood or the PIN office's area.

use std::sync::OnceLock;

use placewise_pack::{Container, Error, probe};

use super::common::{place_name, polygon, rows_within, skip_near};
use super::rules::{office_area_name, same_name};
use super::{ADMIN2, Base, Boundaries, CITY, Ctx, LOCALITY, Make, Named, POSTAL, SUBLOCALITY};
use crate::admin::pick;
use crate::answer::Rule;
use crate::area::stage;
use crate::catalog::{Catalog, LayerId};
use crate::consts::{
    IND_CITIES, IND_DISTRICTS, IND_NEIGHBOURHOODS, IND_PINCODES, IND_STATES, IND_VIEW_ONLY, REGIONS,
};
use crate::index::padded;
use crate::margins::{Candidates, Stage, Usable, pick_holds};

const VIEW: &str = "IN";

pub struct Ind {
    pin: LayerId,
    state: Option<LayerId>,
    district: Option<LayerId>,
    city: Option<LayerId>,
    hoods: Option<LayerId>,
    regions: Option<LayerId>,
    admin1: OnceLock<Vec<i64>>,
}

impl Ind {
    pub fn new<C: Container>(cat: &Catalog<C>, p: usize) -> Option<Self> {
        let any = |name: &str| cat.in_pack(p, name);
        Some(Self {
            pin: any(IND_PINCODES)?,
            state: any(IND_STATES),
            district: any(IND_DISTRICTS),
            city: any(IND_CITIES),
            hoods: any(IND_NEIGHBOURHOODS),
            regions: any(REGIONS),
            admin1: OnceLock::new(),
        })
    }

    /// Per row of the states layer (else of the PIN areas), the world admin1 row of its state
    /// (by its code, or a replaced one), or -1.
    fn admin1<C: Container>(&self, x: &Base<'_, C>) -> Result<&[i64], Error> {
        if let Some(a) = self.admin1.get() {
            return Ok(a);
        }
        let (key, column) = match self.state {
            Some(s) => (s, "iso"),
            None => (self.pin, "state_code"),
        };
        let codes = x.cat.strs_or_empty(key, column)?;
        let row_of = &x.admin.admin1_row_of_id;
        let made = (0..x.cat.count(key))
            .map(|r| {
                let code = codes.get(r);
                let tail = code.split_once('-').map_or("", |(_, t)| t);
                let aliases = x
                    .tables
                    .ind_aliases
                    .get(tail)
                    .map(Vec::as_slice)
                    .unwrap_or_default();
                std::iter::once(code.to_string())
                    .chain(aliases.iter().map(|a| format!("IN-{a}")))
                    .find_map(|s| row_of.get(&format!("iso:{s}")).copied())
                    .unwrap_or(-1)
            })
            .collect();
        Ok(self.admin1.get_or_init(|| made))
    }

    /// (rows, rules) of layer `key` per point: -1 where none, or where the feature is for India's
    /// view only and another view decided the country.
    fn rows<C: Container>(
        &self,
        x: &Base<'_, C>,
        key: LayerId,
        pts: &[usize],
        snap_km: f64,
    ) -> Result<(Vec<i64>, Vec<Rule>), Error> {
        let (lat, lon) = pick(x.lat, x.lon, pts);
        let (mut rows, rule) = polygon(x.cat, key, &lat, &lon, snap_km)?;
        x.view_only(key, pts, &mut rows, IND_VIEW_ONLY, VIEW)?;
        Ok((rows, rule))
    }

    pub fn boundaries<C: Container>(
        &self,
        x: &mut Base<'_, C>,
        pts: Vec<usize>,
    ) -> Result<Boundaries, Error> {
        let (pin, rule) = self.rows(x, self.pin, &pts, x.tables.shore_km)?;
        let tab = self.admin1(x)?;
        let admin1: Vec<i64> = match self.state {
            Some(s) => {
                let (state, _) = self.rows(x, s, &pts, x.tables.shore_km)?;
                state
                    .iter()
                    .map(|&r| if r >= 0 { tab[r as usize] } else { -1 })
                    .collect()
            }
            None => pin
                .iter()
                .map(|&r| if r >= 0 { tab[r as usize] } else { -1 })
                .collect(),
        };
        let fixed = x.fix_admin1(&pts, admin1.into_iter());
        Ok(Boundaries {
            pts,
            rows: pin,
            rules: rule,
            fixed,
        })
    }

    pub fn names<C: Container>(
        &self,
        x: &mut Ctx<'_, C>,
        b: &Boundaries,
        out: &mut Named,
    ) -> Result<(), Error> {
        let cat = x.cat;
        let pts = &b.pts;
        let pin = &b.rows;
        let admin1 = match self.state {
            Some(s) => (s, Rule::Polygon),
            None => (self.pin, Rule::State),
        };
        for (j, &p) in pts.iter().enumerate() {
            if b.fixed[j] {
                out.admin1[p] = Some(admin1);
            }
            out.put(POSTAL, p, self.pin, pin[j], b.rules[j], Make::Own);
        }
        if let Some(d) = self.district {
            probe::stage(stage::DISTRICTS);
            let (district, rule) = self.rows(x, d, pts, x.tables.shore_km)?;
            probe::stage(stage::NAMES);
            for (j, &p) in pts.iter().enumerate() {
                out.put(ADMIN2, p, d, district[j], rule[j], Make::Own);
            }
        }
        let city = self.cities(x, pts, &b.rules)?;
        if let (Some(ck), true) = (self.city, city.iter().any(|&c| c >= 0)) {
            for (j, &p) in pts.iter().enumerate() {
                if city[j] >= 0 {
                    out.put(LOCALITY, p, ck, city[j], Rule::Polygon, Make::Own);
                    out.put(CITY, p, ck, city[j], Rule::Polygon, Make::Own);
                }
            }
            skip_near(cat, x.cities, ck, x.c, pts, &city, &city)?;
        }
        for (j, &p) in pts.iter().enumerate() {
            if city[j] < 0 {
                if let Some(t) = x.towns.get(p).and_then(Option::as_ref) {
                    out.set_town(p, t);
                    continue;
                }
                let score = x.c.city[p];
                out.put(LOCALITY, p, x.cities.layer, score, Rule::Score, Make::Own);
                out.put(CITY, p, x.cities.layer, score, Rule::Score, Make::Own);
            }
        }
        self.sublocality(x, out, pts, pin, &city)?;
        if self.regions.is_some() {
            let (lat, lon) = pick(x.lat, x.lon, pts);
            out.set_regions(cat, pts, &lat, &lon, self.regions, &[])?;
        }
        Ok(())
    }

    /// The cities row per point (-1: none): the containing city; a point in no PIN area (off the
    /// shore) reaches the nearest within shore_km.
    fn cities<C: Container>(
        &self,
        x: &Base<'_, C>,
        pts: &[usize],
        pin_rule: &[Rule],
    ) -> Result<Vec<i64>, Error> {
        let Some(key) = self.city else {
            return Ok(vec![-1; pts.len()]);
        };
        let (mut city, _) = self.rows(x, key, pts, 0.0)?;
        let off: Vec<usize> = (0..pts.len())
            .filter(|&j| city[j] < 0 && pin_rule[j] != Rule::Polygon)
            .collect();
        if !off.is_empty() {
            let op: Vec<usize> = off.iter().map(|&j| pts[j]).collect();
            let (found, _) = self.rows(x, key, &op, x.tables.shore_km)?;
            for (&j, f) in off.iter().zip(found) {
                city[j] = f;
            }
        }
        Ok(city)
    }

    /// The nearest neighbourhood of the point's city, else the PIN area's office name.
    fn sublocality<C: Container>(
        &self,
        x: &Ctx<'_, C>,
        out: &mut Named,
        pts: &[usize],
        pin: &[i64],
        city: &[i64],
    ) -> Result<(), Error> {
        let _s = Stage::set(stage::SUBLOCALITY);
        let mut found = vec![-1i64; pts.len()];
        if let (Some(hk), true) = (self.hoods, city.iter().any(|&c| c >= 0)) {
            found = self.neighbourhoods(x, out, pts, city, pin)?;
            for (j, &p) in pts.iter().enumerate() {
                if found[j] >= 0 {
                    out.put(SUBLOCALITY, p, hk, found[j], Rule::Nearest, Make::Own);
                }
            }
        }
        let offices = x.cat.strs_or_empty(self.pin, "name")?;
        for (j, &p) in pts.iter().enumerate() {
            if pin[j] < 0 || found[j] >= 0 {
                continue;
            }
            let office = offices.get(pin[j] as usize);
            let name = if office.is_empty() {
                String::new()
            } else {
                office_area_name(x.tables, office)
            };
            if name.is_empty() || name.chars().all(char::is_numeric) {
                continue;
            }
            let mut named = [LOCALITY, CITY]
                .into_iter()
                .filter_map(|f| out.fields[f][p].as_ref());
            if !named.any(|q| x.pick_name(q).is_ok_and(|n| same_name(&name, &n))) {
                out.put(SUBLOCALITY, p, self.pin, pin[j], Rule::Name, Make::OfficeArea);
            }
        }
        Ok(())
    }

    /// Per point, the nearest neighbourhood within ind_neighbourhood_km of the point's own city,
    /// preferring one of its own PIN area, whose name isn't the locality's; -1 for none.
    fn neighbourhoods<C: Container>(
        &self,
        x: &Ctx<'_, C>,
        out: &Named,
        pts: &[usize],
        city: &[i64],
        pin: &[i64],
    ) -> Result<Vec<i64>, Error> {
        let (Some(hk), Some(ck)) = (self.hoods, self.city) else {
            return Ok(vec![-1; pts.len()]);
        };
        let cat = x.cat;
        let k = x.tables.ind_neighbourhood_candidates.min(cat.count(hk).max(1));
        let km = x.tables.ind_neighbourhood_km;
        let index = cat.point_index(hk)?;
        let city_ids = cat.strs_or_empty(ck, "id")?;
        let hood_city = cat.strs_or_empty(hk, "city")?;
        let names = cat.strs_or_empty(hk, "name")?;
        let hood_pin = cat.strs_or_empty(hk, "pincode")?;
        let pin_codes = cat.strs_or_empty(self.pin, "pincode")?;
        let mut found = vec![-1i64; pts.len()];
        for (j, &p) in pts.iter().enumerate() {
            if city[j] < 0 {
                continue;
            }
            let id = city_ids.get(city[j] as usize);
            let own = id.split_once('#').map_or(id, |(o, _)| o);
            let code = (pin[j] >= 0).then(|| pin_codes.get(pin[j] as usize));
            let locality = match out.fields[LOCALITY][p].as_ref() {
                Some(l) => place_name(cat, l.layer, l.row)?,
                None => String::new(),
            };
            let (rows, _) = padded(
                // an area probe proves the pick itself, below
                probe::quiet(|| index.nearest(x.lat[p], x.lon[p], k, Some(km))),
                k,
            );
            let ok = |r: usize| hood_city.get(r) == own && !same_name(names.get(r), &locality);
            let in_pin = |r: usize| Some(hood_pin.get(r)) == code;
            let usable: Vec<usize> = rows
                .iter()
                .filter(|&&r| r >= 0)
                .map(|&r| r as usize)
                .filter(|&r| ok(r))
                .collect();
            let same_pin = usable.iter().copied().find(|&r| in_pin(r));
            let pick = same_pin.or(usable.first().copied());
            if let Some(r) = pick {
                found[j] = r as i64;
            }
            probe::check(&x.lat[p..=p], &x.lon[p..=p], |_, region, limits| {
                let c = Candidates {
                    k,
                    km,
                    within: |y, x, d| rows_within(&index, y, x, d),
                };
                pick_holds(region, limits, &c, pick, |r| {
                    let tier = u8::from(!in_pin(r));
                    Ok(ok(r).then_some(Usable { tier, reach: km }))
                })
                .map_err(|why| format!("neighbourhoods: {why}"))
            });
        }
        Ok(found)
    }
}
