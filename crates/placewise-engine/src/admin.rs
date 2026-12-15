//! Country and admin1 for every point at once, the worldview mapping and disputed areas
//! (placewise.engine._admin).
//!
//! - country: the containing polygon; outside every polygon, the nearest country within
//!   TERRITORIAL_KM (rule "offshore"). The point's disputed area (on land; offshore, the nearest
//!   one held by the same country within TERRITORIAL_KM) and the polygon are then mapped through
//!   the worldview order. Country packs' units may correct the country first
//!   ([`crate::borders`]).
//! - admin1: the containing polygon if it belongs to that country, else the nearest of its admin1
//!   features within TERRITORIAL_KM ("nearest" on land, "offshore" at sea); in a disputed area,
//!   the admin1 the deciding entry's table gives it (rule "worldview").

use std::collections::{BTreeMap, BTreeSet};
use std::sync::OnceLock;

use placewise_pack::{Container, Error};

use crate::answer::{Admin as Answer, Offshore, Rule};
use crate::catalog::{Catalog, LayerId, best_per_query};
use crate::consts::{ADMIN1, CITIES, COUNTRIES, TERRITORIAL_KM, WATER_SEARCH_KM, WORLDVIEWS};
use crate::worldview::{Curated, Dispute, Order, Worldviews};

/// The world layers country and admin1 are read from, and what is derived from them once.
pub struct Admin {
    pub countries: Option<LayerId>,
    pub admin1: Option<LayerId>,
    /// the disputed areas (the worldviews layer of the first pack that has one)
    pub areas: Option<LayerId>,
    pub worldviews: Option<Worldviews>,
    /// per admin1 feature, the countries row of its unit (adm0_a3), or -1
    pub admin1_country: Vec<i64>,
    /// per admin1 feature, the country of another sovereign its ISO code names, or -1
    pub admin1_foreign: Vec<i64>,
    /// per admin1 feature: in a unit that is nobody's country, so never reported as it stands
    pub admin1_unanswered: Vec<bool>,
    /// admin1 id -> row ("iso:US-CA")
    pub admin1_row_of_id: BTreeMap<String, i64>,
    de_facto_units: Vec<String>,
    codes: OnceLock<Codes>,
}

/// Country codes as small integers, shared by the cities' country column and claimants.
pub struct Codes {
    pub vocab: BTreeMap<String, i64>,
    /// per countries row: its claimants' code ints, then -1 to the common width
    pub claimants: Vec<Vec<i64>>,
    /// per countries row, its own code int (-1: unknown)
    pub country: Vec<i64>,
}

impl Admin {
    pub fn new<C: Container>(cat: &Catalog<C>, curated: &Curated) -> Result<Self, Error> {
        let countries = cat.first(COUNTRIES);
        let admin1 = cat.first(ADMIN1);
        let areas = cat.first(WORLDVIEWS);
        let worldviews = match countries {
            Some(c) => Some(Worldviews::new(cat, c, areas, curated)?),
            None => None,
        };
        let mut out = Self {
            countries,
            admin1,
            areas,
            worldviews,
            admin1_country: Vec::new(),
            admin1_foreign: Vec::new(),
            admin1_unanswered: Vec::new(),
            admin1_row_of_id: BTreeMap::new(),
            de_facto_units: curated.de_facto_units.iter().map(|(u, _)| u.clone()).collect(),
            codes: OnceLock::new(),
        };
        if let Some(a1) = admin1 {
            let n = cat.count(a1);
            let ids: Vec<String> = cat.strs_or_empty(a1, "id")?.iter().map(String::from).collect();
            for (i, id) in ids.iter().enumerate() {
                out.admin1_row_of_id.insert(id.clone(), i as i64);
            }
            let adm0 = cat
                .strs(a1, "adm0_a3")?
                .map(|s| s.iter().map(String::from).collect::<Vec<_>>());
            out.admin1_country = match (&out.worldviews, &adm0) {
                (Some(wv), Some(adm0)) => adm0
                    .iter()
                    .map(|c| wv.row_of_adm0.get(c).copied().unwrap_or(-1))
                    .collect(),
                _ => vec![-1; n],
            };
            out.admin1_foreign = match &out.worldviews {
                Some(wv) => wv.foreign_rows(&ids, adm0.as_deref()),
                None => vec![-1; n],
            };
            out.admin1_unanswered = match &out.worldviews {
                Some(wv) => {
                    let units: BTreeSet<i64> = out
                        .de_facto_units
                        .iter()
                        .map(|u| wv.row_of_adm0.get(u).copied().unwrap_or(-2))
                        .collect();
                    out.admin1_country.iter().map(|c| units.contains(c)).collect()
                }
                None => vec![false; n],
            };
        }
        Ok(out)
    }

