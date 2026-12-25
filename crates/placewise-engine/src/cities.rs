//! GeoNames cities: the provisional city score, the time zone and the notable cities nearby.
//!
//! - city: among GeoNames cities within CITY_RADIUS_KM, the best population^ALPHA / (km + D0),
//!   halved for a city in another admin1 and never a city of another country (a disputed area's
//!   claimants all count as its country). Under a view that merges the point's country into
//!   another (Hong Kong into China under CN), the cities and the admin1 are still its own
//!   ([`crate::answer::Admin::places_of`], decision 0055). Far offshore, the best within OFFSHORE_LABEL_KM.
//! - tz: where no zone polygon answered, the zone of the nearest city of the same country.
//! - notable: cities of NOTABLE_POPULATION+ near each point, for Result.near.

use std::collections::BTreeMap;
use std::sync::atomic::{AtomicI64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

use placewise_pack::probe::{self, Limits, Region};
use placewise_pack::sphere::haversine_km;
use placewise_pack::{Container, Error};

use crate::admin::{Admin, pick};
use crate::answer::{Admin as AdminAnswer, Cities as Answer};
use crate::area::stage as st;
use crate::catalog::{Catalog, LayerId, Strs};
use crate::consts::{
    ADMIN1, CITIES, CITY_CANDIDATES, CITY_EXCLUDED_FEATURE_CODES, CITY_MIN_POPULATION,
    CITY_OTHER_ADMIN1_FACTOR, CITY_RADIUS_KM, CITY_SCORE_ALPHA, CITY_SCORE_D0_KM, NOTABLE_POPULATION,
    OFFSHORE_LABEL_KM, TZ_SEARCH_KM,
};
use crate::index::{RowIndex, padded};
use crate::margins::{self, Span, Stage, clearly_below, stays_listed};
use crate::states::States;

/// The world pack's cities layer and what is derived from it once.
pub struct Cities {
    pub layer: LayerId,
    pub population: Vec<f64>,
    weight: Vec<f64>,
    pub excluded: Vec<bool>,
    /// per row, the country code int (admin's vocabulary; -2 unknown)
    pub country: Vec<i64>,
    pub feature_code: Arc<Strs>,
    pub tz: Option<Arc<Strs>>,
    notable: RowIndex,
    by_country: Mutex<BTreeMap<i64, Arc<RowIndex>>>,
    /// per layer, the feature containing each city row (-2: not asked yet)
    inside: Mutex<BTreeMap<LayerId, Arc<Vec<AtomicI64>>>>,
    /// the world admin1 layer and the packs' official states over it: a city's admin1 is found as
    /// a point's is
    states: Option<(LayerId, Arc<States>)>,
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(std::sync::PoisonError::into_inner)
}

impl Cities {
    pub fn new<C: Container>(cat: &Catalog<C>, admin: &Admin, layer: LayerId) -> Result<Self, Error> {
        let n = cat.count(layer);
        let population = match cat.f64s(layer, "population")? {
            Some(p) => p.to_vec(),
            None => vec![0.0; n],
        };
        let feature_code = cat.strs_or_empty(layer, "feature_code")?;
        let excluded = feature_code.rows_where(|c| CITY_EXCLUDED_FEATURE_CODES.contains(&c));
        let vocab = &admin.codes(cat)?.vocab;
        let country = match cat.strs(layer, "country")? {
            Some(c) => c.iter().map(|v| vocab.get(v).copied().unwrap_or(-2)).collect(),
            None => vec![-2; n],
        };
        let weight = population
            .iter()
            .map(|&p| libm::pow(p.max(CITY_MIN_POPULATION), CITY_SCORE_ALPHA))
            .collect();
        let coords = cat.coords(layer)?;
        let notable = (0..n)
            .filter(|&r| population[r] >= NOTABLE_POPULATION && !excluded[r])
            .collect();
        Ok(Self {
            layer,
            weight,
            excluded,
            country,
            feature_code,
            tz: cat.strs(layer, "timezone")?,
            notable: RowIndex::new(&coords, notable)?,
            population,
            by_country: Mutex::default(),
            inside: Mutex::default(),
            states: admin.admin1.zip(admin.states.clone()),
        })
    }

    /// The feature of polygon layer `key` each city row's point lies in (-1: none), asked once
    /// per city and layer; of the world admin1, the one a pack's official states say.
    pub fn inside<C: Container>(
        &self,
        cat: &Catalog<C>,
        key: LayerId,
        rows: &[usize],
    ) -> Result<Vec<i64>, Error> {
        let cache = lock(&self.inside)
            .entry(key)
            .or_insert_with(|| Arc::new((0..cat.count(self.layer)).map(|_| AtomicI64::new(-2)).collect()))
            .clone();
        let mut todo: Vec<usize> = rows
            .iter()
            .copied()
            .filter(|&r| cache[r].load(Ordering::Relaxed) == -2)
            .collect();
        todo.sort_unstable();
        todo.dedup();
        if !todo.is_empty() {
            let coords = cat.coords(self.layer)?;
            let (tl, to) = pick(&coords.lat, &coords.lon, &todo);
            let mut found = cat.polygons(key)?.query(&tl, &to, true);
            if let Some((_, states)) = self.states.as_ref().filter(|(admin1, _)| *admin1 == key) {
                let country = cat.strs_or_empty(self.layer, "country")?;
                let code: Vec<Option<&str>> = todo
                    .iter()
                    .zip(&found)
                    .map(|(&r, f)| (!states.listed.contains(f)).then(|| country.get(r)))
                    .collect();
                let units = states.find(cat, &tl, &to, &code, &found, 0.0)?;
                for (f, unit) in found.iter_mut().zip(units) {
                    if let Some(u) = unit.filter(|u| u.admin1 >= 0) {
                        *f = u.admin1;
                    }
                }
            }
            for (&r, f) in todo.iter().zip(found) {
                cache[r].store(f, Ordering::Relaxed);
            }
        }
        Ok(rows.iter().map(|&r| cache[r].load(Ordering::Relaxed)).collect())
    }

    fn country_cities<C: Container>(&self, cat: &Catalog<C>, code: i64) -> Result<Arc<RowIndex>, Error> {
        if let Some(i) = lock(&self.by_country).get(&code) {
            return Ok(i.clone());
        }
        let rows = (0..self.country.len())
            .filter(|&r| self.country[r] == code)
            .collect();
        let made = Arc::new(RowIndex::new(&*cat.coords(self.layer)?, rows)?);
        Ok(lock(&self.by_country).entry(code).or_insert(made).clone())
    }

    fn country_ok(&self, row: usize, allowed: &[i64]) -> bool {
        allowed.iter().all(|&a| a < 0) || allowed.contains(&self.country[row])
    }

    /// Fill the cities' answer. `near_km`: how far `near` looks for notable cities; `tz_needed`:
    /// per point whether no zone polygon answered it.
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        a: &AdminAnswer,
        lat: &[f64],
        lon: &[f64],
        near: bool,
        near_km: f64,
        k_notable: usize,
        tz_needed: &[bool],
    ) -> Result<Answer, Error> {
        let n = lat.len();
        let k = CITY_CANDIDATES;
        let mut out = Answer {
            city: vec![-1; n],
            city_km: vec![f64::INFINITY; n],
            tz: vec![-1; n],
            local: vec![-1; n * k],
            local_km: vec![f64::INFINITY; n * k],
            notable: vec![-1; n * k_notable],
            notable_km: vec![f64::INFINITY; n * k_notable],
            k_notable,
        };
        let index = cat.point_index(self.layer)?;
        let admin1_key = cat.first(ADMIN1);
        let land: Vec<usize> = (0..n).filter(|&i| a.cidx[i] >= 0).collect();
        let far: Vec<usize> = (0..n).filter(|&i| a.cidx[i] < 0).collect();
        for (pts, radius, restricted) in [(land, CITY_RADIUS_KM, true), (far, OFFSHORE_LABEL_KM, false)] {
            if pts.is_empty() {
                continue;
            }
            let m = pts.len();
            let mut cand: Vec<(Vec<i64>, Vec<f64>)> = Vec::with_capacity(m);
            let mut allowed: Vec<Vec<i64>> = Vec::with_capacity(m);
            for &p in &pts {
                // an area probe proves what reads these lists: the city and the notable cities
                // below, the country packs' names in naming::common::geonames_inside (LOCAL)
                let (lr, lk) = probe::quiet(|| padded(index.nearest(lat[p], lon[p], k, Some(radius)), k));
                let found = probe::quiet(|| {
                    self.notable
                        .nearest(lat[p], lon[p], k_notable, Some(radius.max(near_km)))
                });
                let (mut nr, mut nk) = (vec![-1i64; k_notable], vec![f64::INFINITY; k_notable]);
                for (j, (r, d)) in found.into_iter().enumerate() {
                    nr[j] = r as i64;
                    nk[j] = d;
                }
                out.notable[p * k_notable..(p + 1) * k_notable].copy_from_slice(&nr);
                out.notable_km[p * k_notable..(p + 1) * k_notable].copy_from_slice(&nk);
                if restricted {
                    out.local[p * k..(p + 1) * k].copy_from_slice(&lr);
                    out.local_km[p * k..(p + 1) * k].copy_from_slice(&lk);
                    allowed.push(admin.allowed(cat, a, p)?);
                }
                let (mut idx, mut km) = (lr, lk);
                idx.extend(nr);
                km.extend(nk);
                cand.push((idx, km));
            }
            let admin1: Option<Vec<i64>> =
                restricted.then(|| pts.iter().map(|&p| a.admin1_of_places(p)).collect());
            let chosen = self.choose(
                cat,
                &cand,
                radius,
                restricted.then_some(&allowed[..]),
                admin1.as_deref(),
                admin1_key,
            )?;
            for (j, &p) in pts.iter().enumerate() {
                (out.city[p], out.city_km[p]) = chosen[j];
                let one = (&lat[p..=p], &lon[p..=p]);
                if !probe::holds(one.0, one.1) {
                    continue;
                }
                let admin1 = match (restricted, admin1_key) {
                    (true, Some(key)) => Some((a.admin1_of_places(p), key)),
                    _ => None,
                };
                let allowed = restricted.then(|| &allowed[j][..]);
                let _s = Stage::set(st::CITIES);
                probe::check(one.0, one.1, |_, region, limits| {
                    let ask = Ask {
                        radius,
                        allowed,
                        admin1,
                        k,
                        k_notable,
                    };
                    self.prove_city(cat, region, limits, chosen[j].0, &ask)
                });
            }
            if restricted && self.tz.is_some() {
                let need: Vec<usize> = (0..m).filter(|&j| tz_needed[pts[j]]).collect();
                if !need.is_empty() {
                    let found = self.tz_city(cat, lat, lon, &pts, &need, &out, &allowed)?;
                    for (&j, r) in need.iter().zip(found) {
                        out.tz[pts[j]] = r;
                        let p = pts[j];
                        let _s = Stage::set(st::CITY_TZ);
                        probe::check(&lat[p..=p], &lon[p..=p], |_, region, limits| {
                            self.prove_tz(cat, region, limits, &allowed[j], radius, r)
                        });
                    }
                }
            }
        }
        if !near {
            out.notable.iter_mut().for_each(|r| *r = -1);
        }
        Ok(out)
    }

    /// The provisional city score per row of candidates: (city row or -1, km).
    fn choose<C: Container>(
        &self,
        cat: &Catalog<C>,
        cand: &[(Vec<i64>, Vec<f64>)],
        radius: f64,
        allowed: Option<&[Vec<i64>]>,
        admin1: Option<&[i64]>,
        admin1_key: Option<LayerId>,
    ) -> Result<Vec<(i64, f64)>, Error> {
        let valid: Vec<Vec<bool>> = cand
            .iter()
            .enumerate()
            .map(|(j, (idx, km))| {
                idx.iter()
                    .zip(km)
                    .map(|(&r, &d)| {
                        r >= 0
                            && d <= radius
                            && !self.excluded[r as usize]
                            && allowed.is_none_or(|al| self.country_ok(r as usize, &al[j]))
                    })
                    .collect()
            })
            .collect();
        // the admin1 preference can only change the winner where two or more cities compete
        let mut city_admin1: Vec<Vec<i64>> = cand.iter().map(|(idx, _)| vec![-1; idx.len()]).collect();
        if let (Some(_), Some(key)) = (admin1, admin1_key) {
            let mut ask: Vec<(usize, usize)> = Vec::new();
            for (j, v) in valid.iter().enumerate() {
                if v.iter().filter(|&&x| x).count() > 1 {
                    ask.extend(v.iter().enumerate().filter(|(_, x)| **x).map(|(c, _)| (j, c)));
                }
            }
            if !ask.is_empty() {
                let rows: Vec<usize> = ask.iter().map(|&(j, c)| cand[j].0[c] as usize).collect();
                for (&(j, c), f) in ask.iter().zip(self.inside(cat, key, &rows)?) {
                    city_admin1[j][c] = f;
                }
            }
        }
        Ok(cand
            .iter()
            .enumerate()
            .map(|(j, (idx, km))| {
                let mut best: Option<(usize, f64)> = None;
                for c in 0..idx.len() {
                    if !valid[j][c] {
                        continue;
                    }
                    let r = idx[c] as usize;
                    let mut score = self.weight[r] / (km[c] + CITY_SCORE_D0_KM);
                    if let Some(a1) = admin1 {
                        let ca = city_admin1[j][c];
                        if ca >= 0 && a1[j] >= 0 && ca != a1[j] {
                            score *= CITY_OTHER_ADMIN1_FACTOR;
                        }
                    }
                    if best.is_none_or(|(_, s)| score > s) {
                        best = Some((c, score));
                    }
                }
                match best {
                    Some((c, s)) if s.is_finite() => (idx[c], km[c]),
                    _ => (-1, f64::INFINITY),
                }
            })
            .collect())
    }

    /// Row of the nearest city in the point's country (any feature code), or -1. The first
    /// allowed city among a point's nearest is its nearest allowed one, so the search widens
    /// only for points that have none, to each claimant country's own cities (ascending code:
    /// on a tie in distance the lower code's city stays).
    #[allow(clippy::too_many_arguments)]
    fn tz_city<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        pts: &[usize],
        need: &[usize],
        out: &Answer,
        allowed: &[Vec<i64>],
    ) -> Result<Vec<i64>, Error> {
        let k = CITY_CANDIDATES;
        let mut found = vec![-1i64; need.len()];
        let mut best_km = vec![f64::INFINITY; need.len()];
        for (q, &j) in need.iter().enumerate() {
            let p = pts[j];
            for c in 0..k {
                let r = out.local[p * k + c];
                if r >= 0 && self.country_ok(r as usize, &allowed[j]) {
                    found[q] = r;
                    best_km[q] = out.local_km[p * k + c];
                    break;
                }
            }
        }
        let mut pairs: Vec<(i64, usize)> = Vec::new();
        for (q, &j) in need.iter().enumerate() {
            if found[q] < 0 {
                pairs.extend(allowed[j].iter().filter(|&&c| c >= 0).map(|&c| (c, q)));
            }
        }
        pairs.sort_unstable();
        pairs.dedup();
        for (code, q) in pairs {
            let p = pts[need[q]];
            let cities = self.country_cities(cat, code)?;
            // an area probe proves the time zone itself (prove_tz)
            let near = probe::quiet(|| cities.nearest(lat[p], lon[p], 1, Some(TZ_SEARCH_KM)));
            if let Some(&(r, km)) = near.first() {
                if km < best_km[q] {
                    found[q] = r as i64;
                    best_km[q] = km;
                }
            }
        }
        Ok(found)
    }
}

