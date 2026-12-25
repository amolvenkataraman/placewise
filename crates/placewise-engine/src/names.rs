//! Names in local languages (#14, docs/naming.md "Names in local languages"): which of a place's
//! names is its `name`, and which its `name_en`, from the packs' names tables.
//!
//! The order: the caller's languages, else the setting (default `local`); `local` anywhere in it
//! is the place's local languages: the operator's per-region override (subdivision, then
//! country), else the language policy's list carried in the pack's manifest (subdivision, then
//! country); then the local languages again; then the stored name. A requested tag matches a
//! display name of the same tag, then of a more specific tag, then of a less specific one; ties
//! go to table order. `und` is never matched. Only `en` and `en-*` display names are English.
//!
//! English fallback (docs/naming.md): an `en` name of kind `transliteration` (a source's or the
//! build's romanisation) is never a display name and never `name_en`; it answers an English tag
//! of the list only when no tag of the list has a display name, before the local languages again.
//!
//! Chinese is written in two scripts: an explicit `zh-Hant` (or `zh-Hans`) with no name in any
//! listed language takes the other script's name before a local language the reader did not ask for.
//!
//! A point's languages (docs/naming.md): a lookup resolves the order once, for the region of the
//! point's admin 1 (else country), and names every Place of its answer along it first, then
//! along the Place's own order ([`resolve_at`]), so Bengaluru's India is ಭಾರತ, not भारत.
//!
//! A town a municipal unit is linked to (docs/naming.md, "Municipal units") takes the unit's
//! official names where the pack says they are the town's (`town_names`), before the world pack's
//! names in the same languages ([`official`]).
//!
//! [`Names`] indexes, per layer, its own table (a location pack's) and the tables of names packs
//! that target it (joined on fid), built on first use.

use std::collections::BTreeMap;
use std::sync::{Arc, OnceLock};

use placewise_pack::{Container, Error, NameEntry, NamesMeta, NamesTable, fid_of};

use crate::catalog::{Catalog, LayerId};

/// `local`, in a languages list.
pub const LOCAL: &str = "local";
/// The tag of a name whose language is unknown.
pub const UND: &str = "und";

/// One item of a languages list.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Token {
    /// the place's local languages
    Local,
    /// a BCP-47 tag, canonical case
    Tag(String),
}

impl Token {
    /// `local` or a BCP-47 tag (any case: "zh-hant-hk" is `zh-Hant-HK`).
    pub fn parse(text: &str) -> Result<Self, String> {
        let t = text.trim();
        if t.eq_ignore_ascii_case(LOCAL) {
            return Ok(Self::Local);
        }
        canonical_tag(t).map(Self::Tag)
    }

    /// Its text (`local` or the tag).
    pub fn as_str(&self) -> &str {
        match self {
            Self::Local => LOCAL,
            Self::Tag(t) => t,
        }
    }
}

/// A BCP-47 tag in canonical case: language lower case, a four-letter script title case, a
/// two-letter region upper case, the rest lower case. An error for anything that isn't one.
pub fn canonical_tag(text: &str) -> Result<String, String> {
    let bad = || format!("{text:?} is not a language tag (BCP-47, such as \"zh-Hant-HK\") or \"local\"");
    let parts: Vec<&str> = text.split(['-', '_']).collect();
    let lang = parts[0];
    if !(2..=8).contains(&lang.len()) || !lang.bytes().all(|b| b.is_ascii_alphabetic()) {
        return Err(bad());
    }
    let mut out = lang.to_ascii_lowercase();
    for (i, p) in parts.iter().enumerate().skip(1) {
        if p.is_empty() || p.len() > 8 || !p.bytes().all(|b| b.is_ascii_alphanumeric()) {
            return Err(bad());
        }
        out.push('-');
        let alpha = p.bytes().all(|b| b.is_ascii_alphabetic());
        if i == 1 && p.len() == 4 && alpha {
            out.push_str(&p[..1].to_ascii_uppercase());
            out.push_str(&p[1..].to_ascii_lowercase());
        } else if p.len() == 2 && alpha {
            out.push_str(&p.to_ascii_uppercase());
        } else {
            out.push_str(&p.to_ascii_lowercase());
        }
    }
    Ok(out)
}

/// A region code in canonical case ("in-tn" -> "IN-TN").
pub fn canonical_region(text: &str) -> String {
    text.trim().to_ascii_uppercase()
}

