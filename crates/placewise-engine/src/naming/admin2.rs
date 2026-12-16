//! Admin 2 from any pack with an `admin2` layer (placewise.engine.naming.admin2, packbuild
//! admin2.packs and china): the country packs of #25 and the China family's (#24).
//!
//! Every such layer has a `country` column (ISO 3166-1 alpha-2) and may hold several countries.
//! A point gets the unit containing it (or, on the coast, the nearest within the shore snap) of
//! a layer row whose country is the one the world pack places it in on de facto ground. In a
//! disputed area it does only while the reported country is that de facto one, or one the
//! worldview gives that whole country to: the CN view reports Taiwan in China and Taipei's
//! districts still answer, while the IN view, which takes only Pakistan's part of Kashmir (an
//! area, not Pakistan), gets no Pakistani district there. Points a country pack's own rules gave
//! an admin 2 (usa, can, ind) keep it. The pick's rule is "polygon" or "nearest".

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::{Container, Error};

use super::common::near_features;
use super::{ADMIN2, Make, Named};
use crate::admin::{Admin, pick};
use crate::answer::{Admin as AdminAnswer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::consts::ADMIN2_LAYER;
use crate::worldview::Order;

struct Layer {
    key: LayerId,
    /// per row, its country
    country: Vec<String>,
    countries: BTreeSet<String>,
    /// per row, its place in the layer's order (a schema-3 layer's priority: rows are stored in
    /// spatial order): of several units containing a point, the first answers
    order: Vec<u32>,
}

pub struct Admin2 {
    layers: Vec<Layer>,
}

impl Admin2 {
    /// The `admin2` layers with a `country` column, in pack order; None without any.
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let mut layers = Vec::new();
        for key in cat.layers() {
            if cat.name(key) != ADMIN2_LAYER || !cat.has_field(key, "country") {
                continue;
            }
            let country: Vec<String> = cat
                .strs_or_empty(key, "country")?
                .iter()
                .map(String::from)
                .collect();
            let countries = country.iter().cloned().collect();
            let order = match cat.layer(key)?.priority()? {
                Some(p) => p.into_owned(),
                None => (0..country.len() as u32).collect(),
            };
            layers.push(Layer {
                key,
                country,
                countries,
                order,
            });
        }
        Ok((!layers.is_empty()).then_some(Self { layers }))
    }

    /// The countries each layer answers, by layer key.
    pub fn countries<C: Container>(&self, cat: &Catalog<C>) -> BTreeMap<String, BTreeSet<String>> {
        self.layers
            .iter()
            .map(|l| (cat.key(l.key).to_string(), l.countries.clone()))
            .collect()
    }

    /// Fill `out`'s admin2 where no rule gave one.
    #[allow(clippy::too_many_arguments)]
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        order: &Order,
        a: &AdminAnswer,
        lat: &[f64],
        lon: &[f64],
        shore_km: f64,
        out: &mut Named,
    ) -> Result<(), Error> {
        let Some(wv) = admin.worldviews.as_ref() else {
            return Ok(());
        };
        // the de facto country of each point (its holder's code for a unit that is nobody's
        // country: curated de_facto_units), where the reported country agrees with it
        let whole = |i: usize, holder: i64| {
            let view = order.label(a.applied[i]).to_ascii_lowercase();
            a.view[i] == holder
                || wv
                    .assign
                    .get(&view)
                    .is_some_and(|rows| rows.get(holder as usize) == Some(&a.view[i]))
        };
        let code: Vec<Option<&str>> = (0..lat.len())
            .map(|i| {
                let c = a.cidx[i];
                let ok = c >= 0
                    && a.foreign[i] < 0
                    && out.fields[ADMIN2][i].is_none()
                    && (a.area[i] < 0 || whole(i, wv.de_facto_row[c as usize]));
                ok.then(|| wv.code[c as usize].as_str()).filter(|s| !s.is_empty())
            })
            .collect();
        for layer in &self.layers {
            let pts: Vec<usize> = (0..lat.len())
                .filter(|&i| out.fields[ADMIN2][i].is_none())
                .filter(|&i| code[i].is_some_and(|c| layer.countries.contains(c)))
                .collect();
            if pts.is_empty() {
                continue;
            }
            let (pl, po) = pick(lat, lon, &pts);
            let ours = |j: usize, r: i64| Some(layer.country[r as usize].as_str()) == code[pts[j]];
            let before = |r: i64, than: i64| layer.order[r as usize] < layer.order[than as usize];
            // the first unit (in the layer's order) of the point's own country containing it:
            // neighbours' simplified outlines overlap by slivers
            let mut row = vec![-1i64; pts.len()];
            let (q, f) = cat.polygons(layer.key)?.query_every(&pl, &po);
            for (&j, &r) in q.iter().zip(&f) {
                let j = j as usize;
                if ours(j, r) && (row[j] < 0 || before(r, row[j])) {
                    row[j] = r;
                }
            }
            for (j, &r) in row.iter().enumerate() {
                if r >= 0 {
                    out.put(ADMIN2, pts[j], layer.key, r, Rule::Polygon, Make::Own);
                }
            }
            // else, on the coast, the nearest of its units within the shore snap
            let miss: Vec<usize> = (0..pts.len()).filter(|&j| row[j] < 0).collect();
            if miss.is_empty() || shore_km <= 0.0 {
                continue;
            }
            let (ml, mo) = pick(&pl, &po, &miss);
            let (q, f, d) = near_features(cat, layer.key, &ml, &mo, shore_km)?;
            let mut best: Vec<(f64, i64)> = vec![(f64::INFINITY, -1); miss.len()];
            for ((&k, &r), &km) in q.iter().zip(&f).zip(&d) {
                let k = k as usize;
                if ours(miss[k], r) && (km < best[k].0 || (km == best[k].0 && before(r, best[k].1))) {
                    best[k] = (km, r);
                }
            }
            for (k, &(_, r)) in best.iter().enumerate() {
                if r >= 0 {
                    out.put(ADMIN2, pts[miss[k]], layer.key, r, Rule::Nearest, Make::Own);
                }
            }
        }
        Ok(())
    }
}
