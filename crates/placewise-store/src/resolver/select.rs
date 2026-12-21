//! `resolve(index, preferences, installed)`: location packs for the kinds and regions asked for,
//! the packs they require, then worldview and names packs on top of them, fallbacks as optional,
//! and the installed set checked against the release.

use std::collections::{BTreeMap, BTreeSet};

use serde_json::Value;

use super::index::{COVERS_WORLD, Index, IndexPack, NAMES, WORLDVIEW, parse_index};
use super::prefs::{DE_FACTO, LOCAL, Preferences, Region, code_overlap, tag_matches, touches};
use super::{Choice, DOWNLOAD, Gap, KEEP, REPLACE, Resolution, ResolveError, quote};

/// Chosen packs and the reasons for each.
type Why = BTreeMap<String, BTreeSet<String>>;

/// `index`: the index-v3.json document. `installed`: pack name -> version on disk; a pack is kept
/// when it is the version the index lists it at, which may be an earlier release's. With
/// `allow_replace` false (a locked store, which may not download), a set that would mix versions
/// is refused (a `mixed_version` error) instead of planning replacements.
pub fn resolve(
    index: &Value,
    prefs: &Preferences,
    installed: &BTreeMap<String, String>,
    allow_replace: bool,
) -> Result<Resolution, ResolveError> {
    let mut idx = parse_index(index)?;
    if !prefs.share_alike {
        // share-alike packs are opt-in: without it, as if not listed
        idx.packs.retain(|_, p| !p.share_alike);
    }
    let mut why = Why::new();
    let mut gaps = Vec::new();
    location(&idx, prefs, &mut why, &mut gaps)?;
    close(&idx, &mut why, None)?;
    refs(&idx, &mut why, &mut gaps, WORLDVIEW, &view_wishes(prefs))?;
    let wishes = language_wishes(&idx, prefs, &why);
    refs(&idx, &mut why, &mut gaps, NAMES, &wishes)?;
    close(&idx, &mut why, None)?;
    gaps.extend(view_gaps(&idx, prefs, &why));
    let mut optional = Why::new();
    for name in why.keys() {
        // a fallback to a share-alike pack left out is no fallback
        for fb in idx
            .pack(name)
            .fallback
            .iter()
            .filter(|f| idx.packs.contains_key(*f))
        {
            if !why.contains_key(fb) {
                optional
                    .entry(fb.clone())
                    .or_default()
                    .insert(format!("fallback of {name}"));
            }
        }
    }
    close(&idx, &mut optional, Some(&why))?;
    let choices = choices(&idx, &why, installed)?;
    // outside the set, a pack is stale unless it is at the version this release lists it at (or,
    // unlisted, at the release's)
    let current = |name: &str| {
        idx.packs
            .get(name)
            .map_or(idx.version.as_str(), |p| p.version.as_str())
    };
    let stale: Vec<(String, String)> = installed
        .iter()
        .filter(|(n, v)| !why.contains_key(*n) && v.as_str() != current(n))
        .map(|(n, v)| (n.clone(), v.clone()))
        .collect();
    if !allow_replace && (!stale.is_empty() || choices.iter().any(|c| c.action == REPLACE)) {
        let mixed: BTreeSet<&str> = choices
            .iter()
            .filter(|c| c.action == REPLACE)
            .map(|c| c.name.as_str())
            .chain(stale.iter().map(|(n, _)| n.as_str()))
            .collect();
        return Err(ResolveError::mixed(format!(
            "installed pack(s) {} are not the version(s) release {} lists; packs of two data \
             releases can't be used together unless one index lists them, and this store may not \
             replace them",
            mixed.into_iter().collect::<Vec<_>>().join(", "),
            idx.version
        )));
    }
    gaps.sort();
    let optional = self::choices(&idx, &optional, installed)?;
    Ok(Resolution {
        version: idx.version,
        packs: choices,
        optional,
        gaps,
        stale,
    })
}

fn add(why: &mut Why, name: &str, reason: String) {
    why.entry(name.to_owned()).or_default().insert(reason);
}

