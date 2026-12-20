//! What a pack covers: its kind (base, country, parks, water, notable, postal, towns), the
//! countries it serves (ISO 3166-1 alpha-2, or `*` for world-wide), the packs it needs beside it
//! and its size once installed. Releases write these into `index.json`; for an index or
//! `pack.json` that predates them, the pack's name and layers say the same (docs/pack-format-schema2.md,
//! "Index").

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use crate::consts::{
    COVERS_WORLD, KIND_BASE, KIND_COUNTRY, KIND_NOTABLE, KIND_OTHER, KIND_PARKS, KIND_POSTAL, KIND_TOWNS,
    KIND_WATER,
};
use crate::countries::alpha2;

const WORLD: &str = "world";
const SHARE_ALIKE_SUFFIX: &str = "-sa";
const POLYGON_PARKS_PREFIX: &str = "parks_";

/// Whether a pack's name marks it share-alike (`<name>-sa`).
pub fn is_share_alike(name: &str) -> bool {
    name.ends_with(SHARE_ALIKE_SUFFIX)
}

/// A suffix after `<country>-` or `world-` naming the kind.
fn suffix_kind(suffix: &str) -> Option<&'static str> {
    let one = |s: &str| match s {
        "parks" => Some(KIND_PARKS),
        "water" => Some(KIND_WATER),
        "notable" => Some(KIND_NOTABLE),
        "zip" | "postal" | "postcodes" => Some(KIND_POSTAL),
        "towns" => Some(KIND_TOWNS),
        _ => None,
    };
    one(suffix).or_else(|| one(suffix.split('-').next().unwrap_or("")))
}

fn layer_kind<'a>(layers: impl IntoIterator<Item = &'a str>) -> Option<&'static str> {
    layers.into_iter().find_map(|layer| {
        if layer.starts_with(POLYGON_PARKS_PREFIX) {
            return Some(KIND_PARKS);
        }
        match layer {
            "parks" | "park_points" => Some(KIND_PARKS),
            "marine" | "lakes" | "reservoirs" | "rivers" => Some(KIND_WATER),
            "notable" => Some(KIND_NOTABLE),
            "zcta" | "postal" => Some(KIND_POSTAL),
            "towns" => Some(KIND_TOWNS),
            _ => None,
        }
    })
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Coverage {
    pub kind: String,
    /// Alpha-2 codes, sorted; `["*"]` world-wide; empty when unknown.
    pub covers: Vec<String>,
    /// Pack names installed before this one, in order.
    pub requires: Vec<String>,
    /// On disk once unpacked; `None` when the index doesn't say.
    pub installed_bytes: Option<u64>,
    /// Share-alike data (OpenStreetMap, ODbL): the name ends in `-sa`, or the entry or manifest
    /// says `share_alike: true`. Opt-in only (docs/share-alike.md).
    pub share_alike: bool,
}

impl Coverage {
    pub fn worldwide(&self) -> bool {
        self.covers.iter().any(|c| c == COVERS_WORLD)
    }

    /// Whether the pack has data for any of `countries` (alpha-2 codes).
    pub fn serves(&self, countries: &BTreeSet<String>) -> bool {
        self.worldwide() || self.covers.iter().any(|c| countries.contains(c))
    }

    /// From the pack's name and layers alone.
    pub fn from_name<'a>(name: &str, layers: impl IntoIterator<Item = &'a str>) -> Self {
        let base = name.strip_suffix(SHARE_ALIKE_SUFFIX).unwrap_or(name);
        let (head, suffix) = base.split_once('-').unwrap_or((base, ""));
        let country = alpha2(head);
        let (kind, covers) = if base == WORLD {
            (KIND_BASE, vec![COVERS_WORLD.to_owned()])
        } else if let (Some(c), "") = (country, suffix) {
            (KIND_COUNTRY, vec![c.to_owned()])
        } else {
            let covers = if head == WORLD {
                vec![COVERS_WORLD.to_owned()]
            } else {
                country.map(|c| vec![c.to_owned()]).unwrap_or_default()
            };
            let kind = suffix_kind(suffix)
                .or_else(|| layer_kind(layers))
                .unwrap_or(KIND_OTHER);
            (kind, covers)
        };
        let requires = if kind == KIND_POSTAL && country.is_some() {
            vec![head.to_owned()]
        } else {
            Vec::new()
        };
        Self {
            kind: kind.to_owned(),
            covers,
            requires,
            installed_bytes: None,
            share_alike: is_share_alike(name),
        }
    }

    /// From a pack's `pack.json`: the fields it carries win, the rest comes from the name and
    /// the layers it lists; the installed size is its files' sizes plus `manifest_bytes` (the
    /// size of `pack.json` itself). A field of the wrong type is an error naming it.
    pub fn from_manifest(
        name: &str,
        manifest: &Map<String, Value>,
        manifest_bytes: u64,
    ) -> Result<Self, String> {
        let layers: Vec<&str> = match manifest.get("layers") {
            Some(Value::Array(a)) => a.iter().filter_map(Value::as_str).collect(),
            _ => Vec::new(),
        };
        let derived = Self::from_name(name, layers);
        let installed = match manifest.get("files") {
            Some(Value::Object(files)) => Some(
                manifest_bytes
                    + files
                        .values()
                        .filter_map(|f| f.get("size").and_then(Value::as_u64))
                        .sum::<u64>(),
            ),
            _ => None,
        };
        Ok(Self {
            installed_bytes: installed,
            ..overlay(manifest, derived)?
        })
    }

    /// From an index entry, falling back to the name for fields it lacks.
    pub fn from_entry(name: &str, entry: &Map<String, Value>) -> Result<Self, String> {
        let installed = match entry.get("installed_bytes") {
            None | Some(Value::Null) => None,
            Some(v) => Some(
                v.as_u64()
                    .ok_or("installed_bytes must be a whole number of bytes")?,
            ),
        };
        Ok(Self {
            installed_bytes: installed,
            ..overlay(entry, Self::from_name(name, []))?
        })
    }
}

