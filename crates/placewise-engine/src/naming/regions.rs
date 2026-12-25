//! Regions outside the US, Canada and India packs' own: the metro areas of any pack's `metros`
//! layer and the curated regions of any pack's `regions` layer (docs/naming.md, "Regions").
//!
//! Every row has a `country` (ISO 3166-1 alpha-2), and answers only points of that country, by the
//! rule admin 2 uses ([`super::units::holders`]): in a disputed area only while the reported
//! country is its de facto holder, so an outline that strays over a border or a contested line
//! names nobody there. Regions overlap, so a point gets every one that holds it; there is no shore
//! snap, as a metro area or region is not an answer a point must have. A row whose `method` is
//! "derived" (a modelled metro area, no authority's) says so in its rule.

use std::collections::BTreeSet;

use placewise_pack::{Container, Error};

use super::Named;
use super::units::{Units, holders};
use crate::admin::{Admin, pick};
use crate::answer::{Admin as AdminAnswer, Rule};
use crate::catalog::Catalog;
use crate::consts::{METROS_LAYER, REGIONS, is_can_pack, is_ind_pack, is_usa_pack};
use crate::worldview::Order;

pub struct Regions {
    layers: Vec<Units>,
    countries: BTreeSet<String>,
}

impl Regions {
    /// The `regions` and `metros` layers of the packs whose own rules don't answer them; None
    /// without any.
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Option<Self>, Error> {
        let mut layers = Units::layers(cat, REGIONS)?;
        layers.retain(|l| {
            let p = cat.pack_of(l.key);
            !(is_usa_pack(cat, p) || is_can_pack(cat, p) || is_ind_pack(cat, p))
        });
        layers.extend(Units::layers(cat, METROS_LAYER)?);
        let countries = layers.iter().flat_map(|l| l.countries.clone()).collect();
        Ok((!layers.is_empty()).then_some(Self { layers, countries }))
    }

    /// Add every region holding each point to `out`, after the country packs' own.
    #[allow(clippy::too_many_arguments)]
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        order: &Order,
        a: &AdminAnswer,
        lat: &[f64],
        lon: &[f64],
        out: &mut Named,
    ) -> Result<(), Error> {
        let Some(code) = holders(admin, order, a) else {
            return Ok(());
        };
        let pts: Vec<usize> = (0..lat.len())
            .filter(|&i| code[i].is_some_and(|c| self.countries.contains(c)))
            .collect();
        if pts.is_empty() {
            return Ok(());
        }
        let (pl, po) = pick(lat, lon, &pts);
        for layer in &self.layers {
            let (q, f) = cat.polygons(layer.key)?.query_every(&pl, &po);
            for (&j, &r) in q.iter().zip(&f) {
                let (p, row) = (pts[j as usize], r as usize);
                if code[p] == Some(layer.country[row].as_str()) {
                    out.regions[p].push((layer.key, row, layer.rule(r, Rule::Polygon)));
                }
            }
        }
        Ok(())
    }
}
