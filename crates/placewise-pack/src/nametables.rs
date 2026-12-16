//! Names tables (docs/pack-format.md, "Names tables"): every name of a layer's features with its
//! language, kind and source. A location pack keys them by row (`names/start`, with each row's
//! policy region in `names/region`); a names pack keys them by the target feature's `fid`.
//!
//! Tables are read whole and kept owned, so whoever holds one (an engine's lazily built index)
//! needs no borrow of the pack.

use std::collections::BTreeMap;
use std::ops::Range;

use serde_json::Value;
use sha2::{Digest, Sha256};

use crate::container::{Container, ContainerExt};
use crate::error::Error;

/// The manifest's `names` object (with the top-level `targets` of a names pack).
#[derive(Debug, Clone, Default, PartialEq)]
pub struct NamesMeta {
    pub format: u64,
    pub tags: Vec<String>,
    pub kinds: Vec<String>,
    pub sources: Vec<String>,
    /// ISO codes; index 0 is `""` (no region)
    pub regions: Vec<String>,
    /// region -> its local-use languages, in order
    pub policy: BTreeMap<String, Vec<String>>,
    /// layers with a table -> entries
    pub layers: BTreeMap<String, u64>,
    /// a names pack's layers -> the pack whose features they name (empty for a location pack)
    pub targets: BTreeMap<String, String>,
    /// decision id -> status when built
    pub decisions: BTreeMap<String, String>,
}

/// The kinds, in the spec's order.
pub const NAME_KINDS: [&str; 6] = [
    "official",
    "local",
    "alias",
    "transliteration",
    "former",
    "abbreviation",
];

fn strings(v: Option<&Value>) -> Vec<String> {
    v.and_then(Value::as_array)
        .map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect())
        .unwrap_or_default()
}

impl NamesMeta {
    /// The names metadata of a manifest (`pack.json` of either schema), None when it has none.
    pub fn parse(manifest: &Value) -> Result<Option<Self>, Error> {
        let Some(names) = manifest.get("names") else {
            return Ok(None);
        };
        let bad = |m: &str| Error::Format(format!("manifest names: {m}"));
        let format = names.get("format").and_then(Value::as_u64).unwrap_or(0);
        if format != 1 {
            return Err(bad(&format!("format {format} is not supported")));
        }
        let obj_map = |key: &str| names.get(key).and_then(Value::as_object);
        let policy = obj_map("policy")
            .map(|m| m.iter().map(|(k, v)| (k.clone(), strings(Some(v)))).collect())
            .unwrap_or_default();
        let layers = obj_map("layers")
            .map(|m| {
                m.iter()
                    .map(|(k, v)| (k.clone(), v.get("entries").and_then(Value::as_u64).unwrap_or(0)))
                    .collect()
            })
            .unwrap_or_default();
        let decisions = obj_map("decisions")
            .map(|m| {
                m.iter()
                    .map(|(k, v)| (k.clone(), v.as_str().unwrap_or("").to_string()))
                    .collect()
            })
            .unwrap_or_default();
        let targets = manifest
            .get("targets")
            .and_then(Value::as_object)
            .map(|m| {
                m.iter()
                    .filter_map(|(k, v)| v.as_str().map(|s| (k.clone(), s.to_string())))
                    .collect()
            })
            .unwrap_or_default();
        let mut regions = strings(names.get("regions"));
        if regions.is_empty() {
            regions.push(String::new());
        }
        Ok(Some(Self {
            format,
            tags: strings(names.get("tags")),
            kinds: strings(names.get("kinds")),
            sources: strings(names.get("sources")),
            regions,
            policy,
            layers,
            targets,
            decisions,
        }))
    }

    /// Whether the tables are a names pack's (keyed by fid).
    pub fn is_names_pack(&self) -> bool {
        !self.targets.is_empty()
    }
}

/// A feature's stable fid (docs/pack-format.md, "Stable feature ids"): the first 8 bytes,
/// big-endian, of the SHA-256 of its UTF-8 id.
pub fn fid_of(id: &str) -> u64 {
    let d = Sha256::digest(id.as_bytes());
    u64::from_be_bytes(d[..8].try_into().expect("8 bytes"))
}

/// How a table's entries are found.
#[derive(Debug, Clone, PartialEq)]
enum Key {
    /// a location pack's: row r's entries are `start[r]..start[r + 1]`
    Rows { start: Vec<u32>, region: Vec<u16> },
    /// a names pack's: each entry's fid, ascending
    Fids(Vec<u64>),
}

/// One name of a feature.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NameEntry<'t> {
    pub text: &'t str,
    pub tag: &'t str,
    pub kind: &'t str,
    pub source: &'t str,
}

/// One layer's names table, owned.
#[derive(Debug, Clone, PartialEq)]
pub struct NamesTable {
    key: Key,
    tag: Vec<u16>,
    text: Vec<u32>,
    kind: Vec<u8>,
    source: Vec<u8>,
    strings: Vec<u8>,
    tags: Vec<String>,
    kinds: Vec<String>,
    sources: Vec<String>,
    regions: Vec<String>,
}

