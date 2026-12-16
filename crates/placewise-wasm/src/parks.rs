//! What the engine's parks read of the park names (`placewise_engine::parks::Names`): the port of
//! `placewise.engine._nearby.parks._names` and `generic_name`, which the Python package computes
//! and hands its engine. Without them no park is answered.

#![forbid(unsafe_code)]

use std::collections::{BTreeMap, BTreeSet};

use placewise_engine::catalog::Catalog;
use placewise_engine::parks::{Names, Parks};
use placewise_pack::{Container, Error};
use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::canonical_combining_class;

/// placewise.constants.parks.GENERIC_NAMES: names that only say what kind of land a park is.
const GENERIC_NAMES: &[&str] = &[
    "park",
    "parks",
    "unknown",
    "unknown park",
    "unnamed",
    "unnamed park",
    "no name",
    "park land",
    "parkland",
    "open space",
    "open space area",
    "municipal open space",
    "city open space",
    "county open space",
    "public open space",
    "common open space",
    "conservation easement",
    "easement",
    "conservation area",
    "conservation land",
    "natural area",
    "nature area",
    "nature preserve",
    "preserve",
    "greenbelt",
    "green belt",
    "greenspace",
    "green space",
    "greenway",
    "municipal park",
    "county park",
    "state park",
    "state forest",
    "recreation area",
    "public land",
    "public access",
    "access area",
    "fishing access",
    "boat launch",
    "boat ramp",
    "wildlife area",
    "wildlife management area",
    "island",
    "playground",
    "tot lot",
    "pocket park",
    "mini park",
    "skate park",
    "dog park",
    "ball field",
    "ball fields",
    "athletic field",
    "athletic fields",
    "vacant land",
    "undeveloped land",
    "unknown open space",
    "town open space",
    "village open space",
    "statewide natural area",
    "statewide wildlife habitat",
    "local forest",
    "forest",
    "nf",
    "wetland",
    "wetlands",
    "habitat",
    "agriculture",
    "rangeland",
    "bird sanctuary",
    "state trust land",
    "state lands",
    "water district lands",
    "department of transportation area",
    "nc land and water fund project",
    "nc land and water fund conservation agreement",
];

/// Python's `str.casefold()`: lower case, with the full case foldings lower case lacks (ß, ẞ:
/// "ss"; final sigma: σ).
fn casefold(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            'ß' | 'ẞ' => out.push_str("ss"),
            'ς' => out.push('σ'),
            _ => out.extend(c.to_lowercase()),
        }
    }
    out
}

/// placewise.engine.naming.rules.fold: case and accents ignored, trimmed.
pub fn fold(name: &str) -> String {
    if name.is_ascii() {
        return name.to_ascii_lowercase().trim().to_string();
    }
    let bare: String = name
        .nfkd()
        .filter(|&c| canonical_combining_class(c) == 0)
        .collect();
    casefold(&bare).trim().to_string()
}

fn spaced(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Whether a park name only says what kind of land it is ("Open Space", "Unknown Park").
pub fn generic_name(name: &str) -> bool {
    let text = if name.is_ascii() {
        name.to_string()
    } else {
        fold(name)
    };
    GENERIC_NAMES.contains(&casefold(&spaced(&text)).as_str())
}

fn folded(name: &str) -> String {
    spaced(&fold(name))
}

/// The park names, per park layer in [`Parks::layers`]' order.
pub struct ParkNames {
    named: Vec<Vec<bool>>,
    rows: Vec<Vec<i64>>,
    ids: Vec<Vec<i64>>,
}

impl ParkNames {
    pub fn new<C: Container>(cat: &Catalog<C>, parks: &Parks) -> Result<Self, Error> {
        let mut columns = Vec::new();
        for pl in &parks.layers {
            let names = cat.strs_or_empty(pl.layer, "name")?;
            let values: Vec<String> = (0..names.len()).map(|r| names.get(r).to_string()).collect();
            let aliases = if cat.has_field(pl.layer, "aliases") && !pl.point {
                let a = cat.strs_or_empty(pl.layer, "aliases")?;
                Some((0..a.len()).map(|r| a.get(r).to_string()).collect::<Vec<_>>())
            } else {
                None
            };
            columns.push((values, aliases, pl.point));
        }
        // the folded names of the point parks, numbered in the order of their sorted distinct
        // values (as np.unique gives them), layer by layer
        let mut vocab: BTreeMap<String, i64> = BTreeMap::new();
        for (values, _, point) in &columns {
            if *point {
                let distinct: BTreeSet<&str> = values.iter().map(String::as_str).collect();
                for v in distinct {
                    let n = vocab.len() as i64;
                    vocab.entry(folded(v)).or_insert(n);
                }
            }
        }
        let mut out = Self {
            named: Vec::new(),
            rows: Vec::new(),
            ids: Vec::new(),
        };
        for (values, aliases, point) in &columns {
            let mut generic: BTreeMap<&str, bool> = BTreeMap::new();
            let mut by_value: BTreeMap<&str, i64> = BTreeMap::new();
            let mut pairs: Vec<(i64, i64)> = Vec::new();
            let mut named = Vec::with_capacity(values.len());
            for (row, v) in values.iter().enumerate() {
                let g = *generic.entry(v).or_insert_with(|| generic_name(v));
                named.push(!g);
                let id = *by_value.entry(v).or_insert_with(|| {
                    if *point || !v.is_empty() {
                        vocab.get(&folded(v)).copied().unwrap_or(-1)
                    } else {
                        -1
                    }
                });
                if id >= 0 {
                    pairs.push((row as i64, id));
                }
            }
            if let Some(aliases) = aliases {
                let mut by_text: BTreeMap<&str, Vec<i64>> = BTreeMap::new();
                for (row, text) in aliases.iter().enumerate() {
                    let found = by_text.entry(text).or_insert_with(|| {
                        let set: BTreeSet<i64> = text
                            .split('|')
                            .filter(|a| !a.is_empty())
                            .filter_map(|a| vocab.get(&folded(a)).copied())
                            .collect();
                        set.into_iter().collect()
                    });
                    pairs.extend(found.iter().map(|&k| (row as i64, k)));
                }
            }
            // a stable sort by row: each row's name first, then its aliases'
            pairs.sort_by_key(|&(r, _)| r);
            out.named.push(named);
            out.rows.push(pairs.iter().map(|p| p.0).collect());
            out.ids.push(pairs.iter().map(|p| p.1).collect());
        }
        Ok(out)
    }

    pub fn names(&self) -> Names<'_> {
        Names {
            named: self.named.iter().map(|v| &v[..]).collect(),
            keys: self
                .rows
                .iter()
                .zip(&self.ids)
                .map(|(r, i)| (&r[..], &i[..]))
                .collect(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn folds_case_and_accents() {
        assert_eq!(fold("  Parc Régional "), "parc regional");
        assert_eq!(fold("Straße"), "strasse");
        assert_eq!(folded("Zuid  Kennemerland"), "zuid kennemerland");
    }

    #[test]
    fn generic_names() {
        assert!(generic_name("Open  Space"));
        assert!(generic_name("UNKNOWN PARK"));
        assert!(!generic_name("Yosemite National Park"));
        assert!(!generic_name(""));
    }
}