    /// Country codes as integers (built on first use: it reads the cities' country column).
    pub fn codes<C: Container>(&self, cat: &Catalog<C>) -> Result<&Codes, Error> {
        if let Some(c) = self.codes.get() {
            return Ok(c);
        }
        let mut vocab: BTreeMap<String, i64> = BTreeMap::new();
        let add = |code: &str, vocab: &mut BTreeMap<String, i64>| {
            if !vocab.contains_key(code) {
                let n = vocab.len() as i64;
                vocab.insert(code.to_string(), n);
            }
        };
        if let Some(cities) = cat.first(CITIES) {
            if let Some(country) = cat.strs(cities, "country")? {
                let distinct: BTreeSet<&str> = country.iter().collect();
                for c in distinct {
                    add(c, &mut vocab);
                }
            }
        }
        if let Some(wv) = &self.worldviews {
            for c in &wv.code {
                add(c, &mut vocab);
            }
        }
        vocab.remove(""); // an unknown country matches nothing
        let (claimants, country) = match &self.worldviews {
            Some(wv) => {
                let rows: Vec<Vec<i64>> = wv
                    .claimant_rows
                    .iter()
                    .map(|claim| {
                        claim
                            .iter()
                            .filter_map(|&r| vocab.get(&wv.code[r as usize]).copied())
                            .collect()
                    })
                    .collect();
                let width = rows.iter().map(Vec::len).max().unwrap_or(1);
                let padded = rows
                    .into_iter()
                    .map(|mut r| {
                        r.resize(width, -1);
                        r
                    })
                    .collect();
                let own = wv
                    .code
                    .iter()
                    .map(|c| vocab.get(c).copied().unwrap_or(-1))
                    .collect();
                (padded, own)
            }
            None => (Vec::new(), Vec::new()),
        };
        Ok(self.codes.get_or_init(|| Codes {
            vocab,
            claimants,
            country,
        }))
    }

    /// Country (cidx, cmode) and the disputed area of each point, before the country packs'
    /// units and the worldview.
    pub fn places<C: Container>(&self, cat: &Catalog<C>, lat: &[f64], lon: &[f64]) -> Result<Answer, Error> {
        let mut a = Answer::new(lat.len());
        if let Some(countries) = self.countries {
            let layer = cat.polygons(countries)?;
            a.cidx = layer.query(lat, lon, true);
            let miss: Vec<usize> = (0..lat.len()).filter(|&i| a.cidx[i] < 0).collect();
            for i in 0..lat.len() {
                if a.cidx[i] >= 0 {
                    a.cmode[i] = Rule::Polygon;
                }
            }
            if !miss.is_empty() {
                let (ml, mo) = pick(lat, lon, &miss);
                let (q, f, d) = layer.near_boundary(&ml, &mo, TERRITORIAL_KM);
                for (j, b) in best_per_query(&q, &d, miss.len()).into_iter().enumerate() {
                    if b >= 0 {
                        a.cidx[miss[j]] = f[b as usize];
                        a.cmode[miss[j]] = Rule::Offshore;
                    }
                }
            }
        }
        a.area = self.areas_of(cat, &a, lat, lon)?;
        Ok(a)
    }

    fn areas_of<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<Vec<i64>, Error> {
        let mut out = vec![-1; lat.len()];
        let Some(areas) = self.worldviews.as_ref().and_then(|w| w.areas.as_ref()) else {
            return Ok(out);
        };
        let wv = self.worldviews.as_ref().expect("areas come with worldviews");
        let layer = cat.polygons(areas.layer)?;
        let land: Vec<usize> = (0..lat.len()).filter(|&i| a.cmode[i] == Rule::Polygon).collect();
        if !land.is_empty() {
            let (ll, lo) = pick(lat, lon, &land);
            for (j, r) in layer.query(&ll, &lo, true).into_iter().enumerate() {
                out[land[j]] = r;
            }
        }
        let off: Vec<usize> = (0..lat.len()).filter(|&i| a.cmode[i] == Rule::Offshore).collect();
        if !off.is_empty() {
            let (ol, oo) = pick(lat, lon, &off);
            let (q, f, d) = layer.near_boundary(&ol, &oo, TERRITORIAL_KM);
            let keep: Vec<usize> = (0..q.len())
                .filter(|&k| {
                    areas.holder[f[k] as usize] == wv.de_facto_row[a.cidx[off[q[k] as usize]] as usize]
                })
                .collect();
            let (kq, kd): (Vec<i64>, Vec<f64>) = keep.iter().map(|&k| (q[k], d[k])).unzip();
            for (j, b) in best_per_query(&kq, &kd, off.len()).into_iter().enumerate() {
                if b >= 0 {
                    out[off[j]] = f[keep[b as usize]];
                }
            }
        }
        Ok(out)
    }

