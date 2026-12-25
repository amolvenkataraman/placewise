//! Canadian naming over the StatCan pack (placewise.engine.naming.can, docs/naming.md): census
//! subdivisions as localities (rural and unorganised ones by the populated place inside them),
//! the metro's head city for small places, divisions, FSAs and the CMA and curated regions.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::OnceLock;

use placewise_pack::{Container, Error};

use super::common::{geonames_inside, polygon, population, skip_near};
use super::points::NamedPoints;
use super::rules::{CsdKind, cma_cities, csd_kind, fold, rolls_up, same_name};
use super::usa::sublocality_inside;
use super::{ADMIN2, Base, Boundaries, CITY, Ctx, LOCALITY, Make, Named, POSTAL, SUBLOCALITY};
use crate::admin::pick;
use crate::answer::Rule;
use crate::area::stage;
use crate::catalog::{Catalog, LayerId};
use crate::consts::{CAN_DIVISIONS, CAN_FSA, CAN_METROS, CAN_NAMED, CAN_SUBDIVISIONS, REGIONS};
use crate::margins::Stage;

struct Csds {
    admin1: Vec<i64>,
    cd: Vec<i64>,
    kind: Vec<CsdKind>,
    population: Vec<Option<f64>>,
    /// per CMA row: the CSD row of its first city in its province (-1), and its cities folded
    cma: Vec<(i64, BTreeSet<String>)>,
}

pub struct Can {
    csd: LayerId,
    cd: Option<LayerId>,
    postal: Option<LayerId>,
    cma: Option<LayerId>,
    regions: Option<LayerId>,
    named_key: Option<LayerId>,
    named: OnceLock<Option<NamedPoints>>,
    csds: OnceLock<Csds>,
}

impl Can {
    pub fn new<C: Container>(cat: &Catalog<C>, p: usize) -> Option<Self> {
        let any = |name: &str| cat.in_pack(p, name);
        Some(Self {
            csd: any(CAN_SUBDIVISIONS)?,
            cd: any(CAN_DIVISIONS),
            postal: any(CAN_FSA),
            cma: any(CAN_METROS),
            regions: any(REGIONS),
            named_key: any(CAN_NAMED),
            named: OnceLock::new(),
            csds: OnceLock::new(),
        })
    }

    pub fn csd(&self) -> LayerId {
        self.csd
    }

    fn named<C: Container>(&self, x: &Base<'_, C>) -> Result<Option<&NamedPoints>, Error> {
        if let Some(n) = self.named.get() {
            return Ok(n.as_ref());
        }
        let made = match self.named_key {
            Some(k) => Some(NamedPoints::new(x.cat, x.tables, k, self.csd)?),
            None => None,
        };
        Ok(self.named.get_or_init(|| made).as_ref())
    }

    fn csds<C: Container>(&self, x: &Base<'_, C>) -> Result<&Csds, Error> {
        if let Some(c) = self.csds.get() {
            return Ok(c);
        }
        let cat = x.cat;
        let n = cat.count(self.csd);
        let provinces = cat.strs_or_empty(self.csd, "province")?;
        let names = cat.strs_or_empty(self.csd, "name")?;
        let types = cat.strs_or_empty(self.csd, "csdtype")?;
        let pop = population(cat, self.csd)?;
        // (province, folded name) -> the most populous CSD of that name (the first on a tie)
        let mut order: Vec<usize> = (0..n).collect();
        let key = |r: usize| pop[r].unwrap_or(-1.0);
        order.sort_by(|&a, &b| key(b).total_cmp(&key(a)));
        let mut by_name: BTreeMap<(String, String), i64> = BTreeMap::new();
        for r in order {
            by_name
                .entry((provinces.get(r).to_string(), fold(names.get(r))))
                .or_insert(r as i64);
        }
        let cd_row: BTreeMap<String, i64> = match self.cd {
            Some(k) => {
                let ids = cat.strs_or_empty(k, "id")?;
                ids.iter()
                    .enumerate()
                    .map(|(i, v)| (v.to_string(), i as i64))
                    .collect()
            }
            None => BTreeMap::new(),
        };
        let cduid: Vec<String> = match cat.strs(self.csd, "cduid")?.filter(|c| !c.is_empty()) {
            Some(c) => c.iter().map(String::from).collect(),
            None => {
                let ids = cat.strs_or_empty(self.csd, "id")?;
                ids.iter()
                    .map(|i| i.rsplit_once(':').map_or(i, |(_, t)| t).chars().take(4).collect())
                    .collect()
            }
        };
        let cma = match self.cma {
            Some(k) => {
                let cn = cat.strs_or_empty(k, "name")?;
                let cp = cat.strs_or_empty(k, "province")?;
                (0..cat.count(k))
                    .map(|r| {
                        let cities = cma_cities(cn.get(r));
                        let prov = cp.get(r).to_string();
                        let head = cities
                            .iter()
                            .find_map(|c| by_name.get(&(prov.clone(), fold(c))).copied())
                            .unwrap_or(-1);
                        (head, cities.iter().map(|c| fold(c)).collect())
                    })
                    .collect()
            }
            None => Vec::new(),
        };
        let made = Csds {
            admin1: (0..n)
                .map(|r| {
                    let id = format!("iso:CA-{}", provinces.get(r));
                    x.admin.admin1_row_of_id.get(&id).copied().unwrap_or(-1)
                })
                .collect(),
            cd: cduid
                .iter()
                .map(|c| cd_row.get(&format!("statcan:{c}")).copied().unwrap_or(-1))
                .collect(),
            kind: (0..n).map(|r| csd_kind(x.tables, types.get(r))).collect(),
            population: pop,
            cma,
        };
        Ok(self.csds.get_or_init(|| made))
    }

