//! Layers of administrative units of one country each (a `country` column, ISO 3166-1 alpha-2) and
//! which unit a point gets: what the admin 2 rule ([`super::admin2`]), the municipal rule
//! ([`super::municipal`]) and the drawn postcode areas ([`crate::postal_areas`]) share.

use std::collections::BTreeSet;

use placewise_pack::{Container, Error, Kind};

use super::common::near_features;
use crate::admin::{Admin, pick};
use crate::answer::{Admin as AdminAnswer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::consts::{METHOD_DERIVED, METHOD_FIELD};
use crate::worldview::Order;

/// A layer of units.
pub struct Units {
    pub key: LayerId,
    /// per row, its country
    pub country: Vec<String>,
    pub countries: BTreeSet<String>,
    /// per row, its place in the layer's order (a schema-3 layer's priority: rows are stored in
    /// spatial order): of several units containing a point, the first answers
    order: Vec<u32>,
    /// in a share-alike pack
    pub share_alike: bool,
    /// per row, whether its outline was drawn from other data (`method` "derived"); None: no row
    derived: Option<Vec<bool>>,
}

/// The unit each point asked for lies in.
pub struct Holding {
    /// per point asked, the row of the unit taken (-1: none)
    pub row: Vec<i64>,
    /// per point asked, whether any unit of its country holds it, one `keep` refuses included
    pub held: Vec<bool>,
}

impl Units {
    /// The non-empty polygon layers called `name` with a `country` column, in pack order.
    pub fn layers<C: Container>(cat: &Catalog<C>, name: &str) -> Result<Vec<Self>, Error> {
        let mut layers = Vec::new();
        for key in cat.layers() {
            if cat.name(key) != name
                || !matches!(cat.kind(key), Kind::Polygon)
                || !cat.has_field(key, "country")
            {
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
            let derived = cat
                .strs(key, METHOD_FIELD)?
                .map(|m| m.rows_where(|v| v == METHOD_DERIVED));
            layers.push(Self {
                key,
                country,
                countries,
                order,
                share_alike: cat.is_share_alike(key),
                derived,
            });
        }
        Ok(layers)
    }

    /// Whether any row's outline was drawn from other data.
    pub fn any_derived(&self) -> bool {
        self.derived.as_ref().is_some_and(|d| d.contains(&true))
    }

    /// Whether row `r`'s outline was drawn from other data.
    pub fn is_derived(&self, r: usize) -> bool {
        self.derived.as_ref().is_some_and(|d| d[r])
    }

    /// The rule a unit taken answers by: `found` (its outline holds the point, or is the nearest)
    /// for an official one, "derived" for one drawn from other data.
    pub fn rule(&self, r: i64, found: Rule) -> Rule {
        if usize::try_from(r).is_ok_and(|r| self.is_derived(r)) {
            Rule::Derived
        } else {
            found
        }
    }

    fn before(&self, r: i64, than: i64) -> bool {
        self.order[r as usize] < self.order[than as usize]
    }

    /// Per point of `pts`, the first unit (in the layer's order) of the point's own country
    /// (`code`, by position in the batch) containing it that `keep` accepts: neighbours'
    /// simplified outlines overlap by slivers.
    pub fn holding<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        code: &[Option<&str>],
        pts: &[usize],
        keep: impl Fn(usize) -> bool,
    ) -> Result<Holding, Error> {
        let (pl, po) = pick(lat, lon, pts);
        let mut out = Holding {
            row: vec![-1; pts.len()],
            held: vec![false; pts.len()],
        };
        let (q, f) = cat.polygons(self.key)?.query_every(&pl, &po);
        for (&j, &r) in q.iter().zip(&f) {
            let j = j as usize;
            if Some(self.country[r as usize].as_str()) != code[pts[j]] {
                continue;
            }
            out.held[j] = true;
            if keep(r as usize) && (out.row[j] < 0 || self.before(r, out.row[j])) {
                out.row[j] = r;
            }
        }
        Ok(out)
    }

    /// Per point of `pts`, the unit of the point's own country that `keep` accepts whose outline
    /// is nearest within `shore_km`, and the km to it ((inf, -1): none): the shore snap, for
    /// points off a coast the outlines are clipped to.
    pub fn nearest<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        code: &[Option<&str>],
        pts: &[usize],
        shore_km: f64,
        keep: impl Fn(usize) -> bool,
    ) -> Result<Vec<(f64, i64)>, Error> {
        let mut best: Vec<(f64, i64)> = vec![(f64::INFINITY, -1); pts.len()];
        if pts.is_empty() || shore_km <= 0.0 {
            return Ok(best);
        }
        let (pl, po) = pick(lat, lon, pts);
        let (q, f, d) = near_features(cat, self.key, &pl, &po, shore_km)?;
        for ((&k, &r), &km) in q.iter().zip(&f).zip(&d) {
            let k = k as usize;
            let ours = Some(self.country[r as usize].as_str()) == code[pts[k]] && keep(r as usize);
            if ours && (km < best[k].0 || (km == best[k].0 && self.before(r, best[k].1))) {
                best[k] = (km, r);
            }
        }
        Ok(best)
    }
}

/// The country whose units each point may get: the one the world pack places it in on de facto
/// ground (its holder's code for a unit that is nobody's country: the worldview tables), or None.
/// In a disputed area only while the reported country is that de facto one, or one the worldview
/// gives that whole country to. None without worldviews.
pub fn holders<'w>(admin: &'w Admin, order: &Order, a: &AdminAnswer) -> Option<Vec<Option<&'w str>>> {
    let wv = admin.worldviews.as_ref()?;
    let whole = |i: usize, holder: i64| {
        let view = order.label(a.applied[i]).to_ascii_lowercase();
        a.view[i] == holder
            || wv
                .assign
                .get(&view)
                .is_some_and(|rows| rows.get(holder as usize) == Some(&a.view[i]))
    };
    let code = (0..a.len())
        .map(|i| {
            let c = a.cidx[i];
            let ok = c >= 0 && a.foreign[i] < 0 && (a.area[i] < 0 || whole(i, wv.de_facto_row[c as usize]));
            ok.then(|| wv.code[c as usize].as_str()).filter(|s| !s.is_empty())
        })
        .collect();
    Some(code)
}
