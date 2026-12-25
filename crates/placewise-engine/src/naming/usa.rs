//! United States naming over the Census Bureau pack (placewise.engine.naming.usa, docs/naming.md):
//! counties, census places corrected by the ZIP Codes' postal cities in metro areas, the metro's
//! principal city, NYC's boroughs, ZCTAs, and the CBSA, CSA and curated regions.

use std::collections::BTreeMap;
use std::sync::OnceLock;

use placewise_pack::{Container, Error};

use super::common::{geonames_inside, polygon, population, skip_near, within};
use super::rules::extends;
use super::{ADMIN2, BOROUGH, Base, Boundaries, CITY, Ctx, LOCALITY, Make, Named, POSTAL, SUBLOCALITY};
use crate::admin::pick;
use crate::answer::Rule;
use crate::catalog::{Catalog, LayerId};
use crate::consts::{REGIONS, USA_CBSA, USA_COUNTIES, USA_CSA, USA_PLACES, USA_POSTAL_CITIES, USA_ZCTA};

struct Places {
    incorporated: Vec<bool>,
    population: Vec<Option<f64>>,
}

struct Counties {
    admin1: Vec<i64>,
    borough: Vec<bool>,
    cbsa: Vec<i64>,
    metro: Vec<bool>,
    csa: Vec<i64>,
    head: Vec<i64>,
}

pub struct Usa {
    county: LayerId,
    place: LayerId,
    postal: Option<LayerId>,
    postal_cities: Option<LayerId>,
    regions: Option<LayerId>,
    cbsa: Option<LayerId>,
    csa: Option<LayerId>,
    places: OnceLock<Places>,
    counties: OnceLock<Counties>,
    zcta: OnceLock<Vec<i64>>,
}

fn row_of(values: &crate::catalog::Strs) -> BTreeMap<&str, i64> {
    let mut out = BTreeMap::new();
    for (i, v) in values.iter().enumerate() {
        out.insert(v, i as i64); // the last row with an id, as a dict comprehension keeps
    }
    out
}

impl Usa {
    pub fn new<C: Container>(cat: &Catalog<C>, p: usize) -> Option<Self> {
        let any = |name: &str| cat.in_pack(p, name);
        // the ZIP Code areas: the usa pack's own (older packs), else the usa-zip pack's
        let postal = any(USA_ZCTA).or_else(|| (0..cat.packs().len()).find_map(|q| cat.in_pack(q, USA_ZCTA)));
        Some(Self {
            county: any(USA_COUNTIES)?,
            place: any(USA_PLACES)?,
            postal,
            postal_cities: any(USA_POSTAL_CITIES),
            regions: any(REGIONS),
            cbsa: any(USA_CBSA),
            csa: any(USA_CSA),
            places: OnceLock::new(),
            counties: OnceLock::new(),
            zcta: OnceLock::new(),
        })
    }

    pub fn county(&self) -> LayerId {
        self.county
    }

    /// The layer whose areas carry the postal cities: the ZIP Code areas when open, else the
    /// usa pack's postal_cities.
    fn postal_areas(&self) -> Option<LayerId> {
        self.postal.or(self.postal_cities)
    }

    fn places<C: Container>(&self, cat: &Catalog<C>) -> Result<&Places, Error> {
        if let Some(p) = self.places.get() {
            return Ok(p);
        }
        let class = cat.strs_or_empty(self.place, "class")?;
        let made = Places {
            incorporated: (0..cat.count(self.place))
                .map(|r| class.get(r) == "incorporated")
                .collect(),
            population: population(cat, self.place)?,
        };
        Ok(self.places.get_or_init(|| made))
    }

