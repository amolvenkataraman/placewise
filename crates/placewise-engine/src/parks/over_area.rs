//! The parks near a point over an area (docs/area-lookup.md, "Parks near"): the proof that the
//! parks [`super::Parks::answer`] lists at one point of it are those it lists at every point.
//!
//! The distance to a park, an outline's border or a circle's edge, changes by no more than the
//! point moves. So from a cell's centre each park's distance is known for the whole cell within
//! the cell's radius, and the cell passes when no park the list could hold may enter it, leave it
//! or change places within those ranges. Cells that don't pass are cut
//! ([`probe::by_cells`]).

use placewise_pack::probe::{self, Limits, Region};
use placewise_pack::{Container, PolygonLayer};

use super::{Found, Parks};
use crate::catalog::Catalog;
use crate::consts::{PARK_POINT_NEIGHBOURS, PARKS_MAX_NEAR};
use crate::margins::{TOL_KM, clearly_below, crowded, slack, spread, stays_listed};
use crate::park_names::Names;

/// The most cells one proof measures: each reads the distance to every park it compares, so it
/// costs more than a cell of points.
const CELLS: usize = 256;

/// What a point found, and the rules it was found by.
pub(super) struct Listed<'a> {
    pub within: &'a [Found],
    pub near: &'a [Found],
    /// how near row `row` of park layer `l` counts
    pub near_km: &'a dyn Fn(usize, usize) -> f64,
}

/// An outline row whose border may come near enough to count somewhere in the area.
struct Outline<'a> {
    layer: usize,
    row: usize,
    near: f64,
    polygons: &'a PolygonLayer<'a>,
}

/// The distances from a cell's centre: to the borders of the [`Outline`]s, and per point layer to
/// its rows within reach.
struct Measured {
    outlines: Vec<f64>,
    points: Vec<(usize, Vec<(usize, f64)>)>,
}

/// A park row that may be found near some point of a cell.
#[derive(Clone, Copy, Debug)]
struct Entry<'s> {
    layer: usize,
    row: usize,
    park: &'s str,
    tier: usize,
    /// the least and greatest km to the border, or to the circle's edge (0: inside it)
    lo: f64,
    hi: f64,
    /// a point park's least and greatest km to its point
    centre: (f64, f64),
    /// found near every point of the cell
    always: bool,
}

/// Whether `a` is listed before `b` at every point: nearer, or, both points inside the two
/// parks' circles (distance 0 each), by tier and then in the order they were found. `alone`: no
/// other row of either park may be found, which would change that order.
fn before(a: &Entry<'_>, b: &Entry<'_>, alone: bool) -> bool {
    if clearly_below(a.hi, b.lo) {
        return true;
    }
    if a.hi > 0.0 || b.hi > 0.0 {
        return false;
    }
    let found_first = a.layer < b.layer || (a.layer == b.layer && clearly_below(a.centre.1, b.centre.0));
    a.tier < b.tier || (a.tier == b.tier && alone && found_first)
}

