//! Worldviews: which country each point is reported as, under an ordered list of views
//! (placewise.engine._worldview, docs/worldviews.md).
//!
//! Natural Earth's countries layer carries, per view XX, a column `adm0_a3_xx` naming the unit the
//! view groups each polygon into; its disputed areas (the world pack's `worldviews` layer) do the
//! same for areas drawn over the countries. An order such as ("IN", "de_facto") is read left to
//! right per point: "de_facto" the polygon's own country; "disputed" no country inside a disputed
//! area; a view code the unit it puts the area, else the polygon, in. The curated tables
//! ([`Curated`]) apply on top.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::{Container, Error};

use crate::catalog::{Catalog, LayerId};
use crate::consts::{DE_FACTO, DISPUTED, NO_VIEW, VIEW_COLUMN_PREFIX};

/// The curated worldview tables (placewise.constants.worldviews), each entry a decision
/// documented in docs/worldviews.md. The Python package passes its own; [`Curated::default`]
/// holds the same values.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Curated {
    /// units that are nobody's country -> the unit holding the ground (Siachen Glacier: India)
    pub de_facto_units: Vec<(String, String)>,
    /// disputed areas held by these units carry no `disputed` flag
    pub unflagged_holders: Vec<String>,
    /// per view, units it answers as another (CN: Hong Kong and Macau -> China)
    pub view_units: Vec<(String, Vec<(String, String)>)>,
    /// per order entry, the admin1 id each disputed area (by name) answers
    pub view_admin1: Vec<(String, Vec<(String, String)>)>,
    /// per view, the name a disputed area goes by
    pub view_area_names: Vec<(String, Vec<(String, String)>)>,
}

fn pairs(items: &[(&str, &str)]) -> Vec<(String, String)> {
    items
        .iter()
        .map(|(a, b)| ((*a).to_string(), (*b).to_string()))
        .collect()
}

impl Default for Curated {
    fn default() -> Self {
        Self {
            de_facto_units: pairs(&[("KAS", "IND")]),
            unflagged_holders: vec!["IND".into()],
            view_units: vec![("CN".into(), pairs(&[("HKG", "CHN"), ("MAC", "CHN")]))],
            view_admin1: vec![
                (DE_FACTO.into(), pairs(&[("Siachen Glacier", "iso:IN-LA")])),
                (
                    "IN".into(),
                    pairs(&[
                        ("Gilgit-Baltistan", "iso:IN-LA"),
                        ("Aksai Chin", "iso:IN-LA"),
                        ("Shaksgam Valley", "iso:IN-LA"),
                        ("Siachen Glacier", "iso:IN-LA"),
                        ("Azad Kashmir", "iso:IN-JK"),
                    ]),
                ),
            ],
            view_area_names: vec![(
                "IN".into(),
                pairs(&[("Azad Kashmir", "Pakistan-occupied Kashmir")]),
            )],
        }
    }
}

fn table<'a>(t: &'a [(String, Vec<(String, String)>)], key: &str) -> Option<&'a [(String, String)]> {
    t.iter().find(|(k, _)| k == key).map(|(_, v)| v.as_slice())
}

fn lookup<'a>(t: &'a [(String, String)], key: &str) -> Option<&'a str> {
    t.iter().find(|(k, _)| k == key).map(|(_, v)| v.as_str())
}

/// One entry of a worldview order.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Entry {
    DeFacto,
    Disputed,
    /// a view code, upper case ("IN")
    View(String),
}

/// A normalised worldview order, and the labels `applied` indexes: 0 "de_facto", 1 "disputed",
/// then each view of the order.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Order {
    pub entries: Vec<(Entry, u16)>,
    labels: Vec<String>,
}

pub const APPLIED_DE_FACTO: u16 = 0;
pub const APPLIED_DISPUTED: u16 = 1;

