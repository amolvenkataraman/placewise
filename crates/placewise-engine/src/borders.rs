//! Country borders from the country packs (placewise.engine._borders): where Natural Earth's
//! 1:10m country polygons and a country pack's precise first-level units disagree, the units
//! decide the country.
//!
//! - a point inside a unit (USA states, Canadian provinces, Indian states) that belongs to another
//!   country than the one Natural Earth gives it, or, for units clipped to the shoreline, to a
//!   country where Natural Earth gives none, takes the unit's country, with that layer as its
//!   source;
//! - Natural Earth's answer stands where its own country's pack also has a unit there, and within
//!   BORDER_DEPTH_KM of the unit's edge; where two other packs both claim the point, the one it
//!   lies deeper inside wins;
//! - never in a disputed area, and never from a unit flagged as ground only one view gives its
//!   country (the India pack's `india_view_only`);
//! - a unit's country: the world admin1 carrying its id when there is one, none for other ISO
//!   3166-2 ids the world pack doesn't know (the US territories), else the pack's country.

use std::collections::BTreeMap;

use placewise_pack::{Container, Error};

use crate::admin::{Admin, pick};
use crate::answer::{Admin as Answer, Rule};
use crate::catalog::{Catalog, LayerId};
use crate::consts::{
    BORDER_DEPTH_KM, CAN_PROVINCES, IND_STATES, IND_VIEW_ONLY, ISO_ID_PREFIX, USA_STATES, is_can_pack,
    is_ind_pack, is_usa_pack,
};

/// One country pack's units.
struct Units {
    layer: LayerId,
    /// per unit, the countries row it belongs to (-1: left out)
    country: Vec<i64>,
    home: i64,
    /// clipped to the shoreline: evidence of land where Natural Earth has none
    land: bool,
}

type UnitRule<C> = (
    fn(&Catalog<C>, usize) -> bool,
    &'static str,
    &'static str,
    Option<&'static str>,
    bool,
);

/// The country packs' states and provinces.
pub struct Borders {
    units: Vec<Units>,
}

/// A pack column's flags: a non-zero number, or text other than "", "0", "false", "no".
pub fn truthy<C: Container>(cat: &Catalog<C>, id: LayerId, field: &str) -> Result<Option<Vec<bool>>, Error> {
    if !cat.has_field(id, field) {
        return Ok(None);
    }
    if let Ok(Some(s)) = cat.strs(id, field) {
        let flags = s.table_flags(|v| !matches!(v.trim().to_lowercase().as_str(), "" | "0" | "false" | "no"));
        return Ok(Some(s.by_row(&flags)));
    }
    Ok(cat
        .f64s(id, field)?
        .map(|v| v.iter().map(|&x| x != 0.0).collect()))
}

impl Borders {
    pub fn new<C: Container>(cat: &Catalog<C>, admin: &Admin) -> Result<Self, Error> {
        let mut units = Vec::new();
        let Some(wv) = &admin.worldviews else {
            return Ok(Self { units });
        };
        // (which packs, their country, the units' layer, flag column, clipped to the shoreline).
        // Only shoreline-clipped units are evidence of land where Natural Earth has none: the
        // Census and StatCan cartographic boundaries leave out the sea and the Great Lakes; the
        // India pack's states, unions of PIN-code areas, take in lagoons such as Chilika Lake.
        let rules: [UnitRule<C>; 3] = [
            (is_usa_pack, "US", USA_STATES, None, true),
            (is_can_pack, "CA", CAN_PROVINCES, None, true),
            (is_ind_pack, "IN", IND_STATES, Some(IND_VIEW_ONLY), false),
        ];
        for (accepts, country, name, flag, land) in rules {
            let pack = (0..cat.packs().len()).find(|&p| accepts(cat, p) && cat.has(p, name));
            let home = wv.row_of_iso2.get(country).copied().unwrap_or(-1);
            let (Some(p), true) = (pack, home >= 0) else {
                continue;
            };
            let layer = cat.in_pack(p, name).expect("the pack has the layer");
            let ids = cat.strs_or_empty(layer, "id")?;
            let mut out: Vec<i64> = ids
                .iter()
                .map(|uid| match admin.admin1_row_of_id.get(uid) {
                    Some(&r) => admin.admin1_country[r as usize],
                    None if uid.starts_with(ISO_ID_PREFIX) => -1,
                    None => home,
                })
                .collect();
            if let Some(flagged) = flag.map(|f| truthy(cat, layer, f)).transpose()?.flatten() {
                for (c, f) in out.iter_mut().zip(flagged) {
                    if f {
                        *c = -1;
                    }
                }
            }
            if out.iter().any(|&c| c >= 0) {
                units.push(Units {
                    layer,
                    country: out,
                    home,
                    land,
                });
            }
        }
        Ok(Self { units })
    }

    /// Whether no pack has units that can correct a country.
    pub fn is_empty(&self) -> bool {
        self.units.is_empty()
    }

