//! The worldview tables (docs/pack-format.md, "Worldview tables"): per feature and per view what
//! the worldview dataset (placewise-data `datasets/worldviews`) answers, each entry naming the
//! decision of placewise-data's register that governs it.
//!
//! A schema-3 pack carries the tables about its own features (`worldview/assign/*`,
//! `worldview/names/*`, and the manifest's `worldviews`, `worldview_roles`, `decisions`,
//! `worldview_units`). The engine reads them from every pack it opens and joins them on the stable
//! feature id (`fid`). Without a pack carrying them (schema-2 packs), it reads the same tables
//! from the copy compiled into this crate ([`ViewTables::builtin`]), generated from the same
//! dataset by `python -m packbuild.worldviews builtin`. Packs whose countries the built-in tables
//! don't know (synthetic or custom worlds) answer from Natural Earth's per-view columns
//! (`adm0_a3_<view>`) instead ([`ViewTables::from_columns`]), untraced.

use std::collections::BTreeMap;

use placewise_pack::pw::Pw;
use placewise_pack::{Container, ContainerExt, Error};
use serde_json::Value;

use crate::consts::DE_FACTO;

/// The tag of a name entry of tables without `worldview_tags`, and of the names water bodies and
/// disputed areas take.
pub const EN: &str = "en";

/// The built-in tables: a schema-3 pack with no layers, only worldview tables.
pub const BUILTIN: &[u8] = include_bytes!("../data/worldviews.pw");

/// What an entry says about its feature under its view (the manifest's `worldview_roles`).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Role {
    /// the country: target the countries row's fid
    Country,
    /// the admin-1: an admin-1 feature's fid or a view-only unit's; 0 none
    Admin1,
    /// the admin-2: a feature's fid; 0 none
    Admin2,
    /// no country
    Suppress,
    /// the admin-1 polygon under the point is the admin-2
    Demote,
    /// whether the feature is flagged disputed (`Result.disputed`): target 1 or 0 (view de_facto)
    Disputed,
    /// a claimant: target a country's fid (view de_facto)
    Claimant,
}

impl Role {
    fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "country" => Self::Country,
            "admin1" => Self::Admin1,
            "admin2" => Self::Admin2,
            "suppress" => Self::Suppress,
            "demote" => Self::Demote,
            "disputed" => Self::Disputed,
            "claimant" => Self::Claimant,
            _ => return None,
        })
    }
}

/// One `worldview/assign` entry.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Assign {
    pub key: u64,
    pub view: u16,
    pub role: Role,
    pub target: u64,
    pub decision: u16,
}

/// One `worldview/names` entry: the feature's name under a view (`de_facto`: its default), in
/// one language (`tag`, the manifest's `worldview_tags`; `en` for tables without tags).
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Named {
    pub key: u64,
    pub view: u16,
    pub tag: String,
    pub text: String,
    pub decision: u16,
}

/// An admin-1 unit only a view has (Hong Kong under CN): no pack draws it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Unit {
    pub fid: u64,
    pub id: String,
    pub name: String,
    /// the countries row id of the country it belongs to ("iso:CN")
    pub country: String,
    pub decision: u16,
}

/// What a feature's entries say under one view.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Said {
    /// Some(fid) the country, Some(0) none; None: the entries don't say
    pub country: Option<u64>,
    /// Some(fid) the admin-1, Some(0) none; None: the polygon under the point
    pub admin1: Option<u64>,
    pub admin2: Option<u64>,
    pub demote: bool,
    pub decision: u16,
}

/// Every entry about one feature.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Feature {
    pub de_facto: Option<Said>,
    /// per view index (not de_facto), what that view says
    pub views: Vec<(u16, Said)>,
    /// flagged disputed, and the decision saying so
    pub disputed: Option<(bool, u16)>,
    pub claimants: Vec<u64>,
    /// the decision governing the feature (its de facto entries')
    pub decision: u16,
}

impl Feature {
    /// What the feature answers under view `view` (an index into [`ViewTables::views`]): the
    /// view's entries, else its de facto ones.
    pub fn under(&self, view: Option<u16>) -> Option<&Said> {
        view.and_then(|v| self.views.iter().find(|(w, _)| *w == v).map(|(_, s)| s))
            .or(self.de_facto.as_ref())
    }