impl Order {
    /// An order from its normalised entries ("de_facto", "disputed", upper-case view codes).
    pub fn new<S: AsRef<str>>(entries: &[S]) -> Self {
        let mut labels = vec![DE_FACTO.to_string(), DISPUTED.to_string()];
        let mut out = Vec::new();
        for e in entries {
            let e = e.as_ref();
            let entry = match e {
                DE_FACTO => (Entry::DeFacto, APPLIED_DE_FACTO),
                DISPUTED => (Entry::Disputed, APPLIED_DISPUTED),
                view => {
                    let at = labels.iter().position(|l| l == view).unwrap_or_else(|| {
                        labels.push(view.to_string());
                        labels.len() - 1
                    });
                    (Entry::View(view.to_string()), at as u16)
                }
            };
            out.push(entry);
        }
        Self { entries: out, labels }
    }

    /// The text of an `applied` value ("de_facto", "IN").
    pub fn label(&self, applied: u16) -> &str {
        &self.labels[applied as usize]
    }

    pub fn labels(&self) -> &[String] {
        &self.labels
    }
}

/// The worldviews layer's disputed areas.
pub struct Areas {
    pub layer: LayerId,
    pub names: Vec<String>,
    /// per view (lower case, sorted): per area the unit's countries row, -1 for none
    pub assign: BTreeMap<String, Vec<i64>>,
    /// per area, the countries row holding it (-1: none)
    pub holder: Vec<i64>,
    pub claimants: Vec<Vec<String>>,
    /// per area, {view: claimant code}: "de_facto" first, then the views that differ
    pub views: Vec<Vec<(String, String)>>,
    pub flagged: Vec<bool>,
}

/// The countries layer's views, and the disputed areas.
pub struct Worldviews {
    pub n: usize,
    pub names: Vec<String>,
    pub sovereign: Vec<String>,
    pub iso2: Vec<String>,
    pub row_of_adm0: BTreeMap<String, i64>,
    pub de_facto_row: Vec<i64>,
    /// how each row is written as a claimant: ISO alpha-2 where it has one, else its unit code
    pub code: Vec<String>,
    pub holders: BTreeSet<i64>,
    /// the row owning each ISO alpha-2 code ("iso:AU", not "ne:CSI" which shares it)
    pub row_of_iso2: BTreeMap<String, i64>,
    pub iso3_to_iso2: BTreeMap<String, String>,
    /// per view column (lower case, sorted), the unit rows, de facto mapped
    pub assign: BTreeMap<String, Vec<i64>>,
    pub claimant_rows: Vec<Vec<i64>>,
    pub polygon_disputed: Vec<bool>,
    /// per view, `assign` with the curated view units applied
    pub resolving: BTreeMap<String, Vec<i64>>,
    pub areas: Option<Areas>,
    /// the views the pack has (lower case, sorted)
    pub available: Vec<String>,
    view_units: Vec<(String, Vec<(String, String)>)>,
    view_admin1: Vec<(String, Vec<(String, String)>)>,
    view_area_names: Vec<(String, Vec<(String, String)>)>,
}

fn strings<C: Container>(cat: &Catalog<C>, id: LayerId, field: &str) -> Result<Vec<String>, Error> {
    Ok(cat.strs_or_empty(id, field)?.iter().map(String::from).collect())
}

fn view_fields<C: Container>(cat: &Catalog<C>, id: LayerId) -> Result<Vec<String>, Error> {
    let layer = cat.layer(id)?;
    let mut views: Vec<String> = layer
        .meta()
        .fields
        .iter()
        .filter_map(|f| f.name.strip_prefix(VIEW_COLUMN_PREFIX).map(String::from))
        .collect();
    views.sort();
    Ok(views)
}