/// Whether the parks listed from `entries`, every row that may be found near some point of a
/// cell, are `near` at every point of it, in that order.
fn same_list(entries: &[Entry<'_>], near: &[Found]) -> Result<(), String> {
    let alone = |e: &Entry<'_>| entries.iter().filter(|o| o.park == e.park).count() == 1;
    let mut listed: Vec<&Entry<'_>> = Vec::with_capacity(near.len());
    for f in near {
        let e = entries
            .iter()
            .find(|e| e.layer == f.layer && e.row == f.row && e.always)
            .ok_or_else(|| format!("parks: row {} of layer {} may not be near", f.row, f.layer))?;
        // the nearest row answers for its park
        let nearest = |o: &Entry<'_>| (o.layer, o.row) == (e.layer, e.row) || clearly_below(e.hi, o.lo);
        if !entries.iter().filter(|o| o.park == e.park).all(nearest) {
            return Err(format!("parks: another part of {} may be nearer", e.park));
        }
        if let Some(last) = listed.last()
            && !before(last, e, alone(last) && alone(e))
        {
            return Err(format!("parks: {} and {} may swap", last.park, e.park));
        }
        listed.push(e);
    }
    let last = listed.last().filter(|_| near.len() == PARKS_MAX_NEAR);
    for e in entries {
        if listed.iter().any(|l| l.park == e.park) {
            continue;
        }
        if !last.is_some_and(|l| before(l, e, alone(l) && alone(e))) {
            return Err(format!("parks: {} may be listed", e.park));
        }
    }
    Ok(())
}

impl Parks {
    /// The parks near the point looked up in `region` are those near every point of it, in the
    /// same order, given that the parks within it are (the stage PARKS).
    pub(super) fn prove_near<C: Container>(
        &self,
        cat: &Catalog<C>,
        names: &Names,
        region: &Region,
        limits: &Limits,
        found: &Listed<'_>,
    ) -> Result<(), String> {
        let text = |e: placewise_pack::Error| e.to_string();
        let (lat, lon) = region.at;
        let r = spread(region) + 1e-6;
        let inside = |park: &str| {
            let mut all = found.within.iter();
            all.any(|f| self.layers[f.layer].park.get(f.row) == park)
        };
        // a park farther than this from the point is behind the last one listed everywhere
        let matters = match found.near {
            near if near.len() == PARKS_MAX_NEAR => near[near.len() - 1].km + 2.0 * r,
            _ => f64::INFINITY,
        };
        // the point layers with their reach, and the names of the point parks that matter: an
        // outline of the same name found near hides them
        let mut points = Vec::new();
        let mut names_of_points: Vec<u32> = Vec::new();
        for (l, pt) in self.layers.iter().enumerate().filter(|(_, o)| o.point) {
            let rows = 0..pt.tier.len();
            let reach = super::nan_max(rows.map(|row| pt.radius[row] + (found.near_km)(l, row)));
            if reach.is_nan() || pt.tier.is_empty() {
                continue; // none is ever found
            }
            let index = cat.point_index(pt.layer).map_err(text)?;
            for f in index.within(lat, lon, reach + r) {
                let edge = (f.km - pt.radius[f.index]).max(0.0);
                if edge - r <= (found.near_km)(l, f.index) && edge <= matters {
                    names_of_points.extend(names.keys(l, f.index));
                }
            }
            points.push((l, reach, index));
        }
        names_of_points.sort_unstable();
        names_of_points.dedup();
        let polygons = self
            .layers
            .iter()
            .map(|o| (!o.point).then(|| cat.polygons(o.layer)).transpose())
            .collect::<Result<Vec<_>, _>>()
            .map_err(text)?;
        let mut outlines: Vec<Outline<'_>> = Vec::new();
        let mut kept: std::collections::BTreeSet<&str> = std::collections::BTreeSet::new();
        for (l, polygons) in polygons.iter().enumerate() {
            let Some(polygons) = polygons else { continue };
            let near_km = |row: usize| (found.near_km)(l, row);
            let radius = super::nan_max((0..self.layers[l].tier.len()).map(near_km));
            if radius.is_nan() || radius <= 0.0 {
                continue; // none is ever near
            }
            let (_, rows, km) = polygons.near_boundary(&[lat], &[lon], radius + r);
            for (&f, d) in rows.iter().zip(km) {
                let row = f as usize;
                let near = near_km(row);
                if d - r > near || !names.named(l, row) {
                    continue;
                }
                let hides = |k: &u32| names_of_points.binary_search(k).is_ok();
                if d <= matters || names.keys(l, row).iter().any(hides) {
                    kept.insert(self.layers[l].park.get(row));
                }
                outlines.push(Outline {
                    layer: l,
                    row,
                    near,
                    polygons,
                });
            }
        }
        // every part of a park that matters
        outlines.retain(|o| kept.contains(self.layers[o.layer].park.get(o.row)));
        if outlines.len() > limits.features {
            return Err(format!("more than {} parks near the area", limits.features));
        }
        probe::by_cells(
            region,
            limits.cells.min(CELLS),
            TOL_KM,
            |lat, lon, r| {
                let reach = |km: f64| km + r + 2.0 * slack(km + r);
                let mut m = Measured {
                    outlines: Vec::with_capacity(outlines.len()),
                    points: Vec::with_capacity(points.len()),
                };
                for o in &outlines {
                    let km = o.polygons.nearest_edge_km_within(
                        &[lat],
                        &[lon],
                        &[o.row as i64],
                        Some(reach(o.near)),
                    );
                    m.outlines.push(km.map_err(text)?[0]);
                }
                for (l, km, index) in &points {
                    let rows = index.within(lat, lon, reach(*km));
                    if rows.len() > limits.features {
                        return Err(format!("more than {} parks near the area", limits.features));
                    }
                    m.points
                        .push((*l, rows.into_iter().map(|f| (f.index, f.km)).collect()));
                }
                Ok(m)
            },
            |m, r| same_list(&self.entries(names, found, &outlines, m, r, &inside), found.near),
        )
    }

    /// The park rows that may be found near some point within `r` km of where `m` was measured,
    /// but those of the parks the point is `inside`, which are never listed near.
    fn entries<'s>(
        &'s self,
        names: &Names,
        found: &Listed<'_>,
        outlines: &[Outline<'_>],
        m: &Measured,
        r: f64,
        inside: &dyn Fn(&str) -> bool,
    ) -> Vec<Entry<'s>> {
        let range = |d: f64| ((d - r - slack(d)).max(0.0), d + r + slack(d));
        let mut all: Vec<Entry<'s>> = Vec::new();
        for (o, &d) in outlines.iter().zip(&m.outlines) {
            let (lo, hi) = range(d);
            if lo <= o.near {
                let layer = &self.layers[o.layer];
                all.push(Entry {
                    layer: o.layer,
                    row: o.row,
                    park: layer.park.get(o.row),
                    tier: layer.tier[o.row],
                    lo,
                    hi,
                    centre: (lo, hi),
                    always: hi <= o.near,
                });
            }
        }
        let drawn = all.len();
        for (l, rows) in &m.points {
            let layer = &self.layers[*l];
            let k = PARK_POINT_NEIGHBOURS.min(layer.tier.len());
            for &(row, d) in rows {
                let near = (found.near_km)(*l, row);
                let centre = range(d);
                let edge = |km: f64| (km - layer.radius[row]).max(0.0);
                let (lo, hi) = (edge(centre.0), edge(centre.1));
                // compared so that a NaN distance or reach is never near, as in the lookup
                let maybe = lo <= near && names.named(*l, row);
                if !maybe || crowded(centre.0, k, rows.iter().map(|n| range(n.1).1)) {
                    continue;
                }
                let Some(hidden) = hidden(names, (*l, row), found.within, &all[..drawn]) else {
                    continue;
                };
                let others = rows.iter().filter(|n| n.0 != row).map(|n| range(n.1).0);
                all.push(Entry {
                    layer: *l,
                    row,
                    park: layer.park.get(row),
                    tier: layer.tier[row],
                    lo,
                    hi,
                    centre,
                    always: !hidden && hi <= near && stays_listed(centre.1, k, others),
                });
            }
        }
        all.retain(|e| !inside(e.park));
        all
    }
}