    fn counties<C: Container>(&self, x: &Base<'_, C>) -> Result<&Counties, Error> {
        if let Some(c) = self.counties.get() {
            return Ok(c);
        }
        let cat = x.cat;
        let ids = cat.strs_or_empty(self.county, "id")?;
        let states = cat.strs_or_empty(self.county, "state")?;
        let n = cat.count(self.county);
        let admin1 = (0..n)
            .map(|r| {
                x.admin
                    .admin1_row_of_id
                    .get(&format!("iso:US-{}", states.get(r)))
                    .copied()
                    .unwrap_or(-1)
            })
            .collect();
        let borough = (0..n)
            .map(|r| {
                let id = ids.get(r);
                let tail = id.rsplit_once(':').map_or(id, |(_, t)| t);
                x.tables.nyc_boroughs.contains_key(tail)
            })
            .collect();
        let member = |key: Option<LayerId>, field: &str| -> Result<Vec<i64>, Error> {
            let codes = cat.strs_or_empty(self.county, field)?;
            let Some(key) = key else { return Ok(vec![-1; n]) };
            let of = cat.strs_or_empty(key, "code")?;
            let of = row_of(&of);
            Ok((0..n)
                .map(|r| {
                    let c = codes.get(r);
                    if c.is_empty() {
                        -1
                    } else {
                        of.get(c).copied().unwrap_or(-1)
                    }
                })
                .collect())
        };
        let cbsa = member(self.cbsa, "cbsa")?;
        let metro_of: Vec<bool> = match self.cbsa {
            Some(k) => {
                let t = cat.strs_or_empty(k, "type")?;
                (0..cat.count(k)).map(|r| t.get(r) == "metro").collect()
            }
            None => Vec::new(),
        };
        let metro = cbsa.iter().map(|&c| c >= 0 && metro_of[c as usize]).collect();
        let head = self.heads(cat, &cbsa, &states)?;
        let made = Counties {
            admin1,
            borough,
            metro,
            csa: member(self.csa, "csa")?,
            cbsa,
            head,
        };
        Ok(self.counties.get_or_init(|| made))
    }

    /// Per county, the place row of its CBSA's largest principal city in the county's state
    /// (principal_cities lists them largest first), -1 for none.
    fn heads<C: Container>(
        &self,
        cat: &Catalog<C>,
        cbsa: &[i64],
        states: &crate::catalog::Strs,
    ) -> Result<Vec<i64>, Error> {
        let Some(key) = self.cbsa else {
            return Ok(vec![-1; cbsa.len()]);
        };
        let ids = cat.strs_or_empty(self.place, "id")?;
        let place_row = row_of(&ids);
        let place_states = cat.strs_or_empty(self.place, "state")?;
        let principal = cat.strs_or_empty(key, "principal_cities")?;
        let lists: Vec<Vec<i64>> = (0..cat.count(key))
            .map(|r| {
                principal
                    .get(r)
                    .split(',')
                    .filter_map(|i| place_row.get(i).copied())
                    .collect()
            })
            .collect();
        Ok(cbsa
            .iter()
            .enumerate()
            .map(|(c, &row)| {
                if row < 0 {
                    return -1;
                }
                let state = states.get(c);
                lists[row as usize]
                    .iter()
                    .copied()
                    .find(|&p| place_states.get(p as usize) == state)
                    .unwrap_or(-1)
            })
            .collect())
    }

    /// Per row of the postal areas, the place row of its postal city (-1: none).
    fn zcta<C: Container>(&self, cat: &Catalog<C>) -> Result<&[i64], Error> {
        if let Some(z) = self.zcta.get() {
            return Ok(z);
        }
        let made = match self.postal_areas() {
            Some(key) => {
                let ids = cat.strs_or_empty(self.place, "id")?;
                let place_row = row_of(&ids);
                let postal = cat.strs_or_empty(key, "postal_place")?;
                (0..cat.count(key))
                    .map(|r| place_row.get(postal.get(r)).copied().unwrap_or(-1))
                    .collect()
            }
            None => Vec::new(),
        };
        Ok(self.zcta.get_or_init(|| made))
    }