    /// Whether `view` has entries of its own (it answers other than de facto).
    pub fn has_view(&self, view: u16) -> bool {
        self.views.iter().any(|(w, _)| *w == view)
    }
}

/// The worldview tables of the engine's packs, joined.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ViewTables {
    /// view codes, `de_facto` among them
    pub views: Vec<String>,
    /// decision ids ("0005")
    pub decisions: Vec<String>,
    /// sorted by key
    pub assign: Vec<Assign>,
    /// sorted by key, then view
    pub names: Vec<Named>,
    pub units: Vec<Unit>,
    /// true for the copy compiled into the crate
    pub builtin: bool,
    /// true for tables read from Natural Earth's columns: no decisions, and every admin-1 coded
    /// for another country may be disputed
    pub columns: bool,
}

fn strings(v: Option<&Value>) -> Vec<String> {
    v.and_then(Value::as_array)
        .map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect())
        .unwrap_or_default()
}

fn index_of(list: &mut Vec<String>, s: &str) -> u16 {
    match list.iter().position(|x| x == s) {
        Some(i) => i as u16,
        None => {
            list.push(s.to_string());
            (list.len() - 1) as u16
        }
    }
}

impl ViewTables {
    /// The tables compiled into the crate.
    pub fn builtin() -> Result<Self, Error> {
        let pw = Pw::open(BUILTIN)?;
        let manifest = pw
            .json("pack.json")?
            .ok_or_else(|| Error::Format("built-in worldview tables: no manifest".into()))?;
        let mut t = Self::default();
        t.add(&pw, &manifest)?;
        t.finish();
        t.builtin = true;
        Ok(t)
    }

    /// Add the tables of one pack (`manifest`: its `pack.json`); a pack without them adds none.
    /// Entries whose role this reader doesn't know are skipped (they answer as de facto).
    pub fn add<C: Container + ?Sized>(&mut self, c: &C, manifest: &Value) -> Result<(), Error> {
        let views = strings(manifest.get("worldviews"));
        let decisions = strings(manifest.get("decisions"));
        let tags = strings(manifest.get("worldview_tags"));
        let roles: Vec<Option<Role>> = strings(manifest.get("worldview_roles"))
            .iter()
            .map(|r| Role::parse(r))
            .collect();
        // an entry's view: 0 de facto, k the manifest's worldviews[k - 1]
        let view = |t: &mut Self, i: u8| -> Result<u16, Error> {
            if i == 0 {
                return Ok(index_of(&mut t.views, DE_FACTO));
            }
            let v = views
                .get(i as usize - 1)
                .ok_or_else(|| Error::Format(format!("worldview tables: view {i} not in the manifest")))?;
            Ok(index_of(&mut t.views, v))
        };
        let decision = |t: &mut Self, i: u16| -> Result<u16, Error> {
            let d = decisions.get(i as usize).ok_or_else(|| {
                Error::Format(format!("worldview tables: decision {i} not in the manifest"))
            })?;
            Ok(index_of(&mut t.decisions, d))
        };
        if c.array("worldview/assign/key")?.is_some() {
            let key = c.vector::<u64>("worldview/assign/key", None)?;
            let n = key.len() as u64;
            let vw = c.vector::<u8>("worldview/assign/view", Some(n))?;
            let role = c.vector::<u8>("worldview/assign/role", Some(n))?;
            let target = c.vector::<u64>("worldview/assign/target", Some(n))?;
            let dec = c.vector::<u16>("worldview/assign/decision", Some(n))?;
            for i in 0..key.len() {
                let Some(Some(r)) = roles.get(role[i] as usize) else {
                    continue;
                };
                let a = Assign {
                    key: key[i],
                    view: view(self, vw[i])?,
                    role: *r,
                    target: target[i],
                    decision: decision(self, dec[i])?,
                };
                self.assign.push(a);
            }
        }
        if c.array("worldview/names/key")?.is_some() {
            let key = c.vector::<u64>("worldview/names/key", None)?;
            let n = key.len() as u64;
            let vw = c.vector::<u8>("worldview/names/view", Some(n))?;
            let text = c.vector::<u32>("worldview/names/text", Some(n))?;
            let dec = c.vector::<u16>("worldview/names/decision", Some(n))?;
            let tag = match c.array("worldview/names/tag")? {
                Some(_) => Some(c.vector::<u16>("worldview/names/tag", Some(n))?),
                None => None,
            };
            let blob = c
                .blob("worldview/names/strings")?
                .ok_or_else(|| Error::Format("worldview/names/strings: missing".into()))?;
            for i in 0..key.len() {
                let at = text[i] as usize;
                let end = blob
                    .get(at..)
                    .and_then(|b| b.iter().position(|&x| x == 0))
                    .ok_or_else(|| Error::Format("worldview/names/strings: no NUL".into()))?;
                let s = std::str::from_utf8(&blob[at..at + end])
                    .map_err(|e| Error::Format(format!("worldview/names/strings: {e}")))?;
                let t = tag.as_ref().map_or(0, |g| g[i] as usize);
                let named = Named {
                    key: key[i],
                    view: view(self, vw[i])?,
                    tag: tags.get(t).map_or(EN, String::as_str).to_string(),
                    text: s.to_string(),
                    decision: decision(self, dec[i])?,
                };
                self.names.push(named);
            }
        }
        if let Some(units) = manifest.get("worldview_units").and_then(Value::as_array) {
            for u in units {
                let text = |k: &str| u.get(k).and_then(Value::as_str).unwrap_or("").to_string();
                let id = text("id");
                if id.is_empty() || self.units.iter().any(|x| x.id == id) {
                    continue;
                }
                let d = index_of(&mut self.decisions, &text("decision"));
                self.units.push(Unit {
                    fid: placewise_pack::fid(&id),
                    name: text("name"),
                    country: text("country"),
                    decision: d,
                    id,
                });
            }
        }
        Ok(())
    }