/// Whether an outline park of the same name may hide a point park somewhere in a cell: None when
/// one does at every point (a park the point is within, or one always found near whichever of its
/// parts answers for it).
fn hidden(names: &Names, (l, row): (usize, usize), within: &[Found], outlines: &[Entry<'_>]) -> Option<bool> {
    let keys = names.keys(l, row);
    let same = |l: usize, row: usize| names.keys(l, row).iter().any(|k| keys.contains(k));
    if within.iter().any(|f| same(f.layer, f.row)) {
        return None;
    }
    let mut maybe = false;
    for o in outlines.iter().filter(|o| same(o.layer, o.row)) {
        let mut parts = outlines.iter().filter(|p| p.park == o.park);
        if o.always && parts.all(|p| same(p.layer, p.row)) {
            return None;
        }
        maybe = true;
    }
    Some(maybe)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn entry(park: &'static str, row: usize, tier: usize, lo: f64, hi: f64) -> Entry<'static> {
        Entry {
            layer: 0,
            row,
            park,
            tier,
            lo,
            hi,
            centre: (lo, hi),
            always: true,
        }
    }

    fn found(rows: &[usize]) -> Vec<Found> {
        let one = |&row: &usize| Found {
            layer: 0,
            row,
            km: 0.0,
        };
        rows.iter().map(one).collect()
    }

    #[test]
    fn a_list_holds_while_nothing_may_enter_leave_or_swap() {
        let (a, b) = (entry("a", 0, 1, 1.0, 2.0), entry("b", 1, 1, 3.0, 4.0));
        assert!(same_list(&[a, b], &found(&[0, 1])).is_ok());
        assert!(same_list(&[a, b], &found(&[1, 0])).is_err());
        assert!(same_list(&[a, b], &found(&[0])).is_err()); // b is near too
        assert!(same_list(&[a], &found(&[0, 1])).is_err()); // b is not
        assert!(same_list(&[a, Entry { always: false, ..b }], &found(&[0, 1])).is_err());
        assert!(same_list(&[a, Entry { lo: 1.5, ..b }], &found(&[0, 1])).is_err());
        // a full list: what is always behind its last doesn't matter
        let (c, d) = (entry("c", 2, 1, 5.0, 6.0), entry("d", 3, 1, 7.0, 8.0));
        let near = found(&[0, 1, 2]);
        assert!(same_list(&[a, b, c, Entry { always: false, ..d }], &near).is_ok());
        assert!(same_list(&[a, b, c, Entry { lo: 5.5, ..d }], &near).is_err());
    }

    #[test]
    fn the_nearest_part_answers_for_its_park() {
        let (a, far) = (entry("a", 0, 1, 1.0, 2.0), entry("a", 1, 1, 3.0, 4.0));
        assert!(same_list(&[a, far], &found(&[0])).is_ok());
        assert!(same_list(&[a, Entry { lo: 2.0, ..far }], &found(&[0])).is_err());
    }

    #[test]
    fn inside_two_circles_the_tier_then_the_order_found_decides() {
        let at = |park, row, tier, centre| Entry {
            centre,
            ..entry(park, row, tier, 0.0, 0.0)
        };
        let (a, b) = (at("a", 0, 1, (4.0, 5.0)), at("b", 1, 2, (1.0, 2.0)));
        assert!(same_list(&[a, b], &found(&[0, 1])).is_ok());
        let b = Entry { tier: 1, ..b }; // the same tier: b's point is nearer, so it was found first
        assert!(same_list(&[a, b], &found(&[0, 1])).is_err());
        assert!(same_list(&[a, b], &found(&[1, 0])).is_ok());
        let b = Entry {
            centre: (1.0, 4.5),
            ..b
        };
        assert!(same_list(&[a, b], &found(&[1, 0])).is_err());
        // an edge that may be crossed is not a tie
        assert!(same_list(&[Entry { hi: 0.1, ..a }, b], &found(&[0, 1])).is_err());
    }
}