/// What a city proof needs of the step: its reach, the point's allowed countries (None: any),
/// its admin1 and the layer that tells a city's (None: no admin1 preference), and how many
/// nearest cities and notable cities it reads.
struct Ask<'a> {
    radius: f64,
    allowed: Option<&'a [i64]>,
    admin1: Option<(i64, LayerId)>,
    k: usize,
    k_notable: usize,
}

fn text(e: Error) -> String {
    e.to_string()
}

/// Area proofs (docs/area-lookup.md, "Scores and nearest places").
impl Cities {
    /// The rows of this layer that may be within `km` of the region, with their distance ranges.
    pub(crate) fn spans<C: Container>(
        &self,
        cat: &Catalog<C>,
        region: &Region,
        limits: &Limits,
        km: f64,
        index: Option<&RowIndex>,
    ) -> Result<Vec<Span>, String> {
        let coords = cat.coords(self.layer).map_err(text)?;
        let at = |r: usize| (coords.lat[r], coords.lon[r]);
        match index {
            Some(i) => margins::spans(region, limits, km, |y, x, d| i.within(y, x, d), at),
            None => {
                let all = cat.point_index(self.layer).map_err(text)?;
                let within = |y, x, d| all.within(y, x, d).into_iter().map(|f| (f.index, f.km)).collect();
                margins::spans(region, limits, km, within, at)
            }
        }
    }