    /// Sort the entries (after every pack was added) and drop repeats.
    pub fn finish(&mut self) {
        self.assign.sort();
        self.assign.dedup();
        self.names.sort();
        self.names
            .dedup_by(|a, b| a.key == b.key && a.view == b.view && a.tag == b.tag);
    }

    /// The decision id `d` as a result names it: None for entries no decision governs (tables
    /// read from Natural Earth's columns).
    pub fn traced(&self, d: u16) -> Option<String> {
        Some(self.decision(d)).filter(|s| !s.is_empty()).map(String::from)
    }

    /// Whether the tables have entries about the feature with fid `key`.
    pub fn knows(&self, key: u64) -> bool {
        !self.entries(key).is_empty()
    }

    /// The tables Natural Earth's per-view columns make, for a world without worldview tables the
    /// built-in ones don't fit: per countries row and disputed area, its country under each view
    /// whose column names another unit (an unknown code: as de facto); an area is flagged when
    /// its views disagree. No entry names a decision.
    pub fn from_columns<C: Container>(
        cat: &crate::catalog::Catalog<C>,
        countries: crate::catalog::LayerId,
        areas: Option<crate::catalog::LayerId>,
    ) -> Result<Self, Error> {
        let mut t = Self {
            views: vec![DE_FACTO.to_string()],
            decisions: vec![String::new()],
            columns: true,
            ..Self::default()
        };
        let strs = |id, f: &str| -> Result<Vec<String>, Error> {
            Ok(cat.strs_or_empty(id, f)?.iter().map(String::from).collect())
        };
        let ids = strs(countries, "id")?;
        let adm0 = strs(countries, "adm0_a3")?;
        let mut id_of_adm0: BTreeMap<&str, &str> = BTreeMap::new();
        for (a, i) in adm0.iter().zip(&ids) {
            if !a.is_empty() {
                id_of_adm0.entry(a.as_str()).or_insert(i.as_str());
            }
        }
        let mut layers = vec![(countries, false)];
        layers.extend(areas.map(|a| (a, true)));
        for (layer, is_area) in layers {
            let mut fields: Vec<String> = cat
                .layer(layer)?
                .meta()
                .fields
                .iter()
                .filter(|f| f.name.starts_with("adm0_a3_"))
                .map(|f| f.name.clone())
                .collect();
            fields.sort();
            let own = strs(layer, "adm0_a3")?;
            let keys = strs(layer, "id")?;
            let mut seen: Vec<std::collections::BTreeSet<&str>> = vec![Default::default(); keys.len()];
            let columns: Vec<(u16, Vec<String>)> = fields
                .iter()
                .map(|f| {
                    Ok((
                        index_of(&mut t.views, &f["adm0_a3_".len()..].to_uppercase()),
                        strs(layer, f)?,
                    ))
                })
                .collect::<Result<_, Error>>()?;
            for (k, key) in keys.iter().enumerate() {
                let home = id_of_adm0
                    .get(own[k].as_str())
                    .copied()
                    .unwrap_or(if is_area { "" } else { key });
                if !home.is_empty() {
                    seen[k].insert(home);
                }
                for (view, col) in &columns {
                    let Some(&target) = id_of_adm0.get(col[k].as_str()) else {
                        continue;
                    };
                    seen[k].insert(target);
                    if target != home {
                        t.assign.push(Assign {
                            key: placewise_pack::fid(key),
                            view: *view,
                            role: Role::Country,
                            target: placewise_pack::fid(target),
                            decision: 0,
                        });
                    }
                }
                if is_area {
                    t.assign.push(Assign {
                        key: placewise_pack::fid(key),
                        view: 0,
                        role: Role::Disputed,
                        target: u64::from(seen[k].len() > 1),
                        decision: 0,
                    });
                }
            }
        }
        t.finish();
        Ok(t)
    }