/// Every pack of a wanted kind that touches a wanted region; world-wide ones always.
fn location(
    idx: &Index,
    prefs: &Preferences,
    why: &mut Why,
    gaps: &mut Vec<Gap>,
) -> Result<(), ResolveError> {
    for kind in &prefs.kinds {
        let packs: Vec<&IndexPack> = idx.packs.values().filter(|p| &p.kind == kind).collect();
        for pack in packs.iter().filter(|p| p.worldwide()) {
            add(why, &pack.name, format!("{kind}: world-wide"));
        }
        for region in &prefs.regions {
            let mut hits = Vec::new();
            for pack in packs.iter().filter(|p| !p.worldwide()) {
                if touches(pack, region)? {
                    hits.push(pack);
                }
            }
            for pack in &hits {
                add(why, &pack.name, format!("{kind}: covers {}", region.describe()));
            }
            if hits.is_empty() && !packs.iter().any(|p| p.worldwide()) {
                let note = instead(idx, why);
                gaps.push(gap("kind", kind, &region.describe(), note));
            }
        }
    }
    Ok(())
}

fn gap(what: &str, value: &str, region: &str, note: String) -> Gap {
    Gap {
        what: what.into(),
        value: value.into(),
        region: region.into(),
        note,
    }
}

fn instead(idx: &Index, why: &Why) -> String {
    let world: Vec<&str> = why
        .keys()
        .filter(|n| {
            let p = idx.pack(n);
            p.worldwide() && p.kind != NAMES && p.kind != WORLDVIEW
        })
        .map(String::as_str)
        .collect();
    if world.is_empty() {
        return "no pack of this kind covers it".into();
    }
    format!(
        "no pack of this kind covers it; answers come from {}",
        world.join(", ")
    )
}

/// Add every pack `requires` reaches, transitively (none in `exclude`).
fn close(idx: &Index, chosen: &mut Why, exclude: Option<&Why>) -> Result<(), ResolveError> {
    let mut todo: Vec<String> = chosen.keys().cloned().collect();
    while let Some(name) = todo.pop() {
        for dep in &idx.pack(&name).requires {
            if exclude.is_some_and(|e| e.contains_key(dep)) {
                continue;
            }
            if !idx.packs.contains_key(dep) {
                return Err(ResolveError::new(format!(
                    "pack {} requires {}, a share-alike pack: set data.share_alike to use it",
                    quote(&name),
                    quote(dep)
                )));
            }
            if !chosen.contains_key(dep) {
                todo.push(dep.clone());
            }
            add(chosen, dep, format!("required by {name}"));
        }
    }
    Ok(())
}

fn every_region(prefs: &Preferences) -> Vec<Region> {
    if prefs.regions.is_empty() {
        vec![Region::Code(COVERS_WORLD.into())]
    } else {
        prefs.regions.clone()
    }
}

fn view_wishes(prefs: &Preferences) -> Vec<(String, Region)> {
    let regions = every_region(prefs);
    let views = prefs.worldviews.iter().filter(|v| *v != DE_FACTO);
    views
        .flat_map(|v| regions.iter().map(move |r| (v.clone(), r.clone())))
        .collect()
}

/// (tag, region) pairs: every requested language over every region, and each operator override
/// over the regions it overlaps.
fn language_wishes(idx: &Index, prefs: &Preferences, why: &Why) -> Vec<(String, Region)> {
    let regions = every_region(prefs);
    let mut wishes: Vec<(String, Region)> = prefs
        .languages
        .iter()
        .filter(|t| *t != LOCAL)
        .flat_map(|t| regions.iter().map(move |r| (t.clone(), r.clone())))
        .collect();
    let touched: BTreeSet<&str> = why
        .keys()
        .map(|n| idx.pack(n))
        .filter(|p| !p.worldwide())
        .flat_map(|p| p.covers.iter().map(String::as_str))
        .collect();
    for (scope, tags) in &prefs.region_languages {
        let relevant = regions.iter().any(|r| match r {
            Region::Code(c) => code_overlap(scope, c),
            Region::BBox(_) => touched.iter().any(|c| code_overlap(scope, c)),
        });
        if relevant {
            let tags = tags.iter().filter(|t| *t != LOCAL);
            wishes.extend(tags.map(|t| (t.clone(), Region::Code(scope.clone()))));
        }
    }
    wishes.sort_by(|a, b| {
        (&a.0, a.1.describe())
            .cmp(&(&b.0, b.1.describe()))
            .then_with(|| a.1.order(&b.1))
    });
    wishes.dedup();
    wishes
}