impl Worldviews {
    pub fn new<C: Container>(
        cat: &Catalog<C>,
        countries: LayerId,
        areas: Option<LayerId>,
        curated: &Curated,
    ) -> Result<Self, Error> {
        let n = cat.count(countries);
        let ids = strings(cat, countries, "id")?;
        let adm0 = strings(cat, countries, "adm0_a3")?;
        let iso2 = strings(cat, countries, "iso2")?;
        let iso3 = strings(cat, countries, "iso3")?;
        let mut row_of_adm0 = BTreeMap::new();
        for (i, c) in adm0.iter().enumerate() {
            if !c.is_empty() {
                row_of_adm0.insert(c.clone(), i as i64);
            }
        }
        let mut de_facto_row: Vec<i64> = (0..n as i64).collect();
        for (unit, holder) in &curated.de_facto_units {
            if let (Some(&u), Some(&h)) = (row_of_adm0.get(unit), row_of_adm0.get(holder)) {
                de_facto_row[u as usize] = h;
            }
        }
        let own: Vec<String> = (0..n)
            .map(|i| {
                if !iso2[i].is_empty() {
                    iso2[i].clone()
                } else if !adm0[i].is_empty() {
                    adm0[i].clone()
                } else {
                    ids[i].split_once(':').map_or("", |(_, b)| b).to_string()
                }
            })
            .collect();
        let code: Vec<String> = de_facto_row.iter().map(|&r| own[r as usize].clone()).collect();
        let holders = curated
            .unflagged_holders
            .iter()
            .filter_map(|u| row_of_adm0.get(u).copied())
            .collect();
        let mut row_of_iso2 = BTreeMap::new();
        for (i, c) in iso2.iter().enumerate() {
            if !c.is_empty() && (!row_of_iso2.contains_key(c) || ids[i] == format!("iso:{c}")) {
                row_of_iso2.insert(c.clone(), i as i64);
            }
        }
        let mut iso3_to_iso2 = BTreeMap::new();
        for (c3, c2) in iso3.iter().zip(&iso2) {
            if !c3.is_empty() && !c2.is_empty() {
                iso3_to_iso2.insert(c3.to_uppercase(), c2.to_uppercase());
            }
        }
        let mut wv = Self {
            n,
            names: strings(cat, countries, "name")?,
            sovereign: strings(cat, countries, "sovereign")?,
            iso2,
            row_of_adm0,
            de_facto_row,
            code,
            holders,
            row_of_iso2,
            iso3_to_iso2,
            assign: BTreeMap::new(),
            claimant_rows: Vec::new(),
            polygon_disputed: Vec::new(),
            resolving: BTreeMap::new(),
            areas: None,
            available: Vec::new(),
            view_units: curated.view_units.clone(),
            view_admin1: curated.view_admin1.clone(),
            view_area_names: curated.view_area_names.clone(),
        };
        for v in view_fields(cat, countries)? {
            let values = strings(cat, countries, &format!("{VIEW_COLUMN_PREFIX}{v}"))?;
            let rows = wv.units(&values);
            wv.assign.insert(v, rows);
        }
        for j in 0..n {
            let mut rows: BTreeSet<i64> = BTreeSet::from([wv.de_facto_row[j]]);
            rows.extend(wv.assign.values().map(|a| a[j]).filter(|&r| r >= 0));
            let mut rows: Vec<i64> = rows.into_iter().collect();
            rows.sort_by(|a, b| wv.code[*a as usize].cmp(&wv.code[*b as usize]).then(a.cmp(b)));
            wv.polygon_disputed.push(rows.len() > 1);
            wv.claimant_rows.push(rows);
        }
        wv.resolving = wv
            .assign
            .iter()
            .map(|(v, rows)| (v.clone(), wv.merged(v, rows)))
            .collect();
        if let Some(id) = areas.filter(|&a| cat.count(a) > 0) {
            wv.areas = Some(wv.read_areas(cat, id)?);
        }
        let mut available: BTreeSet<String> = wv.assign.keys().cloned().collect();
        if let Some(a) = &wv.areas {
            available.extend(a.assign.keys().cloned());
        }
        wv.available = available.into_iter().collect();
        Ok(wv)
    }