    fn notable_row(&self, r: usize) -> bool {
        self.population[r] >= NOTABLE_POPULATION && !self.excluded[r]
    }

    /// The city score's winner `winner` (-1: none) is every point's: it is valid everywhere, stays
    /// among the candidates read, and its least score beats every valid rival's greatest.
    fn prove_city<C: Container>(
        &self,
        cat: &Catalog<C>,
        region: &Region,
        limits: &Limits,
        winner: i64,
        ask: &Ask<'_>,
    ) -> Result<(), String> {
        let all = self.spans(cat, region, limits, ask.radius.max(CITY_RADIUS_KM), None)?;
        let valid = |r: usize| !self.excluded[r] && ask.allowed.is_none_or(|al| self.country_ok(r, al));
        let rivals: Vec<Span> = all
            .iter()
            .copied()
            .filter(|s| valid(s.row) && s.row as i64 != winner)
            .collect();
        if winner < 0 {
            return match rivals.first() {
                None => Ok(()),
                Some(s) => Err(format!("cities: row {} may be within {} km", s.row, ask.radius)),
            };
        }
        let w = winner as usize;
        let me = all
            .iter()
            .find(|s| s.row == w)
            .copied()
            .ok_or("cities: the city is out of reach")?;
        if me.hi > ask.radius {
            return Err(format!("cities: row {w} may be beyond {} km", ask.radius));
        }
        let listed = stays_listed(me.hi, ask.k, all.iter().filter(|s| s.row != w).map(|s| s.lo))
            || (ask.k_notable > 0
                && self.notable_row(w)
                && stays_listed(
                    me.hi,
                    ask.k_notable,
                    all.iter()
                        .filter(|s| s.row != w && self.notable_row(s.row))
                        .map(|s| s.lo),
                ));
        if !listed {
            return Err(format!("cities: row {w} may fall out of the candidates"));
        }
        if rivals.is_empty() {
            return Ok(());
        }
        // the admin1 preference: a city of another admin1 than the point's scores less
        let factors: Vec<f64> = match ask.admin1 {
            Some((a1, key)) => {
                let mut rows = vec![w];
                rows.extend(rivals.iter().map(|s| s.row));
                self.inside(cat, key, &rows)
                    .map_err(text)?
                    .into_iter()
                    .map(|ca| {
                        if ca >= 0 && a1 >= 0 && ca != a1 {
                            CITY_OTHER_ADMIN1_FACTOR
                        } else {
                            1.0
                        }
                    })
                    .collect()
            }
            None => vec![1.0; rivals.len() + 1],
        };
        let least = self.weight[w] / (me.hi + CITY_SCORE_D0_KM) * factors[0];
        for (s, f) in rivals.iter().zip(&factors[1..]) {
            let most = self.weight[s.row] / (s.lo + CITY_SCORE_D0_KM) * f;
            if !clearly_below(most, least) {
                return Err(format!("cities: row {} may outscore row {w}", s.row));
            }
        }
        Ok(())
    }