    pub fn boundaries<C: Container>(
        &self,
        x: &mut Base<'_, C>,
        pts: Vec<usize>,
    ) -> Result<Boundaries, Error> {
        let (lat, lon) = pick(x.lat, x.lon, &pts);
        let (csd, rule) = polygon(x.cat, self.csd, &lat, &lon, x.tables.shore_km)?;
        let admin1 = &self.csds(x)?.admin1;
        let fixed = x.fix_admin1(
            &pts,
            csd.iter().map(|&c| if c >= 0 { admin1[c as usize] } else { -1 }),
        );
        Ok(Boundaries {
            pts,
            rows: csd,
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
        let csd = &b.rows;
        let tab = self.csds(x)?;
        for (j, &p) in pts.iter().enumerate() {
            if b.fixed[j] {
                out.admin1[p] = Some((self.csd, Rule::State));
            }
            if let Some(cd) = self.cd {
                // a CSD's division is its CSDUID's first four digits
                let row = if csd[j] >= 0 { tab.cd[csd[j] as usize] } else { -1 };
                out.put(ADMIN2, p, cd, row, b.rules[j], Make::Own);
            }
        }
        let kind: Vec<Option<CsdKind>> = csd
            .iter()
            .map(|&c| (c >= 0).then(|| tab.kind[c as usize]))
            .collect();
        // rural and unorganised subdivisions: the populated place inside them, if one is near
        let (mut place, mut named) = (vec![-1i64; m], vec![-1i64; m]);
        let mut rural: Vec<usize> = (0..m)
            .filter(|&j| matches!(kind[j], Some(CsdKind::Rural | CsdKind::Unorganized)))
            .collect();
        let points = self.named(x)?;
        if let Some(np) = points {
            let (rl, ro) = pick(&lat, &lon, &rural);
            let feats: Vec<i64> = rural.iter().map(|&j| csd[j]).collect();
            for (&j, r) in rural.iter().zip(np.locality(cat, t, &rl, &ro, &feats)?) {
                named[j] = r;
            }
        }
        rural.retain(|&j| named[j] < 0);
        let rp: Vec<usize> = rural.iter().map(|&j| pts[j]).collect();
        let feats: Vec<i64> = rural.iter().map(|&j| csd[j]).collect();
        let of_names = Stage::set(stage::LOCAL);
        let found = geonames_inside(
            cat,
            x.cities,
            (x.lat, x.lon),
            self.csd,
            &rp,
            &feats,
            x.c,
            t.rural_place_km,
            &t.city_excluded,
            |_, _, _| false,
        )?;
        drop(of_names);
        for (&j, r) in rural.iter().zip(found) {
            place[j] = r;
        }
        let by_csd: Vec<bool> = (0..m)
            .map(|j| {
                matches!(kind[j], Some(CsdKind::Municipal | CsdKind::Rural)) && place[j] < 0 && named[j] < 0
            })
            .collect();
        let locality: Vec<i64> = (0..m).map(|j| if by_csd[j] { csd[j] } else { -1 }).collect();
        let mut pop: Vec<Option<f64>> = (0..m)
            .map(|j| {
                if by_csd[j] {
                    tab.population[csd[j] as usize]
                } else {
                    None
                }
            })
            .collect();
        for (j, &p) in pts.iter().enumerate() {
            out.put(LOCALITY, p, self.csd, locality[j], b.rules[j], Make::Own);
            if place[j] >= 0 {
                out.put(LOCALITY, p, x.cities.layer, place[j], Rule::Inside, Make::Own);
                let v = x.cities.population[place[j] as usize];
                pop[j] = (!v.is_nan()).then_some(v);
            }
            if let (Some(np), true) = (points, named[j] >= 0) {
                out.put(LOCALITY, p, np.key, named[j], Rule::Inside, Make::Own);
            }
        }
        let (city, cma) = self.city(x, out, pts, &lat, &lon, &locality, &pop, &b.rules)?;
        for &p in pts {
            if out.fields[LOCALITY][p].is_none() {
                out.put(CITY, p, x.cities.layer, x.c.city[p], Rule::Score, Make::Own);
            }
        }
        self.sublocality(x, out, pts, &lat, &lon, &locality)?;
        if let Some(k) = self.postal {
            placewise_pack::probe::stage(stage::UNITS);
            let fsa = cat.polygons(k)?.query(&lat, &lon, true);
            placewise_pack::probe::stage(stage::NAMES);
            for (j, &p) in pts.iter().enumerate() {
                out.put(POSTAL, p, k, fsa[j], Rule::Polygon, Make::Own);
            }
        }
        let statistical: Vec<(LayerId, Vec<i64>)> = self.cma.map(|k| (k, cma)).into_iter().collect();
        out.set_regions(cat, pts, &lat, &lon, self.regions, &statistical)?;
        skip_near(cat, x.cities, self.csd, x.c, pts, &locality, &city)
    }

    /// CGNDB's neighbourhood inside the locality's CSD, else GeoNames'.
    fn sublocality<C: Container>(
        &self,
        x: &mut Ctx<'_, C>,
        out: &mut Named,
        pts: &[usize],
        lat: &[f64],
        lon: &[f64],
        locality: &[i64],
    ) -> Result<(), Error> {
        let _s = Stage::set(stage::SUBLOCALITY);
        let mut todo: Vec<usize> = (0..pts.len()).filter(|&j| locality[j] >= 0).collect();
        if let (Some(np), false) = (self.named(x)?, todo.is_empty()) {
            let names: Vec<Vec<String>> = todo
                .iter()
                .map(|&j| {
                    [LOCALITY, CITY]
                        .iter()
                        .filter_map(|&f| out.fields[f][pts[j]].as_ref())
                        .filter_map(|p| x.pick_name(p).ok())
                        .collect()
                })
                .collect();
            let (tl, to) = pick(lat, lon, &todo);
            let feats: Vec<i64> = todo.iter().map(|&j| locality[j]).collect();
            let found = np.sublocality(x.cat, &tl, &to, &feats, |k, name| {
                names[k].iter().any(|n| same_name(name, n))
            })?;
            for (&j, &r) in todo.iter().zip(&found) {
                if r >= 0 {
                    out.put(SUBLOCALITY, pts[j], np.key, r, Rule::Inside, Make::Sublocality);
                }
            }
            todo = todo
                .into_iter()
                .zip(found)
                .filter(|(_, r)| *r < 0)
                .map(|(j, _)| j)
                .collect();
        }
        let mut rest = vec![-1i64; pts.len()];
        for j in todo {
            rest[j] = locality[j];
        }
        sublocality_inside(x, out, self.csd, pts, &rest)?;
        Ok(())
    }

    /// The city by the roll-up rule: (the city's CSD row per point, -1 for none or not a CSD;
    /// the CMA row per point).
    #[allow(clippy::too_many_arguments)]
    fn city<C: Container>(
        &self,
        x: &Ctx<'_, C>,
        out: &mut Named,
        pts: &[usize],
        lat: &[f64],
        lon: &[f64],
        locality: &[i64],
        pop: &[Option<f64>],
        csd_rule: &[Rule],
    ) -> Result<(Vec<i64>, Vec<i64>), Error> {
        let m = pts.len();
        let mut city = locality.to_vec();
        for &p in pts {
            out.fields[CITY][p] = out.fields[LOCALITY][p].clone();
        }
        let Some(cma_key) = self.cma else {
            return Ok((city, vec![-1; m]));
        };
        let (mut cma, _) = polygon(x.cat, cma_key, lat, lon, 0.0)?;
        let shore: Vec<usize> = (0..m)
            .filter(|&j| cma[j] < 0 && csd_rule[j] == Rule::Nearest)
            .collect();
        if !shore.is_empty() {
            let (sl, so) = pick(lat, lon, &shore);
            let (found, _) = polygon(x.cat, cma_key, &sl, &so, x.tables.shore_km)?;
            for (&j, f) in shore.iter().zip(found) {
                cma[j] = f;
            }
        }
        let tab = self.csds(x)?;
        for j in 0..m {
            let Some(loc) = out.fields[LOCALITY][pts[j]].as_ref() else {
                continue;
            };
            if cma[j] < 0 {
                continue;
            }
            let (head, title) = &tab.cma[cma[j] as usize];
            if *head < 0 || *head == locality[j] || title.contains(&fold(&x.pick_name(loc)?)) {
                continue;
            }
            if rolls_up(x.tables, pop[j], tab.population[*head as usize]) {
                out.put(CITY, pts[j], self.csd, *head, Rule::Metro, Make::Own);
                city[j] = *head;
            }
        }
        let rolled: Vec<usize> = (0..m).filter(|&j| city[j] != locality[j]).collect();
        if !rolled.is_empty() {
            // how far the point is from the city it rolled up to
            let (rl, ro) = pick(lat, lon, &rolled);
            let feats: Vec<i64> = rolled.iter().map(|&j| city[j]).collect();
            // only the answer's matches read it, which an area's answer leaves out
            let csd = x.cat.polygons(self.csd)?;
            let km = placewise_pack::probe::quiet(|| csd.nearest_edge_km(&rl, &ro, &feats))?;
            for (&j, d) in rolled.iter().zip(km) {
                out.city_km[pts[j]] = Some(d);
            }
        }
        Ok((city, cma))
    }
}
