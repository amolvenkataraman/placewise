//! Worldviews: which country, admin-1 and names each point is reported with, under an ordered
//! list of views (placewise.engine._worldview, docs/worldviews.md).
//!
//! What each view answers comes from the worldview tables ([`ViewTables`]): the world pack's
//! own, or the copy compiled into the crate for packs without them. They hold, per feature
//! (a countries row, one of Natural Earth's disputed areas in the world pack's `worldviews`
//! layer, an admin-1 row) and per view, the country, the admin-1, whether the admin-1 polygon
//! becomes the admin-2, whether the feature is flagged disputed and who claims it, each entry
//! naming the decision that governs it. A feature without entries is itself in every view.
//!
//! An order such as ("IN", "de_facto") is read left to right per point: "de_facto" the de facto
//! answer; "disputed" no country inside a disputed area; a view code what that view answers (a
//! view the tables don't know is skipped). Per point, the finest feature with entries decides:
//! the admin-1 under it (Kinmen, Crimea's oblasts), else its disputed area, else its countries
//! row.

use std::collections::{BTreeMap, BTreeSet};

use placewise_pack::{Container, Error, fid};

use crate::catalog::{Catalog, LayerId};
use crate::consts::{DE_FACTO, DISPUTED};
use crate::viewtables::{Feature, Said, ViewTables};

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

/// A worldview order's entries as [`Order::new`] takes them: "de_facto" and "disputed" as they
/// are, view codes upper case, ISO alpha-3 codes ("ind") as the alpha-2 their view is named by.
/// `views`: the packs' (None: without any, every other code is only upper-cased).
pub fn order_entries<S: AsRef<str>>(views: Option<&Worldviews>, order: &[S]) -> Result<Vec<String>, String> {
    if order.is_empty() {
        return Err("a worldview order needs at least one entry".into());
    }
    let entry = |e: &S| {
        let text = e.as_ref().trim();
        let (low, upper) = (text.to_lowercase(), text.to_uppercase());
        if low == DE_FACTO || low == DISPUTED {
            return low;
        }
        let alpha2 = views
            .filter(|w| !w.available.contains(&low))
            .and_then(|w| w.iso3_to_iso2.get(&upper));
        alpha2.cloned().unwrap_or(upper)
    };
    Ok(order.iter().map(entry).collect())
}

/// The worldviews layer's disputed areas.
pub struct Areas {
    pub layer: LayerId,
    pub names: Vec<String>,
    /// per area, its id's fid (`ne:<NE_ID>`)
    pub fids: Vec<u64>,
    /// per view (lower case, sorted): per area the countries row it answers, -1 for none
    pub assign: BTreeMap<String, Vec<i64>>,
    /// per area, the countries row holding it de facto (-1: none)
    pub holder: Vec<i64>,
    /// per area, the countries feature Natural Earth draws it in (-1: none), which a point at sea
    /// in the area takes before the area's entries decide
    pub ne_country: Vec<i64>,
    pub claimants: Vec<Vec<String>>,
    /// per area, {view: claimant code}: "de_facto" first, then the views that differ
    pub views: Vec<Vec<(String, String)>>,
    pub flagged: Vec<bool>,
    /// per area, its entries in the tables
    pub features: Vec<Option<Feature>>,
}

/// What a point's worldview answer rests on: the admin-1 row, disputed area and countries row
/// whose entries decide (the first that has any, in that order).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Decider {
    Admin1(usize),
    Area(usize),
    Country(usize),
}