impl NamesTable {
    /// Layer `layer`'s table in container `c` described by `meta`, None when the layer has none.
    /// `rows`: the layer's row count (location tables; None for a names pack).
    pub fn open(
        c: &dyn Container,
        meta: &NamesMeta,
        layer: &str,
        rows: Option<u64>,
    ) -> Result<Option<Self>, Error> {
        let path = |s: &str| format!("{layer}/names/{s}");
        let Some(strings) = c.blob(&path("strings"))? else {
            return Ok(None);
        };
        let tag = c.vector::<u16>(&path("tag"), None)?.into_owned();
        let e = tag.len() as u64;
        let text = c.vector::<u32>(&path("text"), Some(e))?.into_owned();
        let kind = c.vector::<u8>(&path("kind"), Some(e))?.into_owned();
        let source = c.vector::<u8>(&path("source"), Some(e))?.into_owned();
        let key = if meta.is_names_pack() {
            Key::Fids(c.vector::<u64>(&path("fid"), Some(e))?.into_owned())
        } else {
            let start = c.vector::<u32>(&path("start"), rows.map(|n| n + 1))?.into_owned();
            let n = start.len().saturating_sub(1) as u64;
            let region = c.vector::<u16>(&path("region"), Some(n))?.into_owned();
            if start.last().copied().map(u64::from) != Some(e) {
                return Err(Error::Format(format!("{}: does not end at {e}", path("start"))));
            }
            Key::Rows { start, region }
        };
        let t = Self {
            key,
            tag,
            text,
            kind,
            source,
            strings: strings.into_owned(),
            tags: meta.tags.clone(),
            kinds: meta.kinds.clone(),
            sources: meta.sources.clone(),
            regions: meta.regions.clone(),
        };
        t.check(layer)?;
        Ok(Some(t))
    }

    fn check(&self, layer: &str) -> Result<(), Error> {
        let bad = |m: String| Error::Format(format!("{layer}/names: {m}"));
        if self.tag.iter().any(|&t| usize::from(t) >= self.tags.len()) {
            return Err(bad("a tag outside the manifest's tags".into()));
        }
        if self.text.iter().any(|&o| o as usize >= self.strings.len()) {
            return Err(bad("a text offset outside the strings".into()));
        }
        match &self.key {
            Key::Rows { start, region } => {
                if start.windows(2).any(|w| w[0] > w[1]) {
                    return Err(bad("start is not ascending".into()));
                }
                if region.iter().any(|&r| usize::from(r) >= self.regions.len()) {
                    return Err(bad("a region outside the manifest's regions".into()));
                }
            }
            Key::Fids(f) => {
                if f.windows(2).any(|w| w[0] > w[1]) {
                    return Err(bad("fid is not ascending".into()));
                }
            }
        }
        Ok(())
    }

    /// Number of entries.
    pub fn len(&self) -> usize {
        self.tag.len()
    }

    pub fn is_empty(&self) -> bool {
        self.tag.is_empty()
    }

    /// Whether it is a names pack's table (keyed by fid).
    pub fn by_fid(&self) -> bool {
        matches!(self.key, Key::Fids(_))
    }

    /// Row r's entries (a location table; empty for a names pack's or a row out of range).
    pub fn row(&self, r: usize) -> Range<usize> {
        match &self.key {
            Key::Rows { start, .. } if r + 1 < start.len() => start[r] as usize..start[r + 1] as usize,
            _ => 0..0,
        }
    }

    /// Row r's policy region (`""`: none, or a names pack's table).
    pub fn region(&self, r: usize) -> &str {
        match &self.key {
            Key::Rows { region, .. } => region
                .get(r)
                .and_then(|&i| self.regions.get(usize::from(i)))
                .map_or("", String::as_str),
            Key::Fids(_) => "",
        }
    }

    /// The run of entries of feature `fid` (a names pack's table; empty for a location table).
    pub fn fid_run(&self, fid: u64) -> Range<usize> {
        match &self.key {
            Key::Fids(f) => {
                let lo = f.partition_point(|&x| x < fid);
                let hi = lo + f[lo..].partition_point(|&x| x == fid);
                lo..hi
            }
            Key::Rows { .. } => 0..0,
        }
    }

    /// Entry e.
    pub fn entry(&self, e: usize) -> NameEntry<'_> {
        let at = self.text[e] as usize;
        let end = self.strings[at..]
            .iter()
            .position(|&b| b == 0)
            .map_or(self.strings.len(), |n| at + n);
        let text = core::str::from_utf8(&self.strings[at..end]).unwrap_or("");
        NameEntry {
            text,
            tag: pick(&self.tags, usize::from(self.tag[e])),
            kind: pick(&self.kinds, usize::from(self.kind[e])),
            source: pick(&self.sources, usize::from(self.source[e])),
        }
    }

    /// The entries in `range`.
    pub fn entries(&self, range: Range<usize>) -> impl Iterator<Item = NameEntry<'_>> + '_ {
        range.map(|e| self.entry(e))
    }
}

fn pick(list: &[String], i: usize) -> &str {
    list.get(i).map_or("", String::as_str)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fid_is_sha256_prefix() {
        // the fid of "iso:FR": SHA-256's first 8 bytes, big-endian
        let d = Sha256::digest(b"iso:FR");
        assert_eq!(fid_of("iso:FR"), u64::from_be_bytes(d[..8].try_into().unwrap()));
        assert_ne!(fid_of("iso:FR"), fid_of("iso:DE"));
    }

    #[test]
    fn parses_meta() {
        let m = serde_json::json!({"targets": {"cities": "world"}, "names": {
            "format": 1, "tags": ["en", "fr"], "kinds": NAME_KINDS, "sources": ["cldr"],
            "regions": ["", "FR"], "policy": {"FR": ["fr"]},
            "layers": {"cities": {"entries": 3}}, "decisions": {"0005": "proposed"}}});
        let meta = NamesMeta::parse(&m).unwrap().unwrap();
        assert!(meta.is_names_pack());
        assert_eq!(meta.policy["FR"], ["fr"]);
        assert_eq!(meta.layers["cities"], 3);
        assert!(NamesMeta::parse(&serde_json::json!({})).unwrap().is_none());
        assert!(NamesMeta::parse(&serde_json::json!({"names": {"format": 2}})).is_err());
    }
}