/// How names are chosen: the languages list (the query's, else the setting's) and the operator's
/// per-region overrides.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Prefs {
    pub languages: Vec<Token>,
    /// region (ISO 3166-1 alpha-2 or 3166-2) -> languages; `local` in it is the policy's list
    pub regions: BTreeMap<String, Vec<Token>>,
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            languages: vec![Token::Local],
            regions: BTreeMap::new(),
        }
    }
}

impl Prefs {
    /// From text: `languages` (empty: `local`) and `regions`.
    pub fn parse(languages: &[String], regions: &[(String, Vec<String>)]) -> Result<Self, String> {
        let list = |l: &[String]| l.iter().map(|t| Token::parse(t)).collect::<Result<Vec<_>, _>>();
        let mut languages = list(languages)?;
        if languages.is_empty() {
            languages.push(Token::Local);
        }
        let regions = regions
            .iter()
            .map(|(r, l)| Ok((canonical_region(r), list(l)?)))
            .collect::<Result<_, String>>()?;
        Ok(Self { languages, regions })
    }
}

/// A region and the country it is part of: "IN-TN" -> ["IN-TN", "IN"], "FR" -> ["FR"].
fn region_keys(region: &str) -> impl Iterator<Item = &str> {
    let country = region.split_once('-').map(|(c, _)| c);
    std::iter::once(region).chain(country).filter(|r| !r.is_empty())
}

/// The policy's local-use languages of a region (subdivision first, then its country).
fn policy_list<'p>(region: &str, policy: &'p BTreeMap<String, Vec<String>>) -> &'p [String] {
    region_keys(region)
        .find_map(|k| policy.get(k))
        .map_or(&[], Vec::as_slice)
}

/// The place's local languages: the operator's override, else the policy's list.
pub fn local_languages(region: &str, policy: &BTreeMap<String, Vec<String>>, prefs: &Prefs) -> Vec<String> {
    let policy_tags = policy_list(region, policy);
    if let Some(over) = region_keys(region).find_map(|k| prefs.regions.get(k)) {
        let mut out = Vec::new();
        for t in over {
            match t {
                Token::Local => out.extend(policy_tags.iter().cloned()),
                Token::Tag(t) => out.push(t.clone()),
            }
        }
        return dedup(out);
    }
    policy_tags.to_vec()
}

fn dedup(list: Vec<String>) -> Vec<String> {
    let mut out: Vec<String> = Vec::with_capacity(list.len());
    for t in list {
        if !out.contains(&t) {
            out.push(t);
        }
    }
    out
}

/// The tags to try, in order: the list with `local` expanded, then the local languages again.
pub fn wanted(region: &str, policy: &BTreeMap<String, Vec<String>>, prefs: &Prefs) -> Vec<String> {
    let (mut out, local) = listed(region, policy, prefs);
    out.extend(local);
    dedup(out)
}

/// (the list with `local` expanded, the local languages).
fn listed(region: &str, policy: &BTreeMap<String, Vec<String>>, prefs: &Prefs) -> (Vec<String>, Vec<String>) {
    let local = local_languages(region, policy, prefs);
    let mut out = Vec::new();
    for t in &prefs.languages {
        match t {
            Token::Local => out.extend(local.iter().cloned()),
            Token::Tag(t) => out.push(t.clone()),
        }
    }
    (dedup(out), local)
}

/// The kind of an English fallback name (a romanisation, never a display name).
pub const TRANSLITERATION: &str = "transliteration";

/// The English fallback name answering `want` (its index in `cands`): an English tag's
/// transliteration of the same or a more specific `en` tag, in table order.
pub fn fallback(cands: &[Cand<'_>], want: &str) -> Option<usize> {
    if match_level("en", want).is_none_or(|l| l > 1) {
        return None;
    }
    cands.iter().position(|c| {
        c.entry.kind == TRANSLITERATION
            && match_level("en", c.entry.tag).is_some_and(|l| l < 2)
            && match_level(want, c.entry.tag).is_some()
    })
}

/// How well a name tagged `have` answers a request for `want`: 0 the same tag, 1 a more specific
/// one, 2 a less specific one; None: no match. `und` never matches.
pub fn match_level(want: &str, have: &str) -> Option<u8> {
    if have.eq_ignore_ascii_case(UND) || want.eq_ignore_ascii_case(UND) {
        return None;
    }
    let extends = |long: &str, short: &str| {
        long.len() > short.len()
            && long.as_bytes()[short.len()] == b'-'
            && long[..short.len()].eq_ignore_ascii_case(short)
    };
    if want.eq_ignore_ascii_case(have) {
        Some(0)
    } else if extends(have, want) {
        Some(1)
    } else if extends(want, have) {
        Some(2)
    } else {
        None
    }
}

/// A name as resolution reads it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Cand<'t> {
    pub entry: NameEntry<'t>,
    /// whether it is its tag's display name in its table (first of its group, official or local)
    pub display: bool,
}