    pub fn is_empty(&self) -> bool {
        self.assign.is_empty() && self.names.is_empty()
    }

    /// The index of a view code (`de_facto`, `CN`; upper case for views), or None.
    pub fn view(&self, code: &str) -> Option<u16> {
        self.views.iter().position(|v| v == code).map(|i| i as u16)
    }

    pub fn de_facto(&self) -> Option<u16> {
        self.view(DE_FACTO)
    }

    /// The views the tables answer under, without `de_facto`.
    pub fn view_codes(&self) -> Vec<String> {
        let mut out: Vec<String> = self.views.iter().filter(|v| *v != DE_FACTO).cloned().collect();
        out.sort();
        out
    }

    fn entries(&self, key: u64) -> &[Assign] {
        let lo = self.assign.partition_point(|a| a.key < key);
        let hi = self.assign.partition_point(|a| a.key <= key);
        &self.assign[lo..hi]
    }

    /// Every entry about the feature with fid `key`, gathered; None without any.
    pub fn feature(&self, key: u64) -> Option<Feature> {
        let entries = self.entries(key);
        if entries.is_empty() {
            return None;
        }
        let de_facto = self.de_facto();
        let mut f = Feature::default();
        let mut by_view: BTreeMap<u16, Said> = BTreeMap::new();
        for a in entries {
            if Some(a.view) == de_facto {
                f.decision = a.decision;
                match a.role {
                    Role::Disputed => {
                        f.disputed = Some((a.target != 0, a.decision));
                        continue;
                    }
                    Role::Claimant => {
                        f.claimants.push(a.target);
                        continue;
                    }
                    _ => {}
                }
            }
            let said = by_view.entry(a.view).or_insert(Said {
                decision: a.decision,
                ..Said::default()
            });
            match a.role {
                Role::Country => said.country = Some(a.target),
                Role::Suppress => said.country = Some(0),
                Role::Admin1 => said.admin1 = Some(a.target),
                Role::Admin2 => said.admin2 = Some(a.target),
                Role::Demote => said.demote = true,
                Role::Disputed | Role::Claimant => {}
            }
        }
        for (v, s) in by_view {
            if Some(v) == de_facto {
                f.de_facto = Some(s);
            } else {
                f.views.push((v, s));
            }
        }
        Some(f)
    }

    /// The feature's name entries, by view.
    pub fn names_of(&self, key: u64) -> &[Named] {
        let lo = self.names.partition_point(|a| a.key < key);
        let hi = self.names.partition_point(|a| a.key <= key);
        &self.names[lo..hi]
    }

    /// The feature's English name under view `view` (its own entry, else its default), or None.
    pub fn name(&self, key: u64, view: Option<u16>) -> Option<&Named> {
        self.name_index(key, view).map(|k| &self.names[k])
    }

    /// The index in [`ViewTables::names`] of the feature's English name under view `view` (its
    /// own entry, else its default), or None.
    pub fn name_index(&self, key: u64, view: Option<u16>) -> Option<usize> {
        let lo = self.names.partition_point(|a| a.key < key);
        let all = self.names_of(key);
        let en = |n: &Named, v: u16| n.view == v && n.tag == EN;
        let own = view.and_then(|v| all.iter().position(|n| en(n, v)));
        own.or_else(|| {
            let d = self.de_facto()?;
            all.iter().position(|n| en(n, d))
        })
        .map(|k| lo + k)
    }