    pub fn boundaries<C: Container>(
        &self,
        x: &mut Base<'_, C>,
        pts: Vec<usize>,
    ) -> Result<Boundaries, Error> {
        let (lat, lon) = pick(x.lat, x.lon, &pts);
        let (county, rule) = polygon(x.cat, self.county, &lat, &lon, x.tables.shore_km)?;
        let admin1 = &self.counties(x)?.admin1;
        let fixed = x.fix_admin1(
            &pts,
            county
                .iter()
                .map(|&c| if c >= 0 { admin1[c as usize] } else { -1 }),
        );
        Ok(Boundaries {
            pts,
            rows: county,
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
        let (cat, t) = (x.cat, x.tables);
        let pts = &b.pts;
        let m = pts.len();
        let (lat, lon) = pick(x.lat, x.lon, pts);
        let county = &b.rows;
        for (j, &p) in pts.iter().enumerate() {
            out.put(ADMIN2, p, self.county, county[j], b.rules[j], Make::Own);
            if b.fixed[j] {
                out.admin1[p] = Some((self.county, Rule::State));
            }
        }
        let place_tab = self.places(cat)?;
        let counties = self.counties(x)?;
        let (place, prule) = self.places_of(x, &lat, &lon, &b.rules)?;
        placewise_pack::probe::stage(crate::area::stage::UNITS);
        let zcta = match self.postal_areas() {
            Some(k) => {
                for &p in pts {
                    out.by_zip[p] = true;
                }
                cat.polygons(k)?.query(&lat, &lon, true)
            }
            None => vec![-1; m],
        };
        placewise_pack::probe::stage(crate::area::stage::NAMES);
        if let Some(k) = self.postal {
            for (j, &p) in pts.iter().enumerate() {
                out.put(POSTAL, p, k, zcta[j], Rule::Polygon, Make::Own);
            }
        }
        // the ZIP Code's postal city, in a metro area, if it isn't the point's place and is near
        let zt = self.zcta(cat)?;
        let postal: Vec<i64> = (0..m)
            .map(|j| {
                let c = county[j];
                let metro = c >= 0 && counties.metro[c as usize];
                let r = if zcta[j] >= 0 && metro && !zt.is_empty() {
                    zt[zcta[j] as usize]
                } else {
                    -1
                };
                if r == place[j] { -1 } else { r }
            })
            .collect();
        let (postal, _) = within(cat, self.place, &lat, &lon, &postal, t.postal_city_km)?;
        // locality and city by the module's rules
        let names = cat.strs_or_empty(self.place, "name")?;
        let inc = |r: i64| r >= 0 && place_tab.incorporated[r as usize];
        let (mut locality, mut city) = (vec![-1i64; m], vec![-1i64; m]);
        let (mut lrule, mut crule) = (vec![Rule::None; m], vec![Rule::None; m]);
        let mut rolled = vec![false; m];
        for j in 0..m {
            let (pl, po) = (place[j], postal[j]);
            let cdp = pl >= 0 && !inc(pl);
            let postal_inc = inc(po);
            let ext = cdp && postal_inc && extends(names.get(pl as usize), names.get(po as usize));
            let small =
                pl >= 0 && place_tab.population[pl as usize].is_some_and(|p| p < t.cdp_keep_population);
            rolled[j] = cdp && po >= 0 && ((postal_inc && !ext) || (!postal_inc && small));
            let takes = rolled[j] || (pl < 0 && po >= 0);
            (locality[j], lrule[j]) = if takes { (po, Rule::Postal) } else { (pl, prule[j]) };
            let under = cdp && !rolled[j] && postal_inc;
            (city[j], crule[j]) = if under {
                (po, Rule::Postal)
            } else {
                (locality[j], lrule[j])
            };
        }
        // no locality: the metro's largest principal city in the state, if near
        let head: Vec<i64> = (0..m)
            .map(|j| {
                if locality[j] < 0 && county[j] >= 0 {
                    counties.head[county[j] as usize]
                } else {
                    -1
                }
            })
            .collect();
        let (head, head_km) = within(cat, self.place, &lat, &lon, &head, t.metro_city_km)?;
        for j in 0..m {
            if locality[j] < 0 && head[j] >= 0 {
                (city[j], crule[j]) = (head[j], Rule::Metro);
                out.city_km[pts[j]] = Some(head_km[j]); // how far outside the city
            }
        }
        for (j, &p) in pts.iter().enumerate() {
            out.put(LOCALITY, p, self.place, locality[j], lrule[j], Make::Own);
            out.put(CITY, p, self.place, city[j], crule[j], Make::Own);
            if city[j] < 0 {
                out.put(CITY, p, x.cities.layer, x.c.city[p], Rule::Score, Make::Own);
            }
            let c = county[j];
            if c >= 0 && counties.borough[c as usize] {
                out.put(BOROUGH, p, self.county, c, Rule::Name, Make::Borough);
            }
        }
        let found = sublocality_inside(x, out, self.place, pts, &place)?;
        for j in 0..m {
            if rolled[j] && found[j] < 0 {
                // the CDP, under its postal city
                out.put(
                    SUBLOCALITY,
                    pts[j],
                    self.place,
                    place[j],
                    Rule::Polygon,
                    Make::Sublocality,
                );
            }
        }
        let mut statistical = Vec::new();
        for (key, rows) in [(self.cbsa, &counties.cbsa), (self.csa, &counties.csa)] {
            if let Some(key) = key {
                let per: Vec<i64> = county
                    .iter()
                    .map(|&c| if c >= 0 { rows[c as usize] } else { -1 })
                    .collect();
                statistical.push((key, per));
            }
        }
        out.set_regions(cat, pts, &lat, &lon, self.regions, &statistical)?;
        skip_near(cat, x.cities, self.place, x.c, pts, &locality, &city)
    }

    /// The census place per point; points off the clipped shore (no county) reach the nearest.
    fn places_of<C: Container>(
        &self,
        x: &Ctx<'_, C>,
        lat: &[f64],
        lon: &[f64],
        county_rule: &[Rule],
    ) -> Result<(Vec<i64>, Vec<Rule>), Error> {
        let (mut place, mut rule) = polygon(x.cat, self.place, lat, lon, 0.0)?;
        let water: Vec<usize> = (0..place.len())
            .filter(|&j| place[j] < 0 && county_rule[j] != Rule::Polygon)
            .collect();
        if !water.is_empty() {
            let (wl, wo) = pick(lat, lon, &water);
            let (wp, wr) = polygon(x.cat, self.place, &wl, &wo, x.tables.shore_km)?;
            for (k, &j) in water.iter().enumerate() {
                (place[j], rule[j]) = (wp[k], wr[k]);
            }
        }
        Ok((place, rule))
    }
}

/// The sublocality: the nearest GeoNames place within sublocality_km in the point's own
/// `feature` of layer `key`, not named like its locality, city or borough. Returns the city rows
/// found (-1: none).
pub fn sublocality_inside<C: Container>(
    x: &Ctx<'_, C>,
    out: &mut Named,
    key: LayerId,
    pts: &[usize],
    feature: &[i64],
) -> Result<Vec<i64>, Error> {
    let _s = crate::margins::Stage::set(crate::area::stage::SUBLOCALITY);
    let names: Vec<[Option<String>; 3]> = pts
        .iter()
        .map(|&p| {
            [LOCALITY, CITY, BOROUGH].map(|f| {
                out.fields[f][p]
                    .as_ref()
                    .map(|k| x.pick_name(k))
                    .transpose()
                    .ok()
                    .flatten()
            })
        })
        .collect();
    let found = geonames_inside(
        x.cat,
        x.cities,
        (x.lat, x.lon),
        key,
        pts,
        feature,
        x.c,
        x.tables.sublocality_km,
        &x.tables.sublocality_excluded,
        |j, _, name| {
            names[j]
                .iter()
                .flatten()
                .any(|n| super::rules::same_name(name, n))
        },
    )?;
    for (j, &p) in pts.iter().enumerate() {
        if found[j] >= 0 {
            out.put(
                SUBLOCALITY,
                p,
                x.cities.layer,
                found[j],
                Rule::Inside,
                Make::Sublocality,
            );
        }
    }
    Ok(found)
}