/// The countries layer's views, and the disputed areas.
pub struct Worldviews {
    pub n: usize,
    pub names: Vec<String>,
    pub sovereign: Vec<String>,
    pub iso2: Vec<String>,
    pub row_of_adm0: BTreeMap<String, i64>,
    /// per countries row, the row it answers de facto (-1: none, a unit nobody holds)
    pub de_facto_row: Vec<i64>,
    /// how each row is written as a claimant: ISO alpha-2 where it has one, else its unit code
    /// ("" for a unit nobody holds)
    pub code: Vec<String>,
    /// the row owning each ISO alpha-2 code ("iso:AU", not "ne:CSI" which shares it)
    pub row_of_iso2: BTreeMap<String, i64>,
    pub iso3_to_iso2: BTreeMap<String, String>,
    /// per view (lower case, sorted), the row each countries row answers
    pub assign: BTreeMap<String, Vec<i64>>,
    pub claimant_rows: Vec<Vec<i64>>,
    pub polygon_disputed: Vec<bool>,
    /// per view, the row each countries row answers (as `assign`)
    pub resolving: BTreeMap<String, Vec<i64>>,
    pub areas: Option<Areas>,
    /// the views the tables answer under (lower case, sorted)
    pub available: Vec<String>,
    pub tables: ViewTables,
    /// countries rows by their id's fid
    pub row_of_fid: BTreeMap<u64, i64>,
    /// per countries row, its entries in the tables
    pub units: Vec<Option<Feature>>,
    /// per countries row, its id's fid
    pub fids: Vec<u64>,
}

fn strings<C: Container>(cat: &Catalog<C>, id: LayerId, field: &str) -> Result<Vec<String>, Error> {
    Ok(cat.strs_or_empty(id, field)?.iter().map(String::from).collect())
}

impl Worldviews {
    pub fn new<C: Container>(
        cat: &Catalog<C>,
        countries: LayerId,
        areas: Option<LayerId>,
        tables: ViewTables,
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
        let fids: Vec<u64> = ids.iter().map(|i| fid(i)).collect();
        let row_of_fid: BTreeMap<u64, i64> = fids.iter().enumerate().map(|(i, &f)| (f, i as i64)).collect();
        let row = |f: u64| -> i64 {
            if f == 0 {
                -1
            } else {
                row_of_fid.get(&f).copied().unwrap_or(-1)
            }
        };
        let units: Vec<Option<Feature>> = fids.iter().map(|&f| tables.feature(f)).collect();
        let de_facto_row: Vec<i64> = (0..n)
            .map(
                |j| match units[j].as_ref().and_then(|u| u.de_facto).and_then(|s| s.country) {
                    Some(f) => row(f),
                    None => j as i64,
                },
            )
            .collect();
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
        let code: Vec<String> = de_facto_row
            .iter()
            .map(|&r| {
                if r >= 0 {
                    own[r as usize].clone()
                } else {
                    String::new()
                }
            })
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
        let mut assign = BTreeMap::new();
        for v in tables.view_codes() {
            let vi = tables.view(&v);
            let rows: Vec<i64> = (0..n)
                .map(
                    |j| match units[j].as_ref().filter(|u| vi.is_some_and(|x| u.has_view(x))) {
                        Some(u) => u.under(vi).and_then(|s| s.country).map_or(de_facto_row[j], row),
                        None => de_facto_row[j],
                    },
                )
                .collect();
            assign.insert(v.to_lowercase(), rows);
        }
        let mut wv = Self {
            n,
            names: strings(cat, countries, "name")?,
            sovereign: strings(cat, countries, "sovereign")?,
            iso2,
            row_of_adm0,
            de_facto_row,
            code,
            row_of_iso2,
            iso3_to_iso2,
            resolving: assign.clone(),
            available: assign.keys().cloned().collect(),
            assign,
            claimant_rows: Vec::new(),
            polygon_disputed: Vec::new(),
            areas: None,
            tables,
            row_of_fid,
            units,
            fids,
        };
        for j in 0..n {
            let mut rows: BTreeSet<i64> = BTreeSet::new();
            if wv.de_facto_row[j] >= 0 {
                rows.insert(wv.de_facto_row[j]);
            }
            let others: BTreeSet<i64> = wv.assign.values().map(|a| a[j]).filter(|&r| r >= 0).collect();
            let flagged = match wv.units[j].as_ref().and_then(|u| u.disputed) {
                Some((f, _)) => f,
                None => others.iter().any(|r| !rows.contains(r)) || others.len() > 1,
            };
            // the countries the views give a pseudo-unit count as its own (GeoNames files Northern
            // Cyprus's cities under CY); a country with its own code keeps only it (Hong Kong's
            // cities are HK's, Shenzhen across the border is not, whatever the CN view says); with
            // Natural Earth's columns, every view's country, as before
            if wv.tables.columns || wv.units[j].is_none() || !ids[j].starts_with("iso:") {
                rows.extend(others);
            }
            let mut rows: Vec<i64> = rows.into_iter().collect();
            rows.sort_by(|a, b| wv.code[*a as usize].cmp(&wv.code[*b as usize]).then(a.cmp(b)));
            wv.polygon_disputed.push(flagged);
            wv.claimant_rows.push(rows);
        }
        if let Some(id) = areas.filter(|&a| cat.count(a) > 0) {
            wv.areas = Some(wv.read_areas(cat, id)?);
        }
        Ok(wv)
    }