/// The display flags of one table run (a feature's entries in one table, in table order).
fn mark<'t>(run: impl Iterator<Item = NameEntry<'t>>, out: &mut Vec<Cand<'t>>) {
    let mut last: Option<&str> = None;
    for entry in run {
        let first = last != Some(entry.tag);
        last = Some(entry.tag);
        let display = first && matches!(entry.kind, "official" | "local");
        out.push(Cand { entry, display });
    }
}

/// The best display name for `want` (its index in `cands`).
pub fn best(cands: &[Cand<'_>], want: &str) -> Option<usize> {
    let mut found: Option<(u8, usize)> = None;
    for (i, c) in cands.iter().enumerate() {
        if !c.display {
            continue;
        }
        if let Some(level) = match_level(want, c.entry.tag) {
            if found.is_none_or(|(l, _)| level < l) {
                found = Some((level, i));
            }
        }
    }
    found.map(|(_, i)| i)
}

/// The display name in the other Chinese script than one the caller asked for by its tag (`zh-Hant`
/// asked, `zh-Hans` there). Not for `local`: a place's own languages are as the policy writes them.
fn other_script(cands: &[Cand<'_>], prefs: &Prefs) -> Option<usize> {
    prefs.languages.iter().find_map(|t| match t {
        Token::Tag(t) if match_level("zh-Hant", t).is_some_and(|l| l < 2) => best(cands, "zh-Hans"),
        Token::Tag(t) if match_level("zh-Hans", t).is_some_and(|l| l < 2) => best(cands, "zh-Hant"),
        _ => None,
    })
}

/// The resolved name's index in `cands` (None: the stored name).
pub fn resolve(
    cands: &[Cand<'_>],
    region: &str,
    policy: &BTreeMap<String, Vec<String>>,
    prefs: &Prefs,
) -> Option<usize> {
    let (list, local) = listed(region, policy, prefs);
    list.iter()
        .find_map(|w| best(cands, w))
        .or_else(|| list.iter().find_map(|w| fallback(cands, w)))
        .or_else(|| other_script(cands, prefs))
        .or_else(|| local.iter().find_map(|w| best(cands, w)))
}

/// The point's languages, resolved once (docs/naming.md, "A point's languages"): the region of
/// the unit a looked-up point lies in (its admin 1, else its country) and that layer's policy.
pub type Point<'p> = (&'p str, &'p BTreeMap<String, Vec<String>>);

/// The resolved name's index in `cands` for a place seen from `point`: the point's order first
/// (its list, the list's English fallbacks, its local languages), then the place's own
/// ([`resolve`]), so every part of a label is named in the point's languages where it has a
/// name in them. None `point`: the place's own order alone.
pub fn resolve_at(
    cands: &[Cand<'_>],
    point: Option<Point<'_>>,
    region: &str,
    policy: &BTreeMap<String, Vec<String>>,
    prefs: &Prefs,
) -> Option<usize> {
    match point {
        Some((at, at_policy)) if !at.is_empty() && at != region => {
            resolve(cands, at, at_policy, prefs).or_else(|| resolve(cands, region, policy, prefs))
        }
        _ => resolve(cands, region, policy, prefs),
    }
}

/// The English display name's index in `cands`: an `en` or `en-*` display name only.
pub fn english(cands: &[Cand<'_>]) -> Option<usize> {
    best(cands, "en").filter(|&i| match_level("en", cands[i].entry.tag).is_some_and(|l| l < 2))
}

/// A place's names, resolved.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PlaceNames {
    /// the resolved name; None: the stored name (no display name in any wanted language)
    pub name: Option<String>,
    pub name_en: Option<String>,
    /// every name: (text, tag, kind, source), location pack first, display names first
    pub names: Vec<(String, String, String, String)>,
}

/// One location layer's tables.
struct LayerNames {
    own: Option<NamesTable>,
    policy: BTreeMap<String, Vec<String>>,
    /// names packs' tables for this layer
    extra: Vec<Arc<NamesTable>>,
    /// each row's fid (only when `extra` has tables)
    fids: Vec<u64>,
    /// the world cities' rows: the official names municipal units give them
    official: Option<official::Official>,
}

impl LayerNames {
    /// Row `row`'s names, each table's in order, after the official ones.
    fn cands(&self, row: usize) -> Vec<Cand<'_>> {
        let mut out = Vec::new();
        if let Some(own) = &self.own {
            mark(own.entries(own.row(row)), &mut out);
        }
        if let Some(&fid) = self.fids.get(row) {
            for t in &self.extra {
                mark(t.entries(t.fid_run(fid)), &mut out);
            }
        }
        match &self.official {
            Some(o) => o.before(row, out),
            None => out,
        }
    }

    fn region(&self, row: usize) -> &str {
        self.own.as_ref().map_or("", |own| own.region(row))
    }
}

/// The names of every layer of an engine's packs, each layer's built on first use.
pub struct Names {
    layers: Vec<OnceLock<Option<Arc<LayerNames>>>>,
    /// (target pack name, layer name) -> names packs' tables
    targets: BTreeMap<(String, String), Vec<Arc<NamesTable>>>,
    metas: Vec<Option<NamesMeta>>,
    any: bool,
}

impl Names {
    /// Read the packs' names metadata and every names pack's tables (location tables wait).
    pub fn new<C: Container>(cat: &Catalog<C>) -> Result<Self, Error> {
        let mut metas = Vec::new();
        let mut targets: BTreeMap<(String, String), Vec<Arc<NamesTable>>> = BTreeMap::new();
        for pack in cat.packs() {
            let meta = pack.names_meta()?;
            if let Some(m) = meta.as_ref().filter(|m| m.is_names_pack()) {
                for (layer, target) in &m.targets {
                    if let Some(t) = pack.names_table(layer)? {
                        targets
                            .entry((target.clone(), layer.clone()))
                            .or_default()
                            .push(Arc::new(t));
                    }
                }
            }
            metas.push(meta);
        }
        let any = metas.iter().any(Option::is_some);
        Ok(Self {
            layers: cat.layers().map(|_| OnceLock::new()).collect(),
            targets,
            metas,
            any,
        })
    }

    /// Whether any pack has names tables.
    pub fn any(&self) -> bool {
        self.any
    }

    fn layer<C: Container>(&self, cat: &Catalog<C>, id: LayerId) -> Result<Option<Arc<LayerNames>>, Error> {
        if !self.any {
            return Ok(None);
        }
        if let Some(v) = self.layers[id.index()].get() {
            return Ok(v.clone());
        }
        let p = cat.pack_of(id);
        let pack = &cat.packs()[p];
        let name = cat.name(id);
        let meta = self.metas[p].as_ref().filter(|m| !m.is_names_pack());
        let own = match meta {
            Some(_) => pack.names_table(name)?,
            None => None,
        };
        let extra = self
            .targets
            .get(&(cat.pack_name(p).to_string(), name.to_string()))
            .cloned()
            .unwrap_or_default();
        let made = if own.is_none() && extra.is_empty() {
            None
        } else {
            let fids = if extra.is_empty() {
                Vec::new()
            } else {
                let layer = cat.layer(id)?;
                let stored = layer.meta().count as usize;
                match pack.container().array(&format!("{name}/fid"))? {
                    Some(_) => {
                        use placewise_pack::ContainerExt;
                        pack.container()
                            .vector::<u64>(&format!("{name}/fid"), Some(stored as u64))?
                            .into_owned()
                    }
                    None => layer.ids()?.iter().map(|id| fid_of(id)).collect(),
                }
            };
            Some(Arc::new(LayerNames {
                own,
                policy: meta.map(|m| m.policy.clone()).unwrap_or_default(),
                extra,
                fids,
                official: official::Official::new(cat, id)?,
            }))
        };
        Ok(self.layers[id.index()].get_or_init(|| made).clone())
    }

    /// Whether a layer has any names table (its own, or a names pack's).
    pub fn has<C: Container>(&self, cat: &Catalog<C>, id: LayerId) -> Result<bool, Error> {
        Ok(self.layer(cat, id)?.is_some())
    }

    /// The region of `at` (a looked-up point's admin-1 or country row) and its layer, whose
    /// policy lists the region's languages; None without one (no names table of its own, no
    /// region).
    fn point_of<C: Container>(
        &self,
        cat: &Catalog<C>,
        at: Option<(LayerId, usize)>,
    ) -> Result<Option<(String, Arc<LayerNames>)>, Error> {
        let Some((id, row)) = at else {
            return Ok(None);
        };
        let Some(l) = self.layer(cat, id)? else {
            return Ok(None);
        };
        let region = l.own.as_ref().map_or("", |own| own.region(row)).to_string();
        Ok((!region.is_empty()).then_some((region, l)))
    }

    /// Row `row`'s names resolved with `prefs`, seen from `at` (a looked-up point's admin-1 or
    /// country row, [`resolve_at`]; None: the row's own languages); None when the layer has no
    /// names tables.
    pub fn place<C: Container>(
        &self,
        cat: &Catalog<C>,
        id: LayerId,
        row: usize,
        prefs: &Prefs,
        at: Option<(LayerId, usize)>,
    ) -> Result<Option<PlaceNames>, Error> {
        let Some(l) = self.layer(cat, id)? else {
            return Ok(None);
        };
        let point = self.point_of(cat, at)?;
        let point = point.as_ref().map(|(r, pl)| (r.as_str(), &pl.policy));
        let (cands, region) = (l.cands(row), l.region(row));
        let text = |i: Option<usize>| i.map(|i| cands[i].entry.text.to_string());
        let name = text(resolve_at(&cands, point, region, &l.policy, prefs));
        let name_en = text(english(&cands));
        // display names first, each list in table order
        let mut names: Vec<_> = cands.iter().filter(|c| c.display).collect();
        names.extend(cands.iter().filter(|c| !c.display));
        let names = names
            .into_iter()
            .map(|c| {
                let e = c.entry;
                (e.text.into(), e.tag.into(), e.kind.into(), e.source.into())
            })
            .collect();
        Ok(Some(PlaceNames { name, name_en, names }))
    }

    /// Row `row`'s resolved name, seen from `at` ([`Names::place`]); None when the layer has no
    /// tables or no display name answers.
    pub fn name<C: Container>(
        &self,
        cat: &Catalog<C>,
        id: LayerId,
        row: usize,
        prefs: &Prefs,
        at: Option<(LayerId, usize)>,
    ) -> Result<Option<String>, Error> {
        let Some(l) = self.layer(cat, id)? else {
            return Ok(None);
        };
        let point = self.point_of(cat, at)?;
        let point = point.as_ref().map(|(r, pl)| (r.as_str(), &pl.policy));
        let (cands, region) = (l.cands(row), l.region(row));
        Ok(resolve_at(&cands, point, region, &l.policy, prefs).map(|i| cands[i].entry.text.to_string()))
    }

    /// A worldview's name for something only the worldview tables name in other languages (a
    /// water body, a disputed area: "동해" under KO, "藏南" under CN), resolved among `over`
    /// alone, (tag, text) pairs, for the languages `prefs` lists (`local` the languages of
    /// `anchor`'s region, the row the point is in). None when no listed language has one: the
    /// caller keeps the view's English name, never a table's name in that language, which would
    /// be another view's (the Spanish "Golfo de México" under US).
    pub fn resolve_over<C: Container>(
        &self,
        cat: &Catalog<C>,
        anchor: Option<(LayerId, usize)>,
        prefs: &Prefs,
        over: &[(&str, &str)],
    ) -> Result<Option<String>, Error> {
        let none = BTreeMap::new();
        let layer = match anchor {
            Some((id, _)) => self.layer(cat, id)?,
            None => None,
        };
        let (region, policy) = match (&layer, anchor) {
            (Some(l), Some((_, row))) => (l.own.as_ref().map_or("", |own| own.region(row)), &l.policy),
            (Some(l), None) => ("", &l.policy),
            _ => ("", &none),
        };
        Ok(over_pick(over, region, policy, prefs).map(str::to_string))
    }

    /// Row `row`'s names resolved with `prefs` when a worldview names it otherwise (China under
    /// TW): `over`, (tag, text) pairs, are display names ahead of the tables', and a table's
    /// display name of the same tag, or of a region of it (`zh-Hant-TW` for `zh-Hant`), is not
    /// one. `over`'s English (`en`) is `name_en`. Without names tables: `name` and `name_en` the
    /// English, `names` `over`.
    pub fn place_over<C: Container>(
        &self,
        cat: &Catalog<C>,
        id: LayerId,
        row: usize,
        prefs: &Prefs,
        over: &[(&str, &str)],
        at: Option<(LayerId, usize)>,
    ) -> Result<PlaceNames, Error> {
        let mut cands: Vec<Cand<'_>> = over
            .iter()
            .map(|&(tag, text)| Cand {
                entry: NameEntry {
                    text,
                    tag,
                    kind: OVER_KIND,
                    source: OVER_SOURCE,
                },
                display: true,
            })
            .collect();
        let english = over.iter().find(|(t, _)| *t == "en").map(|(_, s)| s.to_string());
        let Some(l) = self.layer(cat, id)? else {
            return Ok(PlaceNames {
                name: english.clone(),
                name_en: english,
                names: over_names(over),
            });
        };
        let mut table = Vec::new();
        let mut region = "";
        if let Some(own) = &l.own {
            mark(own.entries(own.row(row)), &mut table);
            region = own.region(row);
        }
        if let Some(&fid) = l.fids.get(row) {
            for t in &l.extra {
                mark(t.entries(t.fid_run(fid)), &mut table);
            }
        }
        for mut c in table {
            if c.display && over.iter().any(|&(tag, _)| replaces(tag, c.entry.tag)) {
                c.display = false;
            }
            cands.push(c);
        }
        let point = self.point_of(cat, at)?;
        let point = point.as_ref().map(|(r, pl)| (r.as_str(), &pl.policy));
        let text = |i: Option<usize>| i.map(|i| cands[i].entry.text.to_string());
        let name = text(resolve_at(&cands, point, region, &l.policy, prefs));
        let name_en = english.or_else(|| text(self::english(&cands)));
        let mut names: Vec<_> = cands.iter().filter(|c| c.display).collect();
        names.extend(cands.iter().filter(|c| !c.display));
        let names = names
            .into_iter()
            .map(|c| {
                let e = c.entry;
                (e.text.into(), e.tag.into(), e.kind.into(), e.source.into())
            })
            .collect();
        Ok(PlaceNames { name, name_en, names })
    }
}

/// The name of `over` ((tag, text) pairs, a worldview's names of one thing) answering the first
/// language `prefs` lists that one of them has (`local`: the policy's languages of `region`), or
/// None: no fallback to another language, nor to `local` when the list does not name it
/// ([`Names::resolve_over`]).
pub fn over_pick<'o>(
    over: &[(&str, &'o str)],
    region: &str,
    policy: &BTreeMap<String, Vec<String>>,
    prefs: &Prefs,
) -> Option<&'o str> {
    let cands: Vec<Cand<'_>> = over
        .iter()
        .map(|&(tag, text)| Cand {
            entry: NameEntry {
                text,
                tag,
                kind: OVER_KIND,
                source: OVER_SOURCE,
            },
            display: true,
        })
        .collect();
    let (list, _) = listed(region, policy, prefs);
    list.iter().find_map(|w| best(&cands, w)).map(|i| over[i].1)
}

/// The kind and source of a name a worldview gives ([`Names::place_over`]).
pub const OVER_KIND: &str = "official";
pub const OVER_SOURCE: &str = "worldview";

/// A worldview's names of one thing, (tag, text) pairs, as [`PlaceNames::names`] lists them.
pub fn over_names(over: &[(&str, &str)]) -> Vec<(String, String, String, String)> {
    over.iter()
        .map(|&(tag, text)| (text.into(), tag.into(), OVER_KIND.into(), OVER_SOURCE.into()))
        .collect()
}

/// Whether a worldview's name tagged `over` replaces a table's display name tagged `have`: the
/// same tag, or `have` adds a region or variant to it (`zh-Hant-TW`, `zh-Hant`), not a script
/// (`sr-Latn` keeps its own beside `sr`).
pub fn replaces(over: &str, have: &str) -> bool {
    match match_level(have, over) {
        Some(0) => true,
        Some(2) => {
            let rest = &have[over.len() + 1..];
            let first = rest.split('-').next().unwrap_or("");
            !(first.len() == 4 && first.bytes().all(|b| b.is_ascii_alphabetic()))
        }
        _ => false,
    }
}

mod official;
#[cfg(test)]
mod tests;