    /// Correct `a.cidx` and `a.cmode` in place; `a.csrc` names the unit layer that decided.
    pub fn answer<C: Container>(
        &self,
        cat: &Catalog<C>,
        admin: &Admin,
        a: &mut Answer,
        lat: &[f64],
        lon: &[f64],
    ) -> Result<(), Error> {
        let n = lat.len();
        if self.units.is_empty() {
            return Ok(());
        }
        let on_polygon: Vec<bool> = a.cmode.iter().map(|&m| m == Rule::Polygon).collect();
        let mut found: Vec<(Vec<usize>, usize, Vec<i64>)> = Vec::new();
        let mut own = vec![false; n];
        for (u, units) in self.units.iter().enumerate() {
            let pts: Vec<usize> = (0..n)
                .filter(|&i| {
                    let other = a.cidx[i] != units.home;
                    let ask = if units.land {
                        other || !on_polygon[i]
                    } else {
                        other && on_polygon[i]
                    };
                    a.area[i] < 0 && ask
                })
                .collect();
            if pts.is_empty() {
                continue;
            }
            let (pl, po) = pick(lat, lon, &pts);
            let rows = cat.polygons(units.layer)?.query(&pl, &po, true);
            let (mut cp, mut cr) = (Vec::new(), Vec::new());
            for (&p, &r) in pts.iter().zip(&rows) {
                if r < 0 {
                    continue;
                }
                let country = units.country[r as usize];
                let agrees = country == a.cidx[p] && on_polygon[p];
                if agrees {
                    own[p] = true;
                } else if country >= 0 {
                    cp.push(p);
                    cr.push(r);
                }
            }
            if !cp.is_empty() {
                found.push((cp, u, cr));
            }
        }
        if found.is_empty() {
            return Ok(());
        }
        self.own_layers(cat, a, lat, lon, &found, &on_polygon, &mut own)?;
        // point -> (depth, unit, row): the unit correcting it, at least BORDER_DEPTH_KM inside
        let mut best: BTreeMap<usize, (f64, usize, i64)> = BTreeMap::new();
        let mut order: Vec<usize> = Vec::new();
        for (pts, u, rows) in &found {
            let keep: Vec<(usize, i64)> = pts
                .iter()
                .zip(rows)
                .filter(|(p, _)| !own[**p])
                .map(|(&p, &r)| (p, r))
                .collect();
            if keep.is_empty() {
                continue;
            }
            let ps: Vec<usize> = keep.iter().map(|k| k.0).collect();
            let (pl, po) = pick(lat, lon, &ps);
            let fs: Vec<i64> = keep.iter().map(|k| k.1).collect();
            let depth = cat
                .polygons(self.units[*u].layer)?
                .nearest_edge_km(&pl, &po, &fs)?;
            for ((p, r), d) in keep.into_iter().zip(depth) {
                if d >= BORDER_DEPTH_KM && best.get(&p).is_none_or(|b| d > b.0) {
                    if !best.contains_key(&p) {
                        order.push(p);
                    }
                    best.insert(p, (d, *u, r));
                }
            }
        }
        if best.is_empty() {
            return Ok(());
        }
        // outside every disputed area: points on a country polygon were tested already
        let test: Vec<usize> = order
            .iter()
            .copied()
            .filter(|&p| a.cmode[p] != Rule::Polygon)
            .collect();
        let mut disputed = vec![false; n];
        if let (Some(areas), false) = (admin.areas, test.is_empty()) {
            let (tl, to) = pick(lat, lon, &test);
            for (&p, r) in test.iter().zip(cat.polygons(areas)?.query(&tl, &to, true)) {
                disputed[p] = r >= 0;
            }
        }
        for p in order {
            if disputed[p] {
                continue;
            }
            let (_, u, r) = best[&p];
            let units = &self.units[u];
            a.cidx[p] = units.country[r as usize];
            a.cmode[p] = Rule::Polygon;
            a.csrc[p] = Some(units.layer);
        }
        Ok(())
    }

    /// Mark in `own` the claimed points that their Natural Earth country's own pack also has a
    /// unit at (generalised borders overlapping): Natural Earth's answer stands there.
    #[allow(clippy::too_many_arguments)]
    fn own_layers<C: Container>(
        &self,
        cat: &Catalog<C>,
        a: &Answer,
        lat: &[f64],
        lon: &[f64],
        found: &[(Vec<usize>, usize, Vec<i64>)],
        on_polygon: &[bool],
        own: &mut [bool],
    ) -> Result<(), Error> {
        let mut claimed: Vec<usize> = found.iter().flat_map(|(p, _, _)| p.iter().copied()).collect();
        claimed.sort_unstable();
        claimed.dedup();
        for units in &self.units {
            let pts: Vec<usize> = claimed
                .iter()
                .copied()
                .filter(|&p| a.cidx[p] == units.home && on_polygon[p] && !own[p])
                .collect();
            if pts.is_empty() {
                continue;
            }
            let (pl, po) = pick(lat, lon, &pts);
            for (&p, r) in pts.iter().zip(cat.polygons(units.layer)?.query(&pl, &po, true)) {
                if r >= 0 {
                    own[p] = units.country[r as usize] == units.home;
                }
            }
        }
        Ok(())
    }
}
