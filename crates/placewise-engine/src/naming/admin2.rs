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
//! an admin 2 (usa, can, ind) keep it, except that a share-alike pack's unit (`ind-sa`'s
//! OpenStreetMap districts: the user opted in) replaces it where one contains the point. The
//! pick's rule is "polygon" or "nearest"; "derived" for a row whose `method` says its outline was
//! drawn from other data, which answers only the points it holds.
//!
//! A unit whose source gives it no name answers nothing, and no neighbour answers in its place.
//!
//! Admin 3 (the share-alike packs' `admin3` layers) is answered by the same rules into its own
//! field.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::{Container, Error};

use super::units::{Units, holders};
use super::{Make, Named};
use crate::admin::Admin;
use crate::answer::{Admin as AdminAnswer, Rule};
use crate::catalog::Catalog;
use crate::worldview::Order;

/// The layers called `name` with a `country` column, answering naming field `field` (admin 2
/// from `admin2` layers, admin 3 from `admin3` layers).
pub struct Admin2 {
    layers: Vec<Units>,
    field: usize,
}

impl Admin2 {
    /// The `name` layers with a `country` column, in pack order, answering `field`; None
    /// without any.
    pub fn new<C: Container>(cat: &Catalog<C>, name: &str, field: usize) -> Result<Option<Self>, Error> {
        let layers = Units::layers(cat, name)?;
        Ok((!layers.is_empty()).then_some(Self { layers, field }))
    }

    /// The countries each layer answers, by layer key.
    pub fn countries<C: Container>(&self, cat: &Catalog<C>) -> BTreeMap<String, BTreeSet<String>> {
        self.layers
            .iter()
            .map(|l| (cat.key(l.key).to_string(), l.countries.clone()))
            .collect()
    }

    /// Fill `out`'s field where no rule gave one (a share-alike layer's polygon also where a
    /// non-share-alike one did).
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
        let Some(code) = holders(admin, order, a) else {
            return Ok(());
        };
        let field = self.field;
        // share-alike layers first: a point's pick may be replaced while it is empty, or, by a
        // share-alike layer, while it isn't one already (the first share-alike unit answers)
        let sa_first = self
            .layers
            .iter()
            .filter(|l| l.share_alike)
            .chain(self.layers.iter().filter(|l| !l.share_alike));
        for layer in sa_first {
            let open = |i: usize| match &out.fields[field][i] {
                None => true,
                Some(p) => layer.share_alike && !cat.is_share_alike(p.layer),
            };
            let pts: Vec<usize> = (0..lat.len())
                .filter(|&i| open(i))
                .filter(|&i| code[i].is_some_and(|c| layer.countries.contains(c)))
                .collect();
            if pts.is_empty() {
                continue;
            }
            let names = cat.strs_or_empty(layer.key, "name")?;
            let named = |r: i64| r >= 0 && !names.get(r as usize).is_empty();
            let row = layer.holding(cat, lat, lon, &code, &pts, |_| true)?.row;
            for (j, &r) in row.iter().enumerate() {
                if named(r) {
                    out.put(
                        field,
                        pts[j],
                        layer.key,
                        r,
                        layer.rule(r, Rule::Polygon),
                        Make::Own,
                    );
                }
            }
            // else, on the coast, the nearest of its units within the shore snap (never in place
            // of another rule's answer)
            let miss: Vec<usize> = (0..pts.len())
                .filter(|&j| row[j] < 0 && out.fields[field][pts[j]].is_none())
                .map(|j| pts[j])
                .collect();
            let near = layer.nearest(cat, lat, lon, &code, &miss, shore_km, |r| !layer.is_derived(r))?;
            for (&p, (_, r)) in miss.iter().zip(near) {
                if named(r) {
                    out.put(field, p, layer.key, r, Rule::Nearest, Make::Own);
                }
            }
        }
        Ok(())
    }
}