/// `derived`, with the kind, covers and requires `doc` names.
fn overlay(doc: &Map<String, Value>, derived: Coverage) -> Result<Coverage, String> {
    let kind = match doc.get("kind") {
        None | Some(Value::Null) => derived.kind,
        Some(Value::String(s)) => s.clone(),
        Some(_) => return Err("kind must be a string".into()),
    };
    let covers = match strings(doc, "covers")? {
        None => derived.covers,
        Some(v) => v.into_iter().collect::<BTreeSet<_>>().into_iter().collect(),
    };
    let requires = match strings(doc, "requires")? {
        None => derived.requires,
        Some(v) => {
            let mut out: Vec<String> = Vec::new();
            for name in v {
                if !out.contains(&name) {
                    out.push(name);
                }
            }
            out
        }
    };
    let share_alike = match doc.get("share_alike") {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(_) => return Err("share_alike must be true or false".into()),
    };
    Ok(Coverage {
        kind,
        covers,
        requires,
        installed_bytes: derived.installed_bytes,
        share_alike: derived.share_alike || share_alike,
    })
}

pub(crate) fn strings(doc: &Map<String, Value>, key: &str) -> Result<Option<Vec<String>>, String> {
    match doc.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Array(a)) => a
            .iter()
            .map(|v| v.as_str().map(str::to_owned))
            .collect::<Option<Vec<_>>>()
            .map(Some)
            .ok_or_else(|| format!("{key} must be a list of strings")),
        Some(_) => Err(format!("{key} must be a list of strings")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cov(name: &str) -> (String, Vec<String>, Vec<String>) {
        let c = Coverage::from_name(name, []);
        (c.kind, c.covers, c.requires)
    }

    fn v(items: &[&str]) -> Vec<String> {
        items.iter().map(|s| (*s).to_owned()).collect()
    }

    #[test]
    fn from_the_name() {
        assert_eq!(cov("world"), ("base".into(), v(&["*"]), v(&[])));
        assert_eq!(cov("usa"), ("country".into(), v(&["US"]), v(&[])));
        assert_eq!(cov("us"), ("country".into(), v(&["US"]), v(&[])));
        assert_eq!(cov("usa-parks-local"), ("parks".into(), v(&["US"]), v(&[])));
        assert_eq!(cov("usa-zip"), ("postal".into(), v(&["US"]), v(&["usa"])));
        assert_eq!(cov("world-postal"), ("postal".into(), v(&["*"]), v(&[])));
        assert_eq!(cov("world-notable-sa"), ("notable".into(), v(&["*"]), v(&[])));
        assert_eq!(cov("eur-parks"), ("parks".into(), v(&[]), v(&[])));
        assert_eq!(
            Coverage::from_name("mystery", ["cities", "parks_national"]).kind,
            "parks"
        );
        assert_eq!(Coverage::from_name("mystery", ["cities"]).kind, "other");
    }

    #[test]
    fn share_alike_by_name_or_entry() {
        assert!(Coverage::from_name("rus-sa", []).share_alike);
        assert!(!Coverage::from_name("rus", []).share_alike);
        let mut entry = Map::new();
        entry.insert("share_alike".into(), Value::Bool(true));
        assert!(Coverage::from_entry("odd", &entry).unwrap().share_alike);
        entry.insert("share_alike".into(), Value::from(1));
        assert!(Coverage::from_entry("odd", &entry).is_err());
    }

    #[test]
    fn entries_win_and_are_checked() {
        let entry: Value = serde_json::json!({"kind": "postal", "covers": ["US", "PR", "US"],
                                              "requires": ["usa", "usa"], "installed_bytes": 9});
        let c = Coverage::from_entry("usa-zip", entry.as_object().unwrap()).unwrap();
        assert_eq!(
            (c.covers, c.requires, c.installed_bytes),
            (v(&["PR", "US"]), v(&["usa"]), Some(9))
        );
        for (bad, field) in [
            (serde_json::json!({"covers": "US"}), "covers"),
            (serde_json::json!({"kind": 3}), "kind"),
            (serde_json::json!({"installed_bytes": -1}), "installed_bytes"),
            (serde_json::json!({"installed_bytes": true}), "installed_bytes"),
        ] {
            let e = Coverage::from_entry("usa", bad.as_object().unwrap()).unwrap_err();
            assert!(e.contains(field), "{e}");
        }
    }
}