    /// The first `read` of the notable cities nearest a point, those within `near_km`, are the
    /// same everywhere, in the same order: their distances never cross each other, near_km, or
    /// the next city's.
    pub(crate) fn prove_notable<C: Container>(
        &self,
        cat: &Catalog<C>,
        region: &Region,
        limits: &Limits,
        near_km: f64,
        read: usize,
    ) -> Result<(), String> {
        let coords = cat.coords(self.layer).map_err(text)?;
        let (lat, lon) = region.at;
        let first = self.notable.nearest(lat, lon, read, Some(near_km));
        let reach = near_km + margins::spread(region) + 1e-6;
        let around = self.notable.within(lat, lon, reach);
        if around.len() > limits.features {
            return Err(format!("notable cities: more than {} near", limits.features));
        }
        probe::by_cells(
            region,
            limits.cells,
            margins::TOL_KM,
            |lat, lon, _| {
                let km = |r: usize| haversine_km(lat, lon, coords.lat[r], coords.lon[r]);
                Ok(around.iter().map(|&(r, _)| (r, km(r))).collect::<Vec<_>>())
            },
            |found, r| {
                let range = |d: f64| (d - r - margins::slack(d), d + r + margins::slack(d));
                let of = |row: usize| found.iter().find(|f| f.0 == row).map(|f| range(f.1));
                let mut behind = f64::NEG_INFINITY;
                for &(row, _) in &first {
                    let (lo, hi) = of(row).ok_or("notable cities: one is out of reach")?;
                    if hi > near_km || (behind.is_finite() && !clearly_below(behind, lo)) {
                        return Err(format!("notable cities: row {row} may leave its place"));
                    }
                    behind = hi;
                }
                for &(row, d) in found {
                    let (lo, _) = range(d);
                    let after = first.len() == read && clearly_below(behind, lo);
                    if lo <= near_km && !after && !first.iter().any(|f| f.0 == row) {
                        return Err(format!("notable cities: row {row} may be listed"));
                    }
                }
                Ok(())
            },
        )
    }