    /// The index of the feature's English name under view `view` only when the view has its own
    /// (China under TW), not the default.
    pub fn own_name_index(&self, key: u64, view: u16) -> Option<usize> {
        let lo = self.names.partition_point(|a| a.key < key);
        self.names_of(key)
            .iter()
            .position(|n| n.view == view && n.tag == EN)
            .map(|k| lo + k)
    }

    /// Every language's name of name entry `k`'s feature under its view, (tag, text), English
    /// among them.
    pub fn names_in_languages(&self, k: usize) -> Vec<(&str, &str)> {
        let Some(n) = self.names.get(k) else {
            return Vec::new();
        };
        self.names_of(n.key)
            .iter()
            .filter(|m| m.view == n.view)
            .map(|m| (m.tag.as_str(), m.text.as_str()))
            .collect()
    }

    /// The index of the view-only unit with fid `key`.
    pub fn unit(&self, key: u64) -> Option<usize> {
        self.units.iter().position(|u| u.fid == key)
    }

    pub fn decision(&self, i: u16) -> &str {
        self.decisions.get(i as usize).map_or("", String::as_str)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_builtin_tables_read() {
        let t = ViewTables::builtin().expect("built-in tables");
        assert!(t.builtin);
        assert!(t.de_facto().is_some());
        // Hong Kong under CN: China, admin-1 the view-only unit iso:CN-HK, its districts demoted
        let hk = t.feature(placewise_pack::fid("iso:HK")).expect("iso:HK");
        let cn = t.view("CN").expect("CN");
        let said = hk.under(Some(cn)).expect("CN's answer");
        assert_eq!(said.country, Some(placewise_pack::fid("iso:CN")));
        assert_eq!(said.admin1, Some(placewise_pack::fid("iso:CN-HK")));
        assert!(said.demote);
        assert_eq!(t.decision(said.decision), "0005");
        assert!(t.unit(placewise_pack::fid("iso:CN-HK")).is_some());
    }

    #[test]
    fn a_view_without_entries_answers_de_facto() {
        let t = ViewTables::builtin().expect("built-in tables");
        let hk = t.feature(placewise_pack::fid("iso:HK")).expect("iso:HK");
        let us = t.view("US");
        assert_eq!(
            hk.under(us).and_then(|s| s.country),
            Some(placewise_pack::fid("iso:HK"))
        );
    }

    #[test]
    fn contested_waters_have_a_name_per_view() {
        let t = ViewTables::builtin().expect("built-in tables");
        let gulf = placewise_pack::fid("wikidata:Q12630");
        assert_eq!(
            t.name(gulf, t.view("US")).map(|n| n.text.as_str()),
            Some("Gulf of America")
        );
        assert_eq!(
            t.name(gulf, t.view("FR")).map(|n| n.text.as_str()),
            Some("Gulf of Mexico")
        );
        let sea = placewise_pack::fid("wikidata:Q27092");
        assert_eq!(
            t.name(sea, None).map(|n| n.text.as_str()),
            Some("Sea of Japan (East Sea)")
        );
    }

    #[test]
    fn china_under_tw_is_named_in_every_language_cited() {
        // decision 0051: under TW, China is the People's Republic of China, in each language
        let t = ViewTables::builtin().expect("built-in tables");
        let cn = placewise_pack::fid("iso:CN");
        let tw = t.view("TW").expect("TW");
        let k = t.own_name_index(cn, tw).expect("China's English name under TW");
        assert_eq!(t.names[k].text, "People's Republic of China");
        assert_eq!(t.decision(t.names[k].decision), "0051");
        let all = t.names_in_languages(k);
        assert!(all.contains(&("zh-Hant", "中華人民共和國")));
        assert!(all.contains(&("fr", "République populaire de Chine")));
        // no other view names China, and the English name is the one name_index gives
        assert_eq!(t.own_name_index(cn, t.view("US").expect("US")), None);
        assert_eq!(t.name_index(cn, Some(tw)), Some(k));
    }
}
