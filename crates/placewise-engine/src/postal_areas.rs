//! Postcode areas: `Result.postal` from any pack's `postal_areas` layer, outlines drawn from open
//! addresses and postcode points (`method` "derived") or official ones, one country per row
//! (docs/postal.md, "Areas").
//!
//! A point in one of its own country's areas (the country whose codes it takes,
//! [`crate::admin::Admin::postal_country`]) gets that code, after a country pack's own postal area
//! and before the nearest postcode point ([`crate::postal`]), which still answers between areas.
//! An area's id is its code's, `postal:<country>:<code>`: where an open postal pack has that id its
//! Place answers, so one code is one Place however it was found; else the area's own.

use std::collections::BTreeMap;

use placewise_pack::{Container, Error};

use crate::answer::Rule;
use crate::catalog::{Catalog, LayerId};
use crate::consts::POSTAL_AREAS_LAYER;
use crate::naming::units::Units;
use crate::postal::Postal;
use crate::results::places::PlaceRef;

/// Every pack's `postal_areas` layer, in catalogue order.
pub struct PostalAreas {
    layers: Vec<Layer>,
}

struct Layer {
    units: Units,
    /// per row, the Place of its code: the postcode point's with the same id, else the row's own
    place: Vec<PlaceRef>,
}

/// The area a point is in.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Found {
    /// the area
    pub layer: LayerId,
    pub row: usize,
    pub place: PlaceRef,
    /// "derived", or "polygon" for an official area
    pub rule: Rule,
}

impl PostalAreas {
    /// None when no pack has areas. `points`: the open packs' postcode points.
    pub fn new<C: Container>(cat: &Catalog<C>, points: Option<&Postal>) -> Result<Option<Self>, Error> {
        let mut layers = Vec::new();
        for units in Units::layers(cat, POSTAL_AREAS_LAYER)? {
            let ids = cat.strs_or_empty(units.key, "id")?;
            let mut place: Vec<PlaceRef> = (0..cat.count(units.key))
                .map(|r| PlaceRef::own(units.key, r))
                .collect();
            let mut rows_of: BTreeMap<&str, Vec<usize>> = BTreeMap::new();
            for (r, id) in ids.iter().enumerate() {
                rows_of.entry(id).or_default().push(r);
            }
            for part in points.map_or(&[][..], |p| &p.parts) {
                for (r, id) in cat.strs_or_empty(part.layer, "id")?.iter().enumerate() {
                    // the first pack with the id
                    for row in rows_of.remove(id).unwrap_or_default() {
                        place[row] = PlaceRef::own(part.layer, r);
                    }
                }
            }
            layers.push(Layer { units, place });
        }
        Ok((!layers.is_empty()).then_some(Self { layers }))
    }

    /// The area holding each point with `todo` set (`iso2`: the country whose codes it takes),
    /// from the first layer that has one.
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        iso2: &[&str],
        todo: &[bool],
    ) -> Result<Vec<Option<Found>>, Error> {
        let mut out = vec![None; lat.len()];
        let code: Vec<Option<&str>> = iso2.iter().map(|c| (!c.is_empty()).then_some(*c)).collect();
        for l in &self.layers {
            let pts: Vec<usize> = (0..lat.len())
                .filter(|&i| todo[i] && out[i].is_none())
                .filter(|&i| code[i].is_some_and(|c| l.units.countries.contains(c)))
                .collect();
            if pts.is_empty() {
                continue;
            }
            let found = l.units.holding(cat, lat, lon, &code, &pts, |_| true)?;
            for (&p, r) in pts.iter().zip(found.row) {
                if let Ok(row) = usize::try_from(r) {
                    out[p] = Some(Found {
                        layer: l.units.key,
                        row,
                        place: l.place[row],
                        rule: l.units.rule(r, Rule::Polygon),
                    });
                }
            }
        }
        Ok(out)
    }
}
