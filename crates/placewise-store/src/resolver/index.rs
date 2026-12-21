//! index-v3.json as the resolver reads it (docs/pack-format.md, "index-v3.json"): per pack, what it
//! covers and needs, without opening anything. Parsing checks that every pack is of the index's
//! release or an earlier one (a pack that didn't change is listed again with the release it was
//! published in) and that every `requires` and `fallback` names a pack it lists.

use std::collections::BTreeMap;

use serde_json::Value;

use super::{ResolveError, quote};

pub(crate) const INDEX_SCHEMA: f64 = 3.0;
pub(crate) const NAMES: &str = "names";
pub(crate) const WORLDVIEW: &str = "worldview";
pub(crate) const COVERS_WORLD: &str = "*";
const SHARE_ALIKE_SUFFIX: &str = "-sa";

/// One pack of the index.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct IndexPack {
    pub name: String,
    /// The release it was published in: the index's, or an earlier one.
    pub version: String,
    pub kind: String,
    /// Sorted, without duplicates.
    pub covers: Vec<String>,
    /// South, west, north, east.
    pub bbox: Option<[f64; 4]>,
    /// BCP-47 tags, sorted.
    pub languages: Vec<String>,
    /// Sorted, without duplicates.
    pub worldviews: Vec<String>,
    /// In order, without duplicates.
    pub requires: Vec<String>,
    /// In order, without duplicates.
    pub fallback: Vec<String>,
    pub size_bytes: u64,
    pub installed_bytes: u64,
    pub head_bytes: u64,
    /// `-sa` (ODbL): chosen only when the preferences opt in.
    pub share_alike: bool,
}

impl IndexPack {
    pub(crate) fn worldwide(&self) -> bool {
        self.covers.iter().any(|c| c == COVERS_WORLD)
    }

    /// Location packs first, then worldview packs, then names packs: the order ties break in.
    pub(crate) fn rank(&self) -> u8 {
        match self.kind.as_str() {
            WORLDVIEW => 1,
            NAMES => 2,
            _ => 0,
        }
    }
}

/// A parsed index-v3.json: one release, its packs (of it and earlier ones) by name.
#[derive(Clone, Debug)]
pub(crate) struct Index {
    pub version: String,
    pub packs: BTreeMap<String, IndexPack>,
}

impl Index {
    pub(crate) fn pack(&self, name: &str) -> &IndexPack {
        &self.packs[name]
    }
}

pub(crate) fn parse_index(doc: &Value) -> Result<Index, ResolveError> {
    let schema = doc.get("schema").and_then(Value::as_f64);
    if !doc.is_object() || schema != Some(INDEX_SCHEMA) {
        return Err(ResolveError::new("not an index-v3.json: schema must be 3"));
    }
    let version = match doc.get("version") {
        Some(Value::String(v)) if !v.is_empty() => v.clone(),
        _ => return Err(ResolveError::new("index-v3.json has no version")),
    };
    let Some(Value::Object(entries)) = doc.get("packs") else {
        return Err(ResolveError::new("index-v3.json has no packs"));
    };
    let sorted: BTreeMap<&String, &Value> = entries.iter().collect();
    let mut packs = BTreeMap::new();
    for (name, entry) in sorted {
        let Value::Object(fields) = entry else {
            return Err(ResolveError::new(format!(
                "pack {} must be an object",
                quote(name)
            )));
        };
        // the release the pack was published in: this one, or an earlier one it is listed again from
        let published = match fields.get("version") {
            None => version.clone(),
            Some(Value::String(v)) if !v.is_empty() && release_key(v) <= release_key(&version) => v.clone(),
            Some(v) => {
                let shown = v.as_str().map_or_else(|| v.to_string(), str::to_owned);
                return Err(ResolveError::new(format!(
                    "index-v3.json {version} lists pack {} at {shown}; an index lists packs of its \
                     own release and earlier ones",
                    quote(name)
                )));
            }
        };
        let mut found = pack(name, entry)?;
        found.version = published;
        packs.insert(name.clone(), found);
    }
    for pack in packs.values() {
        let missing: Vec<&str> = pack
            .requires
            .iter()
            .chain(&pack.fallback)
            .filter(|n| !packs.contains_key(*n))
            .map(String::as_str)
            .collect();
        if !missing.is_empty() {
            return Err(ResolveError::new(format!(
                "pack {} refers to pack(s) the index lacks: {}",
                quote(&pack.name),
                missing.join(", ")
            )));
        }
    }
    Ok(Index { version, packs })
}

/// A CalVer's order: "2026.12.10" after "2026.12.2" and "2026.12.1" after "2026.12" (the store's
/// `version_key`, which this pure module can't use).
pub(crate) fn release_key(version: &str) -> Vec<u64> {
    version.split('.').map(|p| p.parse().unwrap_or(0)).collect()
}

fn pack(name: &str, entry: &Value) -> Result<IndexPack, ResolveError> {
    let bad = |what: &str| ResolveError::new(format!("pack {}: {what}", quote(name)));
    let strings = |key: &str| -> Result<Vec<String>, ResolveError> {
        match entry.get(key) {
            None => Ok(Vec::new()),
            Some(Value::Array(items)) => items
                .iter()
                .map(|v| v.as_str().map(str::to_owned))
                .collect::<Option<Vec<_>>>()
                .ok_or_else(|| bad(&format!("{key} must be a list of strings"))),
            Some(_) => Err(bad(&format!("{key} must be a list of strings"))),
        }
    };
    let size = |key: &str| -> Result<u64, ResolveError> {
        match entry.get(key) {
            None => Ok(0),
            Some(v) => v
                .as_u64()
                .ok_or_else(|| bad(&format!("{key} must be a whole number of bytes"))),
        }
    };
    let Some(kind) = entry.get("kind").and_then(Value::as_str) else {
        return Err(ResolveError::new(format!("pack {} has no kind", quote(name))));
    };
    let languages = match entry.get("languages") {
        None => Vec::new(),
        Some(Value::Object(tags)) => {
            let mut tags: Vec<String> = tags.keys().cloned().collect();
            tags.sort();
            tags
        }
        Some(_) => return Err(bad("languages must map tags to entry counts")),
    };
    let bbox = match entry.get("bbox") {
        None | Some(Value::Null) => None,
        Some(Value::Array(v)) if v.len() == 4 => {
            let nums: Option<Vec<f64>> = v.iter().map(Value::as_f64).collect();
            let nums = nums.ok_or_else(|| bad("bbox is [south, west, north, east]"))?;
            Some([nums[0], nums[1], nums[2], nums[3]])
        }
        Some(_) => return Err(bad("bbox is [south, west, north, east]")),
    };
    let set = |mut v: Vec<String>| {
        v.sort();
        v.dedup();
        v
    };
    let ordered = |v: Vec<String>| {
        let mut out: Vec<String> = Vec::with_capacity(v.len());
        for s in v {
            if !out.contains(&s) {
                out.push(s);
            }
        }
        out
    };
    Ok(IndexPack {
        name: name.to_owned(),
        version: String::new(),
        kind: kind.to_owned(),
        covers: set(strings("covers")?),
        bbox,
        languages,
        worldviews: set(strings("worldviews")?),
        requires: ordered(strings("requires")?),
        fallback: ordered(strings("fallback")?),
        size_bytes: size("size_bytes")?,
        installed_bytes: size("installed_bytes")?,
        head_bytes: size("head_bytes")?,
        share_alike: name.ends_with(SHARE_ALIKE_SUFFIX)
            || entry.get("share_alike") == Some(&Value::Bool(true)),
    })
}