    /// The time zone of the nearest city the point's country allows (row `found`, -1: none) is
    /// every point's: every city that may be nearest somewhere has that zone.
    fn prove_tz<C: Container>(
        &self,
        cat: &Catalog<C>,
        region: &Region,
        limits: &Limits,
        allowed: &[i64],
        radius: f64,
        found: i64,
    ) -> Result<(), String> {
        let Some(tz) = self.tz.as_ref() else {
            return Ok(());
        };
        // unrestricted: the nearest of the nearest cities read; else each allowed country's own
        let unrestricted = allowed.iter().all(|&c| c < 0);
        let reach = if unrestricted {
            radius
        } else {
            radius.max(TZ_SEARCH_KM)
        };
        let ok = |r: usize| unrestricted || self.country_ok(r, allowed);
        if found < 0 {
            let near = self.spans(cat, region, limits, reach, None)?;
            return match near.iter().find(|s| ok(s.row)) {
                None => Ok(()),
                Some(s) => Err(format!("time zone: city {} may be within {reach} km", s.row)),
            };
        }
        let f = found as usize;
        let coords = cat.coords(self.layer).map_err(text)?;
        let (_, hi) = margins::range(region, limits, coords.lat[f], coords.lon[f]);
        if hi > reach {
            return Err(format!("time zone: city {f} may be beyond {reach} km"));
        }
        let zone = tz.get(f);
        for s in self.spans(cat, region, limits, hi, None)? {
            if ok(s.row) && tz.get(s.row) != zone {
                return Err(format!(
                    "time zone: city {} ({}) may be nearer",
                    s.row,
                    tz.get(s.row)
                ));
            }
        }
        Ok(())
    }
}

/// The cities layer (the first pack's that has one).
pub fn layer<C: Container>(cat: &Catalog<C>) -> Option<LayerId> {
    cat.first(CITIES)
}

/// Built on first use.
pub type Lazy = OnceLock<Option<Cities>>;