    /// The worldview, admin1 and the admin1 of another sovereign, once the country is final.
    pub fn finish<C: Container>(
        &self,
        cat: &Catalog<C>,
        order: &Order,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<(), Error> {
        let n = lat.len();
        match &self.worldviews {
            Some(wv) => (a.view, a.applied) = wv.answer(order, &a.cidx, &a.area),
            None => (a.view, a.applied) = (vec![-1; n], vec![crate::worldview::APPLIED_DE_FACTO; n]),
        }
        self.admin1_of(cat, a, lat, lon)?;
        self.admin1_of_view(order, a);
        a.foreign = a
            .aidx
            .iter()
            .map(|&ai| {
                if ai >= 0 && self.admin1.is_some() {
                    self.admin1_foreign[ai as usize]
                } else {
                    -1
                }
            })
            .collect();
        Ok(())
    }

    fn admin1_of<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<(), Error> {
        let n = lat.len();
        a.aidx = vec![-1; n];
        a.amode = vec![Rule::None; n];
        let Some(admin1) = self.admin1.filter(|&l| cat.count(l) > 0) else {
            return Ok(());
        };
        let owner = &self.admin1_country;
        let has_own: Vec<bool> = match &self.worldviews {
            Some(wv) => {
                let mut h = vec![false; wv.n];
                for &o in owner.iter().filter(|&&o| o >= 0) {
                    h[o as usize] = true;
                }
                h
            }
            None => Vec::new(),
        };
        let unrestricted = |i: usize| -> bool {
            if self.worldviews.is_some() {
                !has_own[a.cidx[i].max(0) as usize]
            } else {
                true
            }
        };
        let layer = cat.polygons(admin1)?;
        let found = layer.query(lat, lon, true);
        let mut need = Vec::new();
        let mut aidx = vec![-1i64; n];
        let mut amode = vec![Rule::None; n];
        for i in 0..n {
            let land = a.cidx[i] >= 0;
            let f = found[i];
            let ok = f >= 0 && land && (owner[f.max(0) as usize] == a.cidx[i] || unrestricted(i));
            if ok {
                aidx[i] = f;
                amode[i] = Rule::Polygon;
            } else if land {
                need.push(i);
            }
        }
        if !need.is_empty() {
            let (nl, no) = pick(lat, lon, &need);
            let (q, f, d) = layer.near_boundary(&nl, &no, TERRITORIAL_KM);
            let keep: Vec<usize> = (0..q.len())
                .filter(|&k| {
                    let i = need[q[k] as usize];
                    owner[f[k] as usize] == a.cidx[i] || unrestricted(i)
                })
                .collect();
            let (kq, kd): (Vec<i64>, Vec<f64>) = keep.iter().map(|&k| (q[k], d[k])).unzip();
            for (j, b) in best_per_query(&kq, &kd, need.len()).into_iter().enumerate() {
                if b >= 0 {
                    let i = need[j];
                    aidx[i] = f[keep[b as usize]];
                    amode[i] = if a.cmode[i] == Rule::Polygon {
                        Rule::Nearest
                    } else {
                        Rule::Offshore
                    };
                }
            }
        }
        a.aidx = aidx;
        a.amode = amode;
        Ok(())
    }

    /// In a disputed area, the admin1 the deciding entry's table gives it; admin1 features of
    /// units that are nobody's country are never reported as they stand.
    fn admin1_of_view(&self, order: &Order, a: &mut Answer) {
        let (Some(_), Some(wv)) = (self.admin1, &self.worldviews) else {
            return;
        };
        let mut tables: BTreeMap<u16, Option<Vec<i64>>> = BTreeMap::new();
        for i in 0..a.len() {
            if a.area[i] < 0 {
                continue;
            }
            let entry = a.applied[i];
            let rows = tables
                .entry(entry)
                .or_insert_with(|| wv.admin1_rows(order.label(entry), &self.admin1_row_of_id));
            if let Some(rows) = rows {
                let found = rows[a.area[i] as usize];
                if found >= 0 {
                    a.aidx[i] = found;
                    a.amode[i] = Rule::Worldview;
                }
            }
        }
        for i in 0..a.len() {
            if a.aidx[i] >= 0 && self.admin1_unanswered[a.aidx[i] as usize] {
                a.aidx[i] = -1;
                a.amode[i] = Rule::Worldview; // a country pack may still fill it
            }
        }
    }

    /// Per point: on land where a country pack may name the country reported (after the
    /// worldview): no admin1 coded for another country under it (Crimea's iso:UA-43 in Russia).
    pub fn undisputed(&self, a: &Answer, i: usize) -> bool {
        a.cidx[i] >= 0 && a.foreign[i] < 0
    }

    /// The ISO alpha-2 code of the country point i is reported in, or "".
    pub fn iso2_of_view<'s>(&'s self, a: &Answer, i: usize) -> &'s str {
        match &self.worldviews {
            Some(wv) if a.view[i] >= 0 => &wv.iso2[a.view[i] as usize],
            _ => "",
        }
    }

    /// The country code ints a city may have for point i (-1 padded; all -1: any).
    pub fn allowed<C: Container>(&self, cat: &Catalog<C>, a: &Answer, i: usize) -> Result<Vec<i64>, Error> {
        if self.worldviews.is_none() {
            return Ok(vec![-1]);
        }
        let codes = self.codes(cat)?;
        let mut out = codes.claimants[a.cidx[i] as usize].clone();
        let of = |r: i64| if r >= 0 { codes.country[r as usize] } else { -1 };
        out.push(of(a.view[i]));
        out.push(of(a.foreign[i]));
        Ok(out)
    }

    /// The facts of point i's `Disputed` (on land or in territorial waters), or None when it is
    /// in no disputed area and its admin1 is coded for its own country. `admin1_name`: the name
    /// of admin1 row `ai`, as its Place has it.
    pub fn disputed(
        &self,
        ci: i64,
        area: i64,
        foreign: i64,
        applied: &str,
        admin1_name: impl FnOnce() -> String,
    ) -> Option<Dispute> {
        let wv = self.worldviews.as_ref()?;
        let mut found = wv.dispute(ci, area, applied);
        if found.is_none() && foreign >= 0 {
            let c = ci as usize;
            let legacy = wv.areas.is_none();
            let claimants = if legacy {
                wv.claimant_rows[c]
                    .iter()
                    .map(|&r| wv.code[r as usize].clone())
                    .collect()
            } else {
                BTreeSet::from([wv.code[c].clone()])
            };
            let views = if legacy {
                wv.views(c)
            } else {
                vec![(crate::consts::DE_FACTO.to_string(), wv.code[c].clone())]
            };
            found = Some(Dispute {
                name: admin1_name(),
                claimants,
                administered_by: wv.code[c].clone(),
                views,
            });
        }
        let mut d = found?;
        if foreign >= 0 {
            d.claimants.insert(wv.code[foreign as usize].clone());
        }
        Some(d)
    }

    /// Far offshore (in no country), the nearest country's boundary within WATER_SEARCH_KM
    /// (placewise.engine._nearby.references.water).
    pub fn offshore<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<Offshore, Error> {
        let n = lat.len();
        let mut out = Offshore {
            water: vec![-1; n],
            water_km: vec![f64::INFINITY; n],
            water_at: vec![(f64::NAN, f64::NAN); n],
        };
        let far: Vec<usize> = (0..n).filter(|&i| a.cidx[i] < 0).collect();
        let Some(countries) = self.countries else {
            return Ok(out);
        };
        if far.is_empty() {
            return Ok(out);
        }
        let (fl, fo) = pick(lat, lon, &far);
        let found = cat
            .polygons(countries)?
            .nearest_boundary(&fl, &fo, Some(WATER_SEARCH_KM));
        for (j, &i) in far.iter().enumerate() {
            out.water[i] = found.feature[j];
            out.water_km[i] = found.km[j];
            out.water_at[i] = (found.lat[j], found.lon[j]);
        }
        Ok(out)
    }
}

/// The coordinates of points `pts`.
pub fn pick(lat: &[f64], lon: &[f64], pts: &[usize]) -> (Vec<f64>, Vec<f64>) {
    (
        pts.iter().map(|&i| lat[i]).collect(),
        pts.iter().map(|&i| lon[i]).collect(),
    )
}