    /// Rows of the units a view column names ("-99" or no such unit: -1), de facto mapped.
    pub fn units<S: AsRef<str>>(&self, values: &[S]) -> Vec<i64> {
        values
            .iter()
            .map(|v| {
                let v = v.as_ref();
                if v.is_empty() || v == NO_VIEW {
                    return -1;
                }
                self.row_of_adm0
                    .get(v)
                    .map_or(-1, |&r| self.de_facto_row[r as usize])
            })
            .collect()
    }

    /// A view's rows with the curated view units applied (CN: Hong Kong -> China).
    pub fn merged(&self, view: &str, rows: &[i64]) -> Vec<i64> {
        let mut out = rows.to_vec();
        if let Some(units) = table(&self.view_units, &view.to_uppercase()) {
            for (unit, into) in units {
                if let (Some(&u), Some(&i)) = (self.row_of_adm0.get(unit), self.row_of_adm0.get(into)) {
                    for r in &mut out {
                        if *r == u {
                            *r = i;
                        }
                    }
                }
            }
        }
        out
    }

    fn read_areas<C: Container>(&self, cat: &Catalog<C>, id: LayerId) -> Result<Areas, Error> {
        let names = strings(cat, id, "name")?;
        let mut raw = BTreeMap::new();
        for v in view_fields(cat, id)? {
            let values = strings(cat, id, &format!("{VIEW_COLUMN_PREFIX}{v}"))?;
            raw.insert(v, self.units(&values));
        }
        let assign = raw.iter().map(|(v, r)| (v.clone(), self.merged(v, r))).collect();
        let mut holder = self.units(&strings(cat, id, "adm0_a3")?);
        let (mut claimants, mut views) = (Vec::new(), Vec::new());
        for k in 0..cat.count(id) {
            if holder[k] < 0 {
                // a unit with no country polygon (Abkhazia): the unit most views name, the first
                // named on a tie
                let mut votes: Vec<(i64, usize)> = Vec::new();
                for r in raw.values().map(|r| r[k]).filter(|&r| r >= 0) {
                    match votes.iter_mut().find(|(row, _)| *row == r) {
                        Some((_, n)) => *n += 1,
                        None => votes.push((r, 1)),
                    }
                }
                let best = votes.iter().map(|v| v.1).max();
                holder[k] = votes.iter().find(|v| Some(v.1) == best).map_or(-1, |v| v.0);
            }
            let own = holder[k];
            let mut rows: BTreeSet<i64> = BTreeSet::from([own]);
            rows.extend(raw.values().map(|r| r[k]).filter(|&r| r >= 0));
            let codes: BTreeSet<&str> = rows
                .iter()
                .filter(|&&r| r >= 0)
                .map(|&r| self.code[r as usize].as_str())
                .collect();
            claimants.push(codes.into_iter().map(String::from).collect::<Vec<_>>());
            let mut by_view: Vec<(String, String)> = Vec::new();
            if own >= 0 {
                by_view.push((DE_FACTO.to_string(), self.code[own as usize].clone()));
            }
            for (v, r) in &raw {
                if r[k] >= 0 && r[k] != own {
                    set(&mut by_view, v.to_uppercase(), self.code[r[k] as usize].clone());
                }
            }
            views.push(by_view);
        }
        let flagged = claimants
            .iter()
            .zip(&holder)
            .map(|(c, h)| c.len() > 1 && !self.holders.contains(h))
            .collect();
        Ok(Areas {
            layer: id,
            names,
            assign,
            holder,
            claimants,
            views,
            flagged,
        })
    }

    /// Per country polygon as a whole: the row it is reported as under `order` (-1 for none).
    /// For points far offshore, which are in no disputed area.
    pub fn resolve(&self, order: &Order) -> Vec<i64> {
        let mut rows = self.de_facto_row.clone();
        for (j, row) in rows.iter_mut().enumerate() {
            for (entry, _) in &order.entries {
                match entry {
                    Entry::DeFacto => break,
                    Entry::Disputed => {
                        if self.areas.is_none() && self.polygon_disputed[j] {
                            *row = -1;
                            break;
                        }
                    }
                    Entry::View(v) => {
                        if let Some(c) = self.resolving.get(&v.to_lowercase()).filter(|c| c[j] >= 0) {
                            *row = c[j];
                            break;
                        }
                    }
                }
            }
        }
        rows
    }

