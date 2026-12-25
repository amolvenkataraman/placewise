//! Official states and provinces from any pack: a `states` layer with a `country` column (ISO
//! 3166-1 alpha-2) decides the admin1 where the world pack's Natural Earth line, drawn to about a
//! kilometre, only approximates it, as the US, Canada and India packs' own units do.
//!
//! - A unit whose id is a world admin1's ("iso:TR-34") is that admin1: the answer keeps the world
//!   pack's Place, with its id and its names in every language, and names this layer as its source.
//!   A unit the world pack doesn't have (a province made since) answers itself.
//! - Only units of the country the point is in, and only outside every disputed area. A world admin1
//!   the worldview tables have entries about keeps its outline: no unit takes ground from it or
//!   gives it any. The worldview's rules then run as on Natural Earth's line. The unit never
//!   decides the country: a national file's idea of its border is one side's.
//! - A point in no unit (off the shore they are clipped to) takes the nearest within the shore snap
//!   where that is another state than the world pack's.
//! - Where the world pack's admin1 no longer exists (Kenya's provinces, a `replaces` column of the
//!   units that took its ground), a point in no unit takes the nearest within REPLACED_KM: beside
//!   the border, where Natural Earth's line runs outside the file's, the old one is no answer.
//! - An outline drawn from other data (`method` "derived") is no state border and is never read.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::{Container, Error};

use crate::answer::Rule;
use crate::catalog::{Catalog, LayerId};
use crate::consts::{REPLACED_KM, STATES_LAYER};
use crate::naming::units::Units;

/// The unit a point takes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Found {
    pub layer: LayerId,
    /// the unit's row in `layer`
    pub row: usize,
    /// the world admin1 it is, or -1: it answers itself
    pub admin1: i64,
    pub rule: Rule,
}

/// Every pack's official states.
#[derive(Default)]
pub struct States {
    layers: Vec<(Units, Vec<i64>)>,
    /// per layer, the world admin1s its units replaced
    replaced: Vec<BTreeSet<i64>>,
    /// per row of each layer, whether it may answer
    usable: Vec<Vec<bool>>,
    /// the world admin1s the worldview tables have entries about, which keep their outlines
    pub listed: BTreeSet<i64>,
}

impl States {
    /// The `states` layers with a `country` column; None without any. `row_of_id`: the world
    /// admin1s; `listed`: those with worldview entries; `may(row, country)`: whether a world admin1
    /// is one of `country`'s, so that a unit of it may answer.
    pub fn new<C: Container>(
        cat: &Catalog<C>,
        row_of_id: &BTreeMap<String, i64>,
        listed: BTreeSet<i64>,
        may: impl Fn(usize, &str) -> bool,
    ) -> Result<Option<Self>, Error> {
        let mut out = Self {
            listed,
            ..Self::default()
        };
        for units in Units::layers(cat, STATES_LAYER)? {
            let ids = cat.strs_or_empty(units.key, "id")?;
            let row: Vec<i64> = ids
                .iter()
                .map(|id| row_of_id.get(id).copied().unwrap_or(-1))
                .collect();
            let old = cat.strs_or_empty(units.key, "replaces")?;
            let gone = old.iter().flat_map(|ids| ids.split('|'));
            let gone = gone.filter_map(|id| row_of_id.get(id).copied());
            out.replaced.push(
                gone.filter(|w| !out.listed.contains(w) && !row.contains(w))
                    .collect(),
            );
            let usable = row
                .iter()
                .enumerate()
                .map(|(r, &w)| {
                    let one = w < 0 || (!out.listed.contains(&w) && may(w as usize, &units.country[r]));
                    one && !units.is_derived(r)
                })
                .collect();
            out.usable.push(usable);
            out.layers.push((units, row));
        }
        Ok((!out.layers.is_empty()).then_some(out))
    }

    /// Whether `layer` is one of these: its rows answer as an admin1 of their own.
    pub fn has(&self, layer: LayerId) -> bool {
        self.layers.iter().any(|(u, _)| u.key == layer)
    }

    /// Per point the unit of its country (`code`; None: not asked) that holds it, or, where no unit
    /// does, the nearest within `shore_km` if that isn't the world admin1 `now` has, or within
    /// REPLACED_KM if that one is gone.
    pub fn find<C: Container>(
        &self,
        cat: &Catalog<C>,
        lat: &[f64],
        lon: &[f64],
        code: &[Option<&str>],
        now: &[i64],
        shore_km: f64,
    ) -> Result<Vec<Option<Found>>, Error> {
        let mut out = vec![None; lat.len()];
        for (((units, admin1), usable), gone) in self.layers.iter().zip(&self.usable).zip(&self.replaced) {
            let pts: Vec<usize> = (0..lat.len())
                .filter(|&i| out[i].is_none() && code[i].is_some_and(|c| units.countries.contains(c)))
                .collect();
            if pts.is_empty() {
                continue;
            }
            let found = |r: i64, rule: Rule| Found {
                layer: units.key,
                row: r as usize,
                admin1: admin1[r as usize],
                rule,
            };
            let holding = units.holding(cat, lat, lon, code, &pts, |r| usable[r])?;
            let mut miss = Vec::new();
            for (j, &p) in pts.iter().enumerate() {
                if holding.row[j] >= 0 {
                    out[p] = Some(found(holding.row[j], Rule::Polygon));
                } else if !holding.held[j] {
                    miss.push(p);
                }
            }
            let (old, kept): (Vec<usize>, Vec<usize>) = miss.iter().partition(|&&p| gone.contains(&now[p]));
            for (pts, km) in [(old, REPLACED_KM), (kept, shore_km)] {
                let near = units.nearest(cat, lat, lon, code, &pts, km, |r| usable[r])?;
                for (&p, (_, r)) in pts.iter().zip(near) {
                    if r >= 0 && (admin1[r as usize] < 0 || admin1[r as usize] != now[p]) {
                        out[p] = Some(found(r, Rule::Nearest));
                    }
                }
            }
        }
        Ok(out)
    }
}

/// The admin1 of a point as search reads it.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Named {
    /// the code after the country's ("CA"), "" for a unit with no ISO 3166-2 code
    pub code: String,
    /// the stored name
    pub name: String,
    pub at: Option<(LayerId, usize)>,
    /// the layer and rule that decided it ([`crate::results::Sources`])
    pub source: String,
    /// decided by an official border rather than the world pack's approximate line
    pub official: bool,
}

impl<C: Container> crate::Engine<C> {
    /// The admin1 of each point of an admin answer; empty where there is none.
    pub fn admin1_named(&self, a: &crate::answer::Admin) -> Result<Vec<Named>, Error> {
        let cat = &self.catalog;
        let mut out = vec![Named::default(); a.len()];
        for (i, one) in out.iter_mut().enumerate() {
            let world = || Some((self.admin.admin1?, usize::try_from(a.aidx[i]).ok()?));
            let Some((layer, row)) = a.own_state(i).or_else(world) else {
                continue;
            };
            let (from, rule) = a.state[i].map_or((layer, a.amode[i]), |s| (s.layer, s.rule));
            *one = Named {
                code: cat.strs_or_empty(layer, "code")?.get(row).to_string(),
                name: cat.strs_or_empty(layer, "name")?.get(row).to_string(),
                at: Some((layer, row)),
                source: format!("{}:{}", cat.key(from), rule.as_str()),
                official: a.state[i].is_some(),
            };
        }
        Ok(out)
    }
}