    /// The countries row a table target names (-1: none, or no such row).
    pub fn row(&self, target: u64) -> i64 {
        if target == 0 {
            return -1;
        }
        self.row_of_fid.get(&target).copied().unwrap_or(-1)
    }

    /// The claimant code of a countries row ("" for -1).
    fn code_of(&self, row: i64) -> &str {
        if row >= 0 { &self.code[row as usize] } else { "" }
    }

    fn read_areas<C: Container>(&self, cat: &Catalog<C>, id: LayerId) -> Result<Areas, Error> {
        let names = strings(cat, id, "name")?;
        let ids = strings(cat, id, "id")?;
        let fids: Vec<u64> = ids.iter().map(|i| fid(i)).collect();
        let features: Vec<Option<Feature>> = fids.iter().map(|&f| self.tables.feature(f)).collect();
        let ne_country: Vec<i64> = strings(cat, id, "adm0_a3")?
            .iter()
            .map(|v| self.row_of_adm0.get(v).copied().unwrap_or(-1))
            .collect();
        let ne_holder: Vec<i64> = ne_country
            .iter()
            .map(|&r| if r >= 0 { self.de_facto_row[r as usize] } else { -1 })
            .collect();
        let holder: Vec<i64> = (0..ids.len())
            .map(|k| {
                match features[k]
                    .as_ref()
                    .and_then(|f| f.de_facto)
                    .and_then(|s| s.country)
                {
                    Some(t) => self.row(t),
                    None => ne_holder[k],
                }
            })
            .collect();
        let mut assign = BTreeMap::new();
        for v in self.tables.view_codes() {
            let vi = self.tables.view(&v);
            let rows: Vec<i64> = (0..ids.len())
                .map(|k| match features[k].as_ref() {
                    Some(f) => f
                        .under(vi)
                        .and_then(|s| s.country)
                        .map_or(holder[k], |t| self.row(t)),
                    None => holder[k],
                })
                .collect();
            assign.insert(v.to_lowercase(), rows);
        }
        let (mut claimants, mut views, mut flagged) = (Vec::new(), Vec::new(), Vec::new());
        for k in 0..ids.len() {
            let own = holder[k];
            let mut codes: BTreeSet<String> = BTreeSet::new();
            if let Some(f) = &features[k] {
                codes.extend(
                    f.claimants
                        .iter()
                        .map(|&t| self.code_of(self.row(t)).to_string())
                        .filter(|c| !c.is_empty()),
                );
            }
            codes.extend(
                std::iter::once(own)
                    .chain(assign.values().map(|r: &Vec<i64>| r[k]))
                    .filter(|&r| r >= 0)
                    .map(|r| self.code[r as usize].clone()),
            );
            codes.remove("");
            claimants.push(codes.into_iter().collect::<Vec<_>>());
            let mut by_view: Vec<(String, String)> = Vec::new();
            if own >= 0 {
                by_view.push((DE_FACTO.to_string(), self.code[own as usize].clone()));
            }
            for (v, r) in &assign {
                if r[k] >= 0 && r[k] != own {
                    set(&mut by_view, v.to_uppercase(), self.code[r[k] as usize].clone());
                }
            }
            views.push(by_view);
            // every disputed area is flagged unless its entry says otherwise
            flagged.push(
                features[k]
                    .as_ref()
                    .and_then(|f| f.disputed)
                    .is_none_or(|(d, _)| d),
            );
        }
        Ok(Areas {
            layer: id,
            names,
            fids,
            assign,
            holder,
            ne_country,
            claimants,
            views,
            flagged,
            features,
        })
    }

