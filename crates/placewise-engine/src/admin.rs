//! Country and admin1 for every point at once, the worldview mapping and disputed areas
//! (placewise.engine._admin).
//!
//! - country: the containing polygon; outside every polygon, the nearest country within
//!   TERRITORIAL_KM (rule "offshore"). The point's disputed area (on land; offshore, the nearest
//!   one held by the same country within TERRITORIAL_KM) and the polygon are then mapped through
//!   the worldview order. Country packs' units may correct the country first
//!   ([`crate::borders`]).
//! - admin1: the containing polygon if it belongs to that country, else the nearest of its admin1
//!   features within TERRITORIAL_KM, refined by the packs' official states ([`crate::states`]) (none in an unnamed polygon, and unnamed ones are never nearest) ("nearest" on land, "offshore" at sea); where the worldview
//!   tables have entries about the point's admin-1, disputed area or country, the admin1 the
//!   deciding entry gives it (rule "worldview"), a view-only unit (Hong Kong under CN), or none;
//!   and the admin-1 polygon as the admin-2 where the entry demotes it.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::{Arc, OnceLock};

use placewise_pack::{Container, Error, probe};

use crate::answer::{Admin as Answer, Coast, Offshore, Rule};
use crate::catalog::{Catalog, LayerId, best_per_query};
use crate::consts::{
    ADMIN1, CITIES, COUNTRIES, POSTAL_TERRITORIES, TERRITORIAL_KM, TERRITORY_CODES, WATER_SEARCH_KM,
    WORLDVIEWS,
};
use crate::states::States;
use crate::viewtables::{Feature, ViewTables};
use crate::worldview::{Dispute, Order, Worldviews};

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
    /// admin1 rows by their id's fid
    pub admin1_row_of_fid: BTreeMap<u64, i64>,
    /// the admin1 rows the worldview tables have entries about (Kinmen, Crimea), and the entries
    pub subs: BTreeMap<usize, Feature>,
    /// every pack's official states, which refine the admin1 layer's outlines
    pub states: Option<Arc<States>>,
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
    /// `tables`: the worldview tables (the packs', else the built-in ones).
    pub fn new<C: Container>(cat: &Catalog<C>, tables: ViewTables) -> Result<Self, Error> {
        let countries = cat.first(COUNTRIES);
        let admin1 = cat.first(ADMIN1);
        let areas = cat.first(WORLDVIEWS);
        let worldviews = match countries {
            Some(c) => {
                // the built-in tables are about the real world: a world they know nothing of
                // answers from its own Natural Earth columns
                let ids = cat.strs_or_empty(c, "id")?;
                let fits = !tables.builtin || ids.iter().any(|i| tables.knows(placewise_pack::fid(i)));
                let tables = if fits {
                    tables
                } else {
                    ViewTables::from_columns(cat, c, areas)?
                };
                Some(Worldviews::new(cat, c, areas, tables)?)
            }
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
            admin1_row_of_fid: BTreeMap::new(),
            subs: BTreeMap::new(),
            states: None,
            codes: OnceLock::new(),
        };
        if let Some(a1) = admin1 {
            let n = cat.count(a1);
            let ids: Vec<String> = cat.strs_or_empty(a1, "id")?.iter().map(String::from).collect();
            for (i, id) in ids.iter().enumerate() {
                out.admin1_row_of_id.insert(id.clone(), i as i64);
                let f = placewise_pack::fid(id);
                out.admin1_row_of_fid.insert(f, i as i64);
                if let Some(feature) = out.worldviews.as_ref().and_then(|wv| wv.tables.feature(f)) {
                    out.subs.insert(i, feature);
                }
            }
            let columns = out.worldviews.as_ref().is_some_and(|wv| wv.tables.columns);
            let listed: Vec<bool> = (0..n).map(|i| columns || out.subs.contains_key(&i)).collect();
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
                Some(wv) => wv.foreign_rows(&ids, adm0.as_deref(), &listed),
                None => vec![-1; n],
            };
            // the admin1 features of units answered de facto as another country, or as none
            // (Siachen Glacier's, in India; Bir Tawil's): never answered as they stand
            out.admin1_unanswered = match &out.worldviews {
                Some(wv) => out
                    .admin1_country
                    .iter()
                    .map(|&c| c >= 0 && wv.de_facto_row[c as usize] != c)
                    .collect(),
                None => vec![false; n],
            };
            out.states = out.official_states(cat)?.map(Arc::new);
        }
        Ok(out)
    }

    /// The packs' official states ([`crate::states`]). A unit that is a world admin1 may answer it
    /// only in that admin1's own country, and never one the worldview tables have entries about.
    fn official_states<C: Container>(&self, cat: &Catalog<C>) -> Result<Option<States>, Error> {
        let Some(wv) = &self.worldviews else {
            return Ok(None);
        };
        let listed = self.subs.keys().map(|&r| r as i64).collect();
        States::new(cat, &self.admin1_row_of_id, listed, |r, country| {
            let c = self.admin1_country[r];
            c >= 0 && wv.code[c as usize] == country && !self.admin1_unanswered[r]
        })
    }

    /// The official states over the admin1 layer's outlines, outside every disputed area and
    /// every admin1 the worldview tables have entries about.
    fn refine<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
        shore_km: f64,
    ) -> Result<(), Error> {
        let (Some(states), Some(wv)) = (&self.states, &self.worldviews) else {
            return Ok(());
        };
        let code: Vec<Option<&str>> = (0..a.len())
            .map(|i| {
                let c = usize::try_from(a.cidx[i]).ok()?;
                let own = wv.de_facto_row[c] == a.cidx[i];
                (own && a.area[i] < 0 && !states.listed.contains(&a.aidx[i])).then(|| wv.code[c].as_str())
            })
            .collect();
        a.state = states.find(cat, lat, lon, &code, &a.aidx, shore_km)?;
        for i in 0..a.len() {
            if let Some(s) = a.state[i] {
                if s.admin1 >= 0 {
                    a.aidx[i] = s.admin1;
                }
                a.amode[i] = s.rule;
            }
        }
        Ok(())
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
        self.places_coast(cat, lat, lon, false)
    }

    /// [`Admin::places`]; with `coast`, each point outside every country polygon also gets its
    /// nearest country border at any distance ([`Answer::coast`]), and the territorial sea is
    /// read from it: the nearest border within TERRITORIAL_KM, the lowest angle then the lowest
    /// rank, is the feature the per-feature search would pick.
    pub fn places_coast<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        coast: bool,
    ) -> Result<Answer, Error> {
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
            if coast {
                a.coast = vec![None; lat.len()];
                let (ml, mo) = pick(lat, lon, &miss);
                // at any distance, which an area probe can't prove: the country is decided by the
                // borders within TERRITORIAL_KM, checked below as the per-feature search checks
                // them; the sea proves its margin itself (water.rs, margin_holds)
                let near = probe::quiet(|| layer.nearest_boundary(&ml, &mo, None));
                if probe::holds(&ml, &mo) {
                    layer.near_boundary(&ml, &mo, TERRITORIAL_KM);
                }
                for (j, &i) in miss.iter().enumerate() {
                    if near.feature[j] < 0 {
                        continue;
                    }
                    a.coast[i] = Some(Coast {
                        feature: near.feature[j],
                        km: near.km[j],
                        at: (near.lat[j], near.lon[j]),
                    });
                    if near.km[j] <= TERRITORIAL_KM {
                        a.cidx[i] = near.feature[j];
                        a.cmode[i] = Rule::Offshore;
                    }
                }
            } else if !miss.is_empty() {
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
        self.areas_of(cat, &mut a, lat, lon)?;
        Ok(a)
    }

    /// The disputed area of each point: on land, the one it is in; within the territorial sea, the
    /// nearest held by its country or drawn in it by Natural Earth (Bassas da India, which has no
    /// holder); farther out, the one it is in, whose Natural Earth country it then takes, so that
    /// the area's entries decide (Matthew Island, 70 km from New Caledonia's coast).
    fn areas_of<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<(), Error> {
        a.area = vec![-1; lat.len()];
        let Some(areas) = self.worldviews.as_ref().and_then(|w| w.areas.as_ref()) else {
            return Ok(());
        };
        let wv = self.worldviews.as_ref().expect("areas come with worldviews");
        let layer = cat.polygons(areas.layer)?;
        let ours = |f: usize, c: i64| {
            let ne = areas.ne_country[f];
            let held = wv.de_facto_row[c as usize];
            areas.holder[f] == held || (ne >= 0 && wv.de_facto_row[ne as usize] == held)
        };
        let land: Vec<usize> = (0..lat.len()).filter(|&i| a.cmode[i] == Rule::Polygon).collect();
        if !land.is_empty() {
            let (ll, lo) = pick(lat, lon, &land);
            for (j, r) in layer.query(&ll, &lo, true).into_iter().enumerate() {
                a.area[land[j]] = r;
            }
        }
        let off: Vec<usize> = (0..lat.len()).filter(|&i| a.cmode[i] == Rule::Offshore).collect();
        if !off.is_empty() {
            let (ol, oo) = pick(lat, lon, &off);
            let (q, f, d) = layer.near_boundary(&ol, &oo, TERRITORIAL_KM);
            let keep: Vec<usize> = (0..q.len())
                .filter(|&k| ours(f[k] as usize, a.cidx[off[q[k] as usize]]))
                .collect();
            let (kq, kd): (Vec<i64>, Vec<f64>) = keep.iter().map(|&k| (q[k], d[k])).unzip();
            for (j, b) in best_per_query(&kq, &kd, off.len()).into_iter().enumerate() {
                if b >= 0 {
                    a.area[off[j]] = f[keep[b as usize]];
                }
            }
        }
        let far: Vec<usize> = (0..lat.len()).filter(|&i| a.cidx[i] < 0).collect();
        if !far.is_empty() {
            let (fl, fo) = pick(lat, lon, &far);
            for (j, r) in layer.query(&fl, &fo, true).into_iter().enumerate() {
                if r >= 0 && areas.ne_country[r as usize] >= 0 {
                    let i = far[j];
                    a.area[i] = r;
                    a.cidx[i] = areas.ne_country[r as usize];
                    a.cmode[i] = Rule::Offshore;
                }
            }
        }
        Ok(())
    }

    /// The worldview, admin1 and the admin1 of another sovereign, once the country is final.
    /// `shore_km`: how far off the official states' shore a point still takes one.
    pub fn finish<C: Container>(
        &self,
        cat: &Catalog<C>,
        order: &Order,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
        shore_km: f64,
    ) -> Result<(), Error> {
        let n = lat.len();
        self.probe_subs(cat, lat, lon)?;
        placewise_pack::probe::stage(crate::area::stage::ADMIN1);
        self.admin1_of(cat, a, lat, lon)?;
        for (i, &r) in a.island_admin1.iter().enumerate() {
            if r >= 0 && a.amode[i] != Rule::Polygon {
                (a.aidx[i], a.amode[i]) = (r, Rule::Nearest);
            }
        }
        self.refine(cat, a, lat, lon, shore_km)?;
        a.sub = a
            .aidx
            .iter()
            .map(|&ai| {
                if ai >= 0 && self.subs.contains_key(&(ai as usize)) {
                    ai
                } else {
                    -1
                }
            })
            .collect();
        match &self.worldviews {
            Some(wv) => {
                let subs: Vec<Option<(usize, &Feature)>> = a
                    .sub
                    .iter()
                    .map(|&s| {
                        usize::try_from(s)
                            .ok()
                            .and_then(|s| self.subs.get(&s).map(|f| (s, f)))
                    })
                    .collect();
                (a.view, a.applied) = wv.answer(order, &a.cidx, &a.area, &subs);
            }
            None => (a.view, a.applied) = (vec![-1; n], vec![crate::worldview::APPLIED_DE_FACTO; n]),
        }
        self.admin1_of_view(order, a);
        for (state, mode) in a.state.iter_mut().zip(&a.amode) {
            if *mode == Rule::Worldview {
                *state = None; // the view's admin1, whatever unit holds the point
            }
        }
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

    /// For an area probe, in the country's stage: the admin-1 features with worldview entries,
    /// which can decide the country, must be the same everywhere in the area: it lies in the same
    /// ones throughout (and, inside one, the admin1 found is the same throughout), or comes no
    /// nearer to any than the admin1's offshore reach.
    fn probe_subs<C: Container>(&self, cat: &Catalog<C>, lat: &[f64], lon: &[f64]) -> Result<(), Error> {
        let (Some(admin1), false) = (self.admin1, self.subs.is_empty()) else {
            return Ok(());
        };
        if !placewise_pack::probe::holds(lat, lon) {
            return Ok(());
        }
        let i = (0..lat.len())
            .find(|&i| placewise_pack::probe::holds(&lat[i..=i], &lon[i..=i]))
            .expect("the probe's point");
        let layer = cat.polygons(admin1)?;
        let subs: Vec<i64> = self.subs.keys().map(|&k| k as i64).collect();
        let (y, x) = (vec![lat[i]; subs.len()], vec![lon[i]; subs.len()]);
        if layer.contains(&y, &x, &subs)?.into_iter().any(|inside| inside) {
            layer.query(&lat[i..=i], &lon[i..=i], true);
        } else {
            layer.probe_near_features(&lat[i..=i], &lon[i..=i], TERRITORIAL_KM, &subs);
        }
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
        // Natural Earth's unassigned slivers ("ne:VEN+99?") have no name: a point in one has no
        // admin1, rather than one named by its id or a neighbour's
        let names = cat.strs(admin1, "name")?;
        let named = |f: i64| names.as_ref().is_none_or(|t| !t.get(f as usize).is_empty());
        let mut need = Vec::new();
        let mut aidx = vec![-1i64; n];
        let mut amode = vec![Rule::None; n];
        for i in 0..n {
            let land = a.cidx[i] >= 0;
            let f = found[i];
            let ok = f >= 0 && land && (owner[f.max(0) as usize] == a.cidx[i] || unrestricted(i));
            if ok && named(f) {
                aidx[i] = f;
                amode[i] = Rule::Polygon;
            } else if land && !ok {
                need.push(i);
            }
        }
        if !need.is_empty() {
            let (nl, no) = pick(lat, lon, &need);
            let (q, f, d) = layer.near_boundary(&nl, &no, TERRITORIAL_KM);
            let keep: Vec<usize> = (0..q.len())
                .filter(|&k| {
                    let i = need[q[k] as usize];
                    named(f[k]) && (owner[f[k] as usize] == a.cidx[i] || unrestricted(i))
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

    /// Where the worldview tables have entries about the point (its admin-1, disputed area or
    /// country), what the deciding one says under the entry that decided the country: the admin1
    /// (an admin-1 row, a view-only unit, or none), the admin-1 polygon as the admin-2, and the
    /// decision. Admin1 features of units answered as another country are never reported as they
    /// stand.
    fn admin1_of_view(&self, order: &Order, a: &mut Answer) {
        let Some(wv) = &self.worldviews else {
            return;
        };
        for i in 0..a.len() {
            let sub = usize::try_from(a.sub[i]).ok().and_then(|s| self.subs.get(&s));
            let label = order.label(a.applied[i]);
            let home = wv.merged(a.cidx[i], a.area[i], sub, a.view[i], label);
            if home >= 0 {
                a.home[i] = home;
                let under = a.aidx[i];
                let answers = under >= 0 && !self.admin1_unanswered[under as usize];
                a.home_admin1[i] = if answers { under } else { -1 };
            }
        }
        for i in 0..a.len() {
            let sub = usize::try_from(a.sub[i]).ok();
            let Some(d) = wv.decider(a.cidx[i], a.area[i], sub) else {
                continue;
            };
            let Some(f) = wv.feature(d, &self.subs) else {
                continue;
            };
            let label = order.label(a.applied[i]);
            let Some(said) = wv.said(f, label) else {
                continue;
            };
            a.decider[i] = Some(d);
            a.decision[i] = i32::from(said.decision);
            if label == crate::consts::DISPUTED || self.admin1.is_none() {
                continue; // no country: the admin1 under the point stays
            }
            let under = a.aidx[i];
            match said.admin1 {
                None => {}
                Some(0) => {
                    a.aidx[i] = -1;
                    a.amode[i] = Rule::Worldview;
                }
                Some(t) => {
                    if let Some(&row) = self.admin1_row_of_fid.get(&t) {
                        a.aidx[i] = row;
                        a.amode[i] = Rule::Worldview;
                    } else if let Some(u) = wv.tables.unit(t) {
                        a.aidx[i] = -1;
                        a.unit[i] = u as i64;
                        a.amode[i] = Rule::Worldview;
                    }
                }
            }
            if said.demote && under >= 0 && a.aidx[i] != under {
                a.demoted[i] = under;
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

    /// The alpha-2 code whose postcodes point i takes: its country's as the view reports it, or in a
    /// territory with codes of its own (French Guiana's are GF's, not FR's) the territory's.
    pub fn postal_country<'s>(&'s self, a: &Answer, i: usize) -> &'s str {
        let iso2 = self.iso2_of_view(a, i);
        POSTAL_TERRITORIES
            .iter()
            .find(|t| t.0 == iso2 && a.aidx[i] >= 0 && self.admin1_row_of_id.get(t.1) == Some(&a.aidx[i]))
            .map_or(iso2, |t| t.2)
    }

    /// The country code ints a city may have for point i (-1 padded; all -1: any).
    pub fn allowed<C: Container>(&self, cat: &Catalog<C>, a: &Answer, i: usize) -> Result<Vec<i64>, Error> {
        if self.worldviews.is_none() {
            return Ok(vec![-1]);
        }
        let codes = self.codes(cat)?;
        let mut out = codes.claimants[a.cidx[i] as usize].clone();
        let of = |r: i64| if r >= 0 { codes.country[r as usize] } else { -1 };
        out.push(of(a.places_of(i)));
        out.push(of(a.foreign[i]));
        let areas = self.worldviews.as_ref().and_then(|w| w.areas.as_ref());
        if let (Some(areas), Ok(k)) = (areas, usize::try_from(a.area[i])) {
            for c in areas.claimants.get(k).into_iter().flatten() {
                if TERRITORY_CODES.contains(&c.as_str()) {
                    out.extend(codes.vocab.get(c));
                }
            }
        }
        Ok(out)
    }

    /// The facts of point i's `Disputed` (on land or in territorial waters), or None when it is
    /// in no disputed area, its admin1 is flagged by no entry and is coded for its own country.
    /// `sub`: the admin1 row whose entries decide (-1: none); `admin1_name`: the name of that
    /// admin1 row (else of the point's admin1, when `foreign`), as its Place has it.
    pub fn disputed(
        &self,
        ci: i64,
        area: i64,
        sub: i64,
        foreign: i64,
        applied: &str,
        admin1_name: impl FnOnce() -> String,
    ) -> Option<Dispute> {
        let wv = self.worldviews.as_ref()?;
        let feature = usize::try_from(sub).ok().and_then(|s| self.subs.get(&s));
        let mut name = Some(admin1_name);
        let mut found = wv.dispute(
            ci,
            area,
            feature,
            || name.take().map_or_else(String::new, |f| f()),
            applied,
        );
        if found.is_none() && foreign >= 0 {
            let mut admin1_name = || name.take().map_or_else(String::new, |f| f());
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
            let name = admin1_name();
            found = Some(Dispute {
                names: Vec::new(),
                languages: Vec::new(),
                name,
                claimants,
                administered_by: wv.code[c].clone(),
                views,
                decision: None,
            });
        }
        let mut d = found?;
        if foreign >= 0 {
            d.claimants.insert(wv.code[foreign as usize].clone());
        }
        Some(d)
    }

    /// Far offshore (in no country), the nearest country's boundary within WATER_SEARCH_KM.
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
        let mut far: Vec<usize> = (0..n).filter(|&i| a.cidx[i] < 0).collect();
        let Some(countries) = self.countries else {
            return Ok(out);
        };
        let mut proofs = Vec::new();
        // the coast measured already: the same border, where it is within WATER_SEARCH_KM
        far.retain(|&i| match a.coast.get(i).copied().flatten() {
            Some(c) => {
                if c.km <= WATER_SEARCH_KM {
                    (out.water[i], out.water_km[i], out.water_at[i]) = (c.feature, c.km, c.at);
                }
                // an area probe checks it as the search it stands for
                if probe::holds(&lat[i..=i], &lon[i..=i]) {
                    proofs.push(i);
                }
                false
            }
            None => true,
        });
        for i in proofs {
            let layer = cat.polygons(countries)?;
            layer.nearest_boundary(&lat[i..=i], &lon[i..=i], Some(WATER_SEARCH_KM));
        }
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