    /// Per point (country polygon `cidx`, disputed area or -1): the row reported (-1 for none)
    /// and the order entry that decided (an [`Order`] label index).
    pub fn answer(&self, order: &Order, cidx: &[i64], area: &[i64]) -> (Vec<i64>, Vec<u16>) {
        let n = cidx.len();
        let (mut rows, mut applied) = (vec![-1i64; n], vec![APPLIED_DE_FACTO; n]);
        let mut todo: Vec<bool> = cidx.iter().map(|&c| c >= 0).collect();
        for (entry, label) in &order.entries {
            if *entry == Entry::DeFacto || !todo.iter().any(|&t| t) {
                break;
            }
            match entry {
                Entry::DeFacto => unreachable!(),
                Entry::Disputed => {
                    for i in 0..n {
                        if todo[i] && self.flagged(cidx[i], area[i]) {
                            applied[i] = *label;
                            todo[i] = false;
                        }
                    }
                }
                Entry::View(v) => {
                    let low = v.to_lowercase();
                    let by_area = self.areas.as_ref().and_then(|a| a.assign.get(&low));
                    let column = self.resolving.get(&low);
                    for i in 0..n {
                        if !todo[i] {
                            continue;
                        }
                        let mut value = match by_area {
                            Some(a) if area[i] >= 0 => a[area[i] as usize],
                            _ => -1,
                        };
                        if value < 0 {
                            if let Some(c) = column {
                                value = c[cidx[i].max(0) as usize];
                            }
                        }
                        if value >= 0 {
                            rows[i] = value;
                            applied[i] = *label;
                            todo[i] = false;
                        }
                    }
                }
            }
        }
        for i in 0..n {
            if todo[i] {
                rows[i] = self.de_facto_row[cidx[i].max(0) as usize];
            }
        }
        (rows, applied)
    }

    /// Whether a point is in a disputed area (or, without the worldviews layer, a disputed
    /// polygon).
    pub fn flagged(&self, cidx: i64, area: i64) -> bool {
        match &self.areas {
            None => cidx >= 0 && self.polygon_disputed[cidx as usize],
            Some(a) => cidx >= 0 && area >= 0 && a.flagged[area as usize],
        }
    }

    /// (name, claimant codes, administered_by, views) for a point in polygon `ci` and disputed
    /// area `area` (-1 for none) under entry `applied`, or None when it isn't flagged.
    pub fn dispute(&self, ci: i64, area: i64, applied: &str) -> Option<Dispute> {
        let ci = ci as usize;
        if let Some(a) = &self.areas {
            if area < 0 || !a.flagged[area as usize] {
                return None;
            }
            let k = area as usize;
            let base = &a.names[k];
            let name = table(&self.view_area_names, applied)
                .and_then(|t| lookup(t, base))
                .unwrap_or(base)
                .to_string();
            let holder = a.holder[k];
            let by = if holder >= 0 {
                self.code[holder as usize].clone()
            } else {
                self.code[ci].clone()
            };
            let mut claimants: BTreeSet<String> = a.claimants[k].iter().cloned().collect();
            claimants.insert(by.clone());
            let mut views = vec![(DE_FACTO.to_string(), by.clone())];
            for (v, c) in &a.views[k] {
                set(&mut views, v.clone(), c.clone());
            }
            return Some(Dispute {
                name,
                claimants,
                administered_by: by,
                views,
            });
        }
        if !self.polygon_disputed[ci] {
            return None;
        }
        Some(Dispute {
            name: self.names[ci].clone(),
            claimants: self.claimant_rows[ci]
                .iter()
                .map(|&r| self.code[r as usize].clone())
                .collect(),
            administered_by: self.code[ci].clone(),
            views: self.views(ci),
        })
    }