    /// The feature deciding a point's answer: its admin-1's entries (`sub`: that admin-1 row, when
    /// the tables have entries about it), else its disputed area's, else its countries row's.
    pub fn decider(&self, cidx: i64, area: i64, sub: Option<usize>) -> Option<Decider> {
        if let Some(s) = sub {
            return Some(Decider::Admin1(s));
        }
        if area >= 0 {
            if let Some(a) = &self.areas {
                if a.features[area as usize].is_some() {
                    return Some(Decider::Area(area as usize));
                }
            }
        }
        if cidx >= 0 && self.units[cidx as usize].is_some() {
            return Some(Decider::Country(cidx as usize));
        }
        None
    }

    /// The deciding feature's entries (`subs`: the admin-1 rows' entries).
    pub fn feature<'a>(&'a self, d: Decider, subs: &'a BTreeMap<usize, Feature>) -> Option<&'a Feature> {
        match d {
            Decider::Admin1(r) => subs.get(&r),
            Decider::Area(k) => self.areas.as_ref()?.features[k].as_ref(),
            Decider::Country(j) => self.units[j].as_ref(),
        }
    }

    /// What the deciding feature answers under order entry `label` ("de_facto", "CN"), or None.
    pub fn said<'a>(&'a self, f: &'a Feature, label: &str) -> Option<&'a Said> {
        let view = if label == DE_FACTO || label == DISPUTED {
            None
        } else {
            Some(self.tables.view(label)?)
        };
        f.under(view)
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

    /// Per point (country polygon `cidx`, disputed area or -1, the admin-1 row whose entries
    /// decide or None): the row reported (-1 for none) and the order entry that decided (an
    /// [`Order`] label index).
    pub fn answer(
        &self,
        order: &Order,
        cidx: &[i64],
        area: &[i64],
        subs: &[Option<(usize, &Feature)>],
    ) -> (Vec<i64>, Vec<u16>) {
        let n = cidx.len();
        let (mut rows, mut applied) = (vec![-1i64; n], vec![APPLIED_DE_FACTO; n]);
        let mut todo: Vec<bool> = cidx.iter().map(|&c| c >= 0).collect();
        let sub = |i: usize| subs.get(i).copied().flatten();
        for (entry, label) in &order.entries {
            if *entry == Entry::DeFacto || !todo.iter().any(|&t| t) {
                break;
            }
            match entry {
                Entry::DeFacto => unreachable!(),
                Entry::Disputed => {
                    for i in 0..n {
                        if todo[i] && self.flagged(cidx[i], area[i], sub(i).map(|s| s.1)) {
                            applied[i] = *label;
                            todo[i] = false;
                        }
                    }
                }
                Entry::View(v) => {
                    let Some(vi) = self.tables.view(v) else {
                        continue;
                    };
                    let low = v.to_lowercase();
                    let by_area = self.areas.as_ref().and_then(|a| a.assign.get(&low));
                    let column = self.resolving.get(&low);
                    for i in 0..n {
                        if !todo[i] {
                            continue;
                        }
                        let mut value = -1;
                        if let Some((_, f)) = sub(i) {
                            value = f
                                .under(Some(vi))
                                .and_then(|s| s.country)
                                .map_or(-1, |t| self.row(t));
                        } else if let (Some(a), true) = (by_area, self.has_entries(area[i])) {
                            value = a[area[i] as usize];
                        } else if let Some(c) = column {
                            value = c[cidx[i].max(0) as usize];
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
                rows[i] = self.de_facto(cidx[i], area[i], sub(i).map(|s| s.1));
            }
        }
        (rows, applied)
    }

    /// Whether disputed area `area` (-1: none) has entries in the tables.
    fn has_entries(&self, area: i64) -> bool {
        area >= 0
            && self
                .areas
                .as_ref()
                .is_some_and(|a| a.features[area as usize].is_some())
    }

    /// The countries row a point answers de facto, where the view `label` reports its whole unit as
    /// part of another country, `view`, and the point isn't in an area or admin-1 another country
    /// holds; else -1.
    pub fn merged(&self, cidx: i64, area: i64, sub: Option<&Feature>, view: i64, label: &str) -> i64 {
        let Ok(c) = usize::try_from(cidx) else {
            return -1;
        };
        let home = self.de_facto_row[c];
        let whole = (self.assign.get(&label.to_lowercase())).is_some_and(|rows| rows[c] == view);
        if whole && view >= 0 && home >= 0 && view != home && self.de_facto(cidx, area, sub) == home {
            home
        } else {
            -1
        }
    }

    /// The row a point answers de facto: its admin-1's entries, else its area's holder, else
    /// its polygon's de facto row.
    pub fn de_facto(&self, cidx: i64, area: i64, sub: Option<&Feature>) -> i64 {
        if cidx < 0 {
            return -1;
        }
        if let Some(c) = sub.and_then(|f| f.de_facto).and_then(|s| s.country) {
            return self.row(c);
        }
        if let (Some(a), true) = (&self.areas, area >= 0) {
            if a.features[area as usize].is_some() {
                return a.holder[area as usize];
            }
        }
        self.de_facto_row[cidx as usize]
    }

    /// Whether a point is flagged disputed: its admin-1's entries say so, else it is in a
    /// flagged disputed area (without the worldviews layer, a disputed polygon).
    pub fn flagged(&self, cidx: i64, area: i64, sub: Option<&Feature>) -> bool {
        if cidx < 0 {
            return false;
        }
        if let Some((d, _)) = sub.and_then(|f| f.disputed) {
            return d;
        }
        match &self.areas {
            None => self.polygon_disputed[cidx as usize],
            Some(a) => area >= 0 && a.flagged[area as usize],
        }
    }

    /// What a point's `Disputed` says, for a point in polygon `ci`, disputed area `area` (-1 for
    /// none) and admin-1 entries `sub` (with `sub_name`, that admin-1's name), under entry
    /// `applied`; None when it isn't flagged.
    pub fn dispute(
        &self,
        ci: i64,
        area: i64,
        sub: Option<&Feature>,
        sub_name: impl FnOnce() -> String,
        applied: &str,
    ) -> Option<Dispute> {
        if ci < 0 {
            return None;
        }
        let ci = ci as usize;
        let view = self.tables.view(applied);
        if let Some(f) = sub.filter(|f| f.disputed.is_some_and(|(d, _)| d)) {
            let holder = f
                .de_facto
                .and_then(|s| s.country)
                .map_or(self.de_facto_row[ci], |t| self.row(t));
            let by = self.code_of(holder).to_string();
            let mut claimants: BTreeSet<String> = f
                .claimants
                .iter()
                .map(|&t| self.code_of(self.row(t)).to_string())
                .collect();
            let mut views: Vec<(String, String)> = Vec::new();
            if !by.is_empty() {
                views.push((DE_FACTO.to_string(), by.clone()));
            }
            for (v, s) in &f.views {
                let r = s.country.map_or(-1, |t| self.row(t));
                if r >= 0 && r != holder {
                    set(
                        &mut views,
                        self.tables.views[*v as usize].clone(),
                        self.code[r as usize].clone(),
                    );
                }
            }
            claimants.extend(views.iter().map(|(_, c)| c.clone()));
            claimants.remove("");
            let name = sub_name();
            return Some(Dispute {
                names: vec![(DE_FACTO.to_string(), name.clone())],
                languages: Vec::new(),
                name,
                claimants,
                administered_by: by,
                views,
                decision: self.tables.traced(f.disputed.map_or(f.decision, |d| d.1)),
            });
        }
        if let Some(a) = &self.areas {
            if area < 0 || !a.flagged[area as usize] {
                return None;
            }
            let k = area as usize;
            let key = a.fids[k];
            let base = &a.names[k];
            let at = self.tables.name_index(key, view);
            let name = at
                .map(|i| self.tables.names[i].text.as_str())
                .map_or(base.as_str(), |n| n)
                .to_string();
            // the view's name in its other languages ("藏南" under CN), for the query's languages
            let languages: Vec<(String, String)> = at
                .map(|i| self.tables.names_in_languages(i))
                .unwrap_or_default()
                .into_iter()
                .filter(|(t, _)| *t != crate::viewtables::EN)
                .map(|(t, s)| (t.to_string(), s.to_string()))
                .collect();
            let mut names: Vec<(String, String)> = Vec::new();
            for n in self
                .tables
                .names_of(key)
                .iter()
                .filter(|n| n.tag == crate::viewtables::EN)
            {
                set(
                    &mut names,
                    self.tables.views[n.view as usize].clone(),
                    n.text.clone(),
                );
            }
            if !names.iter().any(|(v, _)| v == DE_FACTO) {
                names.insert(0, (DE_FACTO.to_string(), base.clone()));
            }
            names.sort_by(|x, y| (x.0 != DE_FACTO, &x.0).cmp(&(y.0 != DE_FACTO, &y.0)));
            let holder = a.holder[k];
            let by = if holder >= 0 {
                self.code[holder as usize].clone()
            } else if a.features[k].is_some() {
                String::new()
            } else {
                self.code[ci].clone()
            };
            let mut claimants: BTreeSet<String> = a.claimants[k].iter().cloned().collect();
            claimants.insert(by.clone());
            claimants.remove("");
            let mut views: Vec<(String, String)> = Vec::new();
            if !by.is_empty() {
                views.push((DE_FACTO.to_string(), by.clone()));
            }
            for (v, c) in &a.views[k] {
                set(&mut views, v.clone(), c.clone());
            }
            let decision = a.features[k]
                .as_ref()
                .and_then(|f| self.tables.traced(f.disputed.map_or(f.decision, |d| d.1)));
            return Some(Dispute {
                name,
                languages,
                names,
                claimants,
                administered_by: by,
                views,
                decision,
            });
        }
        if !self.polygon_disputed[ci] {
            return None;
        }
        Some(Dispute {
            name: self.names[ci].clone(),
            languages: Vec::new(),
            names: Vec::new(),
            claimants: self.claimant_rows[ci]
                .iter()
                .map(|&r| self.code[r as usize].clone())
                .collect(),
            administered_by: self.code[ci].clone(),
            views: self.views(ci),
            decision: self.units[ci]
                .as_ref()
                .and_then(|f| self.tables.traced(f.decision)),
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

    /// Per admin1 feature (`ids`, the unit Natural Earth places it in `adm0`, and whether the
    /// tables have entries about it), the country row its ISO 3166-2 id prefix names when the
    /// tables list it and that country has another sovereign than its unit (Crimea: "iso:UA-43"
    /// in the RUS unit), else -1.
    pub fn foreign_rows(&self, ids: &[String], adm0: Option<&[String]>, listed: &[bool]) -> Vec<i64> {
        let mut out = vec![-1; ids.len()];
        let Some(adm0) = adm0 else { return out };
        for (f, (fid, a3)) in ids.iter().zip(adm0).enumerate() {
            if !listed.get(f).copied().unwrap_or(false) {
                continue;
            }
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
    /// the name under the applied view, in English
    pub name: String,
    /// that view's name in other languages, (tag, text): resolved for the query's languages
    pub languages: Vec<(String, String)>,
    /// {view: name}: "de_facto" (the default) first, then every view naming it otherwise
    pub names: Vec<(String, String)>,
    pub claimants: BTreeSet<String>,
    /// "" when nobody holds it
    pub administered_by: String,
    pub views: Vec<(String, String)>,
    /// the decision of placewise-data's register governing it ("0029"), when the tables have it
    pub decision: Option<String>,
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
}