/// Names (or worldview) packs that answer a wish and whose `requires` (their targets) are all
/// chosen already: they add to location packs, never pull new ones in.
fn refs(
    idx: &Index,
    why: &mut Why,
    gaps: &mut Vec<Gap>,
    kind: &str,
    wishes: &[(String, Region)],
) -> Result<(), ResolveError> {
    let label = if kind == NAMES { "names" } else { "worldview" };
    let packs: Vec<&IndexPack> = idx.packs.values().filter(|p| p.kind == kind).collect();
    for (value, region) in wishes {
        let place = region.describe();
        for pack in &packs {
            let answers = if kind == NAMES {
                pack.languages.iter().any(|h| tag_matches(h, value))
            } else {
                pack.worldviews.iter().any(|h| h == value)
            };
            if !answers || !touches(pack, region)? {
                continue;
            }
            let missing: Vec<&str> = pack
                .requires
                .iter()
                .filter(|r| !why.contains_key(*r))
                .map(String::as_str)
                .collect();
            if !missing.is_empty() {
                let note = format!("{} needs {}, not chosen", pack.name, missing.join(", "));
                gaps.push(gap(label, value, &place, note));
                continue;
            }
            add(why, &pack.name, format!("{label} {value} for {place}"));
        }
        if kind == NAMES && !named(idx, why, value) {
            let note = "no pack has it; names fall back to local and English".to_owned();
            gaps.push(gap("language", value, &place, note));
        }
    }
    Ok(())
}

fn named(idx: &Index, why: &Why, tag: &str) -> bool {
    why.keys()
        .any(|n| idx.pack(n).languages.iter().any(|h| tag_matches(h, tag)))
}

fn view_gaps(idx: &Index, prefs: &Preferences, why: &Why) -> Vec<Gap> {
    let carried: BTreeSet<&String> = why.keys().flat_map(|n| &idx.pack(n).worldviews).collect();
    prefs
        .worldviews
        .iter()
        .filter(|v| *v != DE_FACTO && !carried.contains(v))
        .map(|v| {
            let note = "no chosen pack carries it; answers follow de facto".to_owned();
            gap("worldview", v, COVERS_WORLD, note)
        })
        .collect()
}

/// Dependencies first (Kahn's algorithm over `requires` inside the set), ties broken by class
/// (location, worldview, names), then world-wide before regional, then name.
fn choices(
    idx: &Index,
    chosen: &Why,
    installed: &BTreeMap<String, String>,
) -> Result<Vec<Choice>, ResolveError> {
    let mut waiting: BTreeMap<&str, BTreeSet<&str>> = chosen
        .keys()
        .map(|n| {
            let deps = idx.pack(n).requires.iter().filter(|d| chosen.contains_key(*d));
            (n.as_str(), deps.map(String::as_str).collect())
        })
        .collect();
    let tie = |n: &str| {
        let p = idx.pack(n);
        (p.rank(), !p.worldwide(), n.to_owned())
    };
    let mut out = Vec::with_capacity(waiting.len());
    while !waiting.is_empty() {
        let Some(name) = waiting
            .iter()
            .filter(|(_, d)| d.is_empty())
            .map(|(n, _)| *n)
            .min_by_key(|n| tie(n))
        else {
            let names: Vec<&str> = waiting.keys().copied().collect();
            return Err(ResolveError::new(format!(
                "requires form a cycle among: {}",
                names.join(", ")
            )));
        };
        waiting.remove(name);
        for deps in waiting.values_mut() {
            deps.remove(name);
        }
        let pack = idx.pack(name);
        // a version names one published file (the store checks its hash when it installs), so a
        // pack this release lists from an earlier one is kept, not fetched again
        let action = match installed.get(name) {
            None => DOWNLOAD,
            Some(v) if *v == pack.version => KEEP,
            Some(_) => REPLACE,
        };
        out.push(Choice {
            name: name.to_owned(),
            kind: pack.kind.clone(),
            size_bytes: pack.size_bytes,
            installed_bytes: pack.installed_bytes,
            head_bytes: pack.head_bytes,
            action,
            reasons: chosen[name].iter().cloned().collect(),
        });
    }
    Ok(out)
}