    /// {view: claimant code} for polygon j: "de_facto" plus every view that differs from it.
    pub fn views(&self, j: usize) -> Vec<(String, String)> {
        let mut out = vec![(DE_FACTO.to_string(), self.code[j].clone())];
        for (view, column) in &self.assign {
            if column[j] >= 0 && column[j] != self.de_facto_row[j] {
                set(
                    &mut out,
                    view.to_uppercase(),
                    self.code[column[j] as usize].clone(),
                );
            }
        }
        out
    }

    /// Per disputed area, the admin1 row the curated table gives it under entry `applied`, or -1;
    /// None when that entry has no table.
    pub fn admin1_rows(&self, applied: &str, row_of_id: &BTreeMap<String, i64>) -> Option<Vec<i64>> {
        let t = table(&self.view_admin1, applied).filter(|t| !t.is_empty())?;
        let areas = self.areas.as_ref()?;
        Some(
            areas
                .names
                .iter()
                .map(|name| {
                    lookup(t, name)
                        .and_then(|id| row_of_id.get(id).copied())
                        .unwrap_or(-1)
                })
                .collect(),
        )
    }

    /// Per admin1 feature, the country row its ISO 3166-2 id prefix names when that country has
    /// another sovereign than the unit Natural Earth places the feature in (Crimea: "iso:UA-43"
    /// in the RUS unit), else -1.
    pub fn foreign_rows(&self, ids: &[String], adm0: Option<&[String]>) -> Vec<i64> {
        let mut out = vec![-1; ids.len()];
        let Some(adm0) = adm0 else { return out };
        for (f, (fid, a3)) in ids.iter().zip(adm0).enumerate() {
            let Some(rest) = fid.strip_prefix("iso:") else {
                continue;
            };
            let prefix = rest.split_once('-').map_or(rest, |(p, _)| p);
            let home = self.row_of_adm0.get(a3).copied().unwrap_or(-1);
            let other = self.row_of_iso2.get(prefix).copied().unwrap_or(-1);
            if home < 0 || other < 0 || self.iso2[home as usize] == prefix {
                continue;
            }
            let (hs, os) = (&self.sovereign[home as usize], &self.sovereign[other as usize]);
            if hs.is_empty() || hs != os {
                out[f] = other;
            }
        }
        out
    }
}

/// What a point's `Disputed` says (before the admin1 of another sovereign adds its country).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Dispute {
    pub name: String,
    pub claimants: BTreeSet<String>,
    pub administered_by: String,
    pub views: Vec<(String, String)>,
}

/// Set `key` in an ordered list of pairs: replace its value in place, or append it.
fn set(list: &mut Vec<(String, String)>, key: String, value: String) {
    match list.iter_mut().find(|(k, _)| *k == key) {
        Some(entry) => entry.1 = value,
        None => list.push((key, value)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_order_labels_each_entry() {
        let order = Order::new(&["IN", "disputed", "de_facto", "IN"]);
        let applied: Vec<&str> = order.entries.iter().map(|(_, l)| order.label(*l)).collect();
        assert_eq!(applied, ["IN", "disputed", "de_facto", "IN"]);
        assert_eq!(order.entries[0].0, Entry::View("IN".into()));
        assert_eq!(order.label(APPLIED_DE_FACTO), DE_FACTO);
    }

    #[test]
    fn set_replaces_in_place_or_appends() {
        let mut list = vec![("de_facto".to_string(), "XB".to_string())];
        set(&mut list, "XA".into(), "XA".into());
        set(&mut list, "de_facto".into(), "XC".into());
        assert_eq!(
            list,
            [("de_facto".into(), "XC".into()), ("XA".into(), "XA".into())]
        );
    }

    #[test]
    fn the_default_tables_are_placewises() {
        let c = Curated::default();
        assert_eq!(c.de_facto_units, [("KAS".to_string(), "IND".to_string())]);
        assert_eq!(table(&c.view_admin1, "IN").map(<[_]>::len), Some(5));
    }
}
