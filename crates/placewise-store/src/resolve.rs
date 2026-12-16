//! Coverage resolution: which packs serve a set of countries and kinds, and the packs those
//! require, in install order (each after what it requires).
//!
//! This is the store's half of the pack resolver (#21). Schema 3 extends the inputs (languages,
//! ISO 3166-2 regions, bboxes, worldviews) and lists `fallback` packs as optional; the shape stays
//! a function of the index and what's installed.

use std::collections::BTreeSet;

use crate::Index;
use crate::consts::KIND_BASE;

/// What a caller wants answers for.
#[derive(Clone, Copy, Debug)]
pub struct Want<'a> {
    /// Alpha-2 codes of the countries the caller's points are in.
    pub countries: &'a BTreeSet<String>,
    /// Pack kinds wanted (`country`, `parks` ...). `base` is never planned: the world pack is
    /// installed on first use, not on demand.
    pub kinds: &'a BTreeSet<String>,
    /// Only these packs (those the caller can read), if given.
    pub usable: Option<&'a BTreeSet<String>>,
    /// Plan for every country, not just `countries`.
    pub everywhere: bool,
    /// The caller opted in to share-alike (`-sa`, ODbL) packs (`data.share_alike`). Without it
    /// none is ever planned; with it they are planned like any other pack of their kind, and
    /// count as usable (the engine reads their `admin2` and `admin3` layers generically).
    pub share_alike: bool,
}

/// The packs not yet `installed` that would add answers the caller wants: those of the wanted
/// kinds serving one of the countries (or the whole world), each preceded by the packs it
/// requires that aren't installed either. Share-alike packs only when `want.share_alike`.
/// Deterministic: candidates are taken in name order.
pub fn plan(index: &Index, installed: &BTreeSet<String>, want: &Want<'_>) -> Vec<String> {
    let mut out = Vec::new();
    for name in index.names() {
        let Some(entry) = index.get(name) else {
            continue;
        };
        let cov = &entry.coverage;
        if cov.share_alike && !want.share_alike {
            continue;
        }
        if cov.kind != KIND_BASE
            && want.kinds.contains(&cov.kind)
            && (cov.share_alike || want.usable.is_none_or(|u| u.contains(name)))
            && (want.everywhere || cov.serves(want.countries))
        {
            add(index, installed, name, &mut Vec::new(), &mut out);
        }
    }
    out
}

/// `names` and everything they require, transitively, each after what it requires; packs
/// already `installed` are left out. A name the index doesn't offer is left out too (installing
/// it is what reports that). Cycles are cut where they close.
pub fn with_requires(index: &Index, names: &[&str], installed: &BTreeSet<String>) -> Vec<String> {
    let mut out = Vec::new();
    for name in names {
        add(index, installed, name, &mut Vec::new(), &mut out);
    }
    out
}

fn add(
    index: &Index,
    installed: &BTreeSet<String>,
    name: &str,
    path: &mut Vec<String>,
    out: &mut Vec<String>,
) {
    if out.iter().any(|n| n == name) || installed.contains(name) || path.iter().any(|n| n == name) {
        return;
    }
    let Some(entry) = index.get(name) else {
        return;
    };
    path.push(name.to_owned());
    for required in &entry.coverage.requires {
        add(index, installed, required, path, out);
    }
    path.pop();
    out.push(name.to_owned());
}
