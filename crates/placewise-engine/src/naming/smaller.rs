//! The smaller place people name inside a municipal unit: the unit's town is the locality
//! ([`super::municipal`]), and Göreme in Nevşehir or Ubud in Gianyar its `sublocality`, as Rouge is
//! in Toronto (docs/naming.md, "Municipal units").
//!
//! It is a GeoNames place whose own point lies in the same unit: the place the point
//! answers without the unit (its world-towns outline's, else the city score's), within
//! `sublocality_scored_km`; else the nearest within
//! `sublocality_km`. Never the unit's own town or city, nor a place named like them: the town again
//! under another spelling, language or type word ("Mandaluyong" in "Mandaluyong City"); nor the
//! town of another unit, whose point GeoNames has over the border. With none, the field stays
//! empty. The place is a point, not an outline: its match is `near`. The label leads with the
//! first ([`crate::results::label`]), so its source tells the two apart (`score`, `inside`).

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::sphere::haversine_km;
use placewise_pack::{Container, Error, probe};

use super::common::geonames_inside;
use super::municipal::{Municipal, Town};
use super::rules::{extends_folded, fold};
use super::{Make, Named, Pick, SUBLOCALITY, Tables};
use crate::answer::{Cities as CitiesAnswer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::cities::Cities;
use crate::consts::LIST_SEPARATOR;
use crate::margins::range;

/// What a town is called, folded.
#[derive(Default)]
struct Names {
    /// its names, in every language its unit and its places have
    own: BTreeSet<String>,
    aliases: BTreeSet<String>,
}

impl Names {
    /// The names of a town's unit, and of the places that are its locality and city.
    fn of<C: Container>(cat: &Catalog<C>, t: &Town) -> Result<Self, Error> {
        let mut out = Self::default();
        let mut add = |layer: LayerId, row: usize| -> Result<(), Error> {
            for field in &cat.layer(layer)?.meta().fields {
                let field = field.name.as_str();
                let aliases = field == "aliases";
                if !(aliases || field == "name" || field == "asciiname" || field.starts_with("name_")) {
                    continue;
                }
                let Some(column) = cat.strs(layer, field)? else {
                    continue;
                };
                let into = if aliases { &mut out.aliases } else { &mut out.own };
                into.extend(
                    column
                        .get(row)
                        .split(LIST_SEPARATOR)
                        .map(fold)
                        .filter(|n| !n.is_empty()),
                );
            }
            Ok(())
        };
        add(t.layer, t.row)?;
        add(t.locality.layer, t.locality.row)?;
        add(t.city.layer, t.city.row)?;
        Ok(out)
    }

    /// Whether a place called `name`, with `aliases`, is the town again.
    fn is(&self, name: &str, aliases: &str) -> bool {
        let name = fold(name);
        name.is_empty()
            || self.own.contains(&name)
            || self.aliases.contains(&name)
            || self.own.iter().any(|own| extends_folded(own, &name))
            || aliases.split(LIST_SEPARATOR).any(|a| self.own.contains(&fold(a)))
    }
}

impl Named {
    /// The smaller place each point of a municipal unit is at, as its sublocality; not where a
    /// country pack's rules named the point. `without`: per point, the cities row it answers without
    /// the unit (-1: none).
    pub fn smaller_places<C: Container>(
        &mut self,
        cat: &Catalog<C>,
        cities: &Cities,
        tables: &Tables,
        units: &Municipal,
        c: &CitiesAnswer,
        without: &[i64],
        lat: &[f64],
        lon: &[f64],
    ) -> Result<(), Error> {
        let mut by_layer: BTreeMap<LayerId, Vec<usize>> = BTreeMap::new();
        for (i, t) in self.town.iter().enumerate() {
            if let Some(t) = t.as_ref().filter(|_| !self.answered[i]) {
                by_layer.entry(t.layer).or_default().push(i);
            }
        }
        let aliases = cat.strs_or_empty(cities.layer, "aliases")?;
        let own = cat.strs_or_empty(cities.layer, "name")?;
        let coords = cat.coords(cities.layer)?;
        let pick = |row: usize, rule: Rule| {
            Some(Pick {
                layer: cities.layer,
                row,
                make: Make::Sublocality,
                rule,
            })
        };
        for (key, pts) in by_layer {
            let unit: Vec<i64> = pts
                .iter()
                .map(|&i| self.town[i].as_ref().map_or(-1, |t| t.row as i64))
                .collect();
            let mut names: BTreeMap<i64, Names> = BTreeMap::new();
            for t in pts.iter().filter_map(|&i| self.town[i].as_ref()) {
                if let std::collections::btree_map::Entry::Vacant(v) = names.entry(t.row as i64) {
                    v.insert(Names::of(cat, t)?);
                }
            }
            let skip = |j: usize, row: usize, name: &str| {
                units.towns.contains(&(row as i64))
                    || names.get(&unit[j]).is_none_or(|n| n.is(name, aliases.get(row)))
            };
            let mut rest = Vec::with_capacity(pts.len());
            for (j, &i) in pts.iter().enumerate() {
                let Ok(row) = usize::try_from(without[i]) else {
                    rest.push(j);
                    continue;
                };
                let reach = tables.sublocality_scored_km;
                let ours = cities.inside(cat, key, &[row])? == [unit[j]] && !skip(j, row, own.get(row));
                let at = (coords.lat[row], coords.lon[row]);
                let near = haversine_km(lat[i], lon[i], at.0, at.1) <= reach;
                if ours {
                    // an area probe: that place is every point's (CITIES, TOWNS), and so is the
                    // side of the reach it is on
                    probe::check(&lat[i..=i], &lon[i..=i], |_, region, limits| {
                        let (lo, hi) = range(region, limits, at.0, at.1);
                        if if near { hi <= reach } else { lo > reach } {
                            Ok(())
                        } else {
                            Err(format!("place {row} is {lo:.1} to {hi:.1} km away"))
                        }
                    });
                }
                if ours && near {
                    self.fields[SUBLOCALITY][i] = pick(row, Rule::Score);
                } else {
                    rest.push(j);
                }
            }
            let some = |of: &[i64]| rest.iter().map(|&j| of[j]).collect::<Vec<_>>();
            let at: Vec<usize> = rest.iter().map(|&j| pts[j]).collect();
            let found = geonames_inside(
                cat,
                cities,
                (lat, lon),
                key,
                &at,
                &some(&unit),
                c,
                tables.sublocality_km,
                &tables.sublocality_excluded,
                |k, row, name| skip(rest[k], row, name),
            )?;
            for (&i, r) in at.iter().zip(found) {
                if let Ok(row) = usize::try_from(r) {
                    self.fields[SUBLOCALITY][i] = pick(row, Rule::Inside);
                }
            }
        }
        Ok(())
    }
}
