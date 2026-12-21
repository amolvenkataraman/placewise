//! The name index forward search reads (docs/pack-format-schema2.md, "Name index"): key tables with
//! exact and prefix lookup, the entries, ids by binary search, and the trigram postings.
//!
//! Keys are looked up as given: normalising text (`city_key`, `key`) is the caller's.

use std::borrow::Cow;
use std::ops::Range;

use serde_json::Value;

use crate::container::{Container, ContainerExt};
use crate::error::Error;
use crate::layer::Layer;

const DIR: &str = "names";
const FORMAT: u64 = 1;

/// Sorted keys (UTF-8 byte order) and each key's range of entries.
pub struct KeyTable<'a> {
    blob: Cow<'a, [u8]>,
    idx: Cow<'a, [i32]>,
    start: Cow<'a, [i32]>,
}

impl<'a> KeyTable<'a> {
    fn open(c: &'a dyn Container, prefix: &str) -> Result<Self, Error> {
        let path = |s: &str| format!("{DIR}/{prefix}_{s}");
        let blob = c
            .blob(&path("keys"))?
            .ok_or_else(|| Error::Format(format!("{}.bin: missing", path("keys"))))?;
        let idx = c.vector::<i32>(&path("keys.idx"), None)?;
        let start = c.vector::<i32>(&path("start"), Some(idx.len() as u64))?;
        Ok(Self { blob, idx, start })
    }

    /// Number of keys.
    pub fn len(&self) -> usize {
        self.idx.len().saturating_sub(1)
    }

    /// Whether it has no keys.
    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Key k's bytes.
    pub fn key_bytes(&self, k: usize) -> &[u8] {
        &self.blob[self.idx[k] as usize..self.idx[k + 1] as usize]
    }

    /// Key k.
    pub fn key(&self, k: usize) -> &str {
        core::str::from_utf8(self.key_bytes(k)).unwrap_or("")
    }

    /// The first key not below `bytes`.
    fn lower_bound(&self, bytes: &[u8]) -> usize {
        let (mut lo, mut hi) = (0, self.len());
        while lo < hi {
            let mid = (lo + hi) / 2;
            if self.key_bytes(mid) < bytes {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        lo
    }

    /// The key equal to `key`.
    pub fn find(&self, key: &str) -> Option<usize> {
        let k = self.lower_bound(key.as_bytes());
        (k < self.len() && self.key_bytes(k) == key.as_bytes()).then_some(k)
    }

    /// The keys starting with `prefix`.
    pub fn prefix_range(&self, prefix: &str) -> Range<usize> {
        let lo = self.lower_bound(prefix.as_bytes());
        let mut hi = lo;
        while hi < self.len() && self.key_bytes(hi).starts_with(prefix.as_bytes()) {
            hi += 1;
        }
        lo..hi
    }

    /// Key k's entries.
    pub fn entries(&self, k: usize) -> Range<usize> {
        self.start[k] as usize..self.start[k + 1] as usize
    }
}

/// Each entry's languages and script (docs/pack-format.md, "Each entry's languages and script").
pub struct EntryLangs<'a> {
    tags: Vec<String>,
    scripts: Vec<String>,
    set: SetIds<'a>,
    sets: Cow<'a, [u16]>,
    start: Cow<'a, [u32]>,
    script: Cow<'a, [u8]>,
}

/// Each entry's language set: `lang` is u2, or u4 past 65,536 sets.
enum SetIds<'a> {
    U2(Cow<'a, [u16]>),
    U4(Cow<'a, [u32]>),
}

impl EntryLangs<'_> {
    /// The BCP-47 tags entry `e` is a name in, ascending: `und` where no source gives one, none
    /// for a code (and for an entry out of range).
    pub fn languages(&self, e: usize) -> Vec<&str> {
        let set = match &self.set {
            SetIds::U2(v) => v.get(e).map(|&s| s as usize),
            SetIds::U4(v) => v.get(e).map(|&s| s as usize),
        };
        let Some(range) =
            set.and_then(|s| Some(*self.start.get(s)? as usize..*self.start.get(s + 1)? as usize))
        else {
            return Vec::new();
        };
        self.sets
            .get(range)
            .unwrap_or_default()
            .iter()
            .filter_map(|&t| self.tags.get(usize::from(t)).map(String::as_str))
            .collect()
    }

    /// The ISO 15924 script of entry `e`'s key, "" for none (no letters, several scripts, or
    /// one placewise_search::script names no block for).
    pub fn script(&self, e: usize) -> &str {
        self.script
            .get(e)
            .and_then(|&s| self.scripts.get(usize::from(s)))
            .map_or("", String::as_str)
    }
}

/// One pack's name index.
pub struct NameIndex<'a> {
    c: &'a dyn Container,
    meta: Value,
    layers: Vec<String>,
    names: KeyTable<'a>,
    codes: KeyTable<'a>,
}

/// One entry: a (normalised text, feature) pair.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Entry {
    /// Index into [`NameIndex::layers`].
    pub layer: u16,
    pub row: i32,
    /// Index into `names.json` `kinds`.
    pub kind: u8,
    pub rank: f32,
    /// Index into `names.json` `name_kinds`.
    pub name_kind: u8,
}

impl<'a> NameIndex<'a> {
    /// The index of a pack, None when it has none.
    pub fn open(c: &'a dyn Container) -> Result<Option<Self>, Error> {
        let Some(meta) = c.json(&format!("{DIR}/names.json"))? else {
            return Ok(None);
        };
        if meta.get("format").and_then(Value::as_u64) != Some(FORMAT) {
            return Err(Error::Format(format!(
                "name index format {:?} is not supported",
                meta.get("format")
            )));
        }
        let layers = meta
            .get("layers")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(|v| v.as_str().map(String::from)).collect())
            .unwrap_or_default();
        Ok(Some(Self {
            names: KeyTable::open(c, "name")?,
            codes: KeyTable::open(c, "code")?,
            c,
            meta,
            layers,
        }))
    }

    /// `names.json`.
    pub fn meta(&self) -> &Value {
        &self.meta
    }

    /// The indexed layers ([`Entry::layer`] indexes them).
    pub fn layers(&self) -> &[String] {
        &self.layers
    }

    /// Names, aliases and abbreviations.
    pub fn names(&self) -> &KeyTable<'a> {
        &self.names
    }

    /// Codes, matched exactly only.
    pub fn codes(&self) -> &KeyTable<'a> {
        &self.codes
    }

    fn array(&self, name: &str) -> String {
        format!("{DIR}/{name}")
    }

    /// The entries in `range`.
    pub fn entries(&self, range: Range<usize>) -> Result<Vec<Entry>, Error> {
        let layer: Vec<u16> = match self.c.array(&self.array("layer"))? {
            Some((info, _)) if info.dtype == crate::Dtype::U2 => {
                self.c.vector::<u16>(&self.array("layer"), None)?[range.clone()].to_vec()
            }
            _ => self.c.vector::<u8>(&self.array("layer"), None)?[range.clone()]
                .iter()
                .map(|&l| u16::from(l))
                .collect(),
        };
        let row = self.c.vector::<i32>(&self.array("row"), None)?;
        let kind = self.c.vector::<u8>(&self.array("kind"), None)?;
        let rank = self.c.vector::<f32>(&self.array("rank"), None)?;
        let name_kind = self.c.vector::<u8>(&self.array("name_kind"), None)?;
        Ok(range
            .zip(layer)
            .map(|(e, layer)| Entry {
                layer,
                row: row[e],
                kind: kind[e],
                rank: rank[e],
                name_kind: name_kind[e],
            })
            .collect())
    }

    /// Each entry's languages and script, None for an index written before them (its manifest
    /// names no `langs`).
    pub fn langs(&self) -> Result<Option<EntryLangs<'a>>, Error> {
        let strings = |field: &str| -> Option<Vec<String>> {
            self.meta
                .get(field)?
                .as_array()
                .map(|a| a.iter().map(|v| v.as_str().unwrap_or("").to_string()).collect())
        };
        let (Some(tags), Some(scripts)) = (strings("langs"), strings("scripts")) else {
            return Ok(None);
        };
        let n = self.meta.get("entries").and_then(Value::as_u64);
        let c = self.c;
        let name = self.array("lang");
        let set = match c.array(&name)? {
            Some((info, _)) if info.dtype == crate::Dtype::U4 => SetIds::U4(c.vector::<u32>(&name, n)?),
            _ => SetIds::U2(c.vector::<u16>(&name, n)?),
        };
        let start = c.vector::<u32>(&self.array("lang_sets.start"), None)?;
        let sets = c.vector::<u16>(&self.array("lang_sets"), start.last().map(|&s| u64::from(s)))?;
        let script = c.vector::<u8>(&self.array("script"), n)?;
        Ok(Some(EntryLangs {
            tags,
            scripts,
            set,
            sets,
            start,
            script,
        }))
    }

    /// The row of `layer` (an indexed layer) whose id is `id`, by binary search of `ids/<layer>`.
    pub fn find_id(&self, layer: &Layer<'_>, id: &str) -> Result<Option<usize>, Error> {
        let order = self.c.vector::<i32>(
            &self.array(&format!("ids/{}", layer.name())),
            Some(layer.count() as u64),
        )?;
        let (mut lo, mut hi) = (0, order.len());
        while lo < hi {
            let mid = (lo + hi) / 2;
            if layer.id(order[mid] as usize)?.as_bytes() < id.as_bytes() {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        if lo < order.len() && layer.id(order[lo] as usize)? == id {
            return Ok(Some(order[lo] as usize));
        }
        Ok(None)
    }

    /// The name keys holding trigram `code` (`(a << 42) | (b << 21) | c`), ascending; None when
    /// the pack stores no postings (older packs build them in memory).
    pub fn posting(&self, code: u64) -> Result<Option<Vec<u32>>, Error> {
        let Some(blob) = self.c.blob(&self.array("trigram_postings"))? else {
            return Ok(None);
        };
        let codes = self.c.vector::<u64>(&self.array("trigram_codes"), None)?;
        let Ok(t) = codes.binary_search(&code) else {
            return Ok(Some(Vec::new()));
        };
        let start = match self.c.array(&self.array("trigram_start"))? {
            Some((info, _)) if info.dtype == crate::Dtype::I8 => {
                let s = self.c.vector::<i64>(&self.array("trigram_start"), None)?;
                (s[t] as usize, s[t + 1] as usize)
            }
            _ => {
                let s = self.c.vector::<u32>(&self.array("trigram_start"), None)?;
                (s[t] as usize, s[t + 1] as usize)
            }
        };
        let bytes = blob
            .get(start.0..start.1)
            .ok_or_else(|| Error::Format("trigram posting out of range".into()))?;
        Ok(Some(unvarint_deltas(bytes)))
    }
}

/// Varints (7 bits a byte, low first, high bit on every byte but the last), each after the first
/// a difference from the one before.
pub fn unvarint_deltas(bytes: &[u8]) -> Vec<u32> {
    let mut out = Vec::new();
    let (mut value, mut shift, mut last) = (0u64, 0u32, 0u64);
    for &b in bytes {
        value |= u64::from(b & 0x7f) << shift;
        shift += 7;
        if b & 0x80 == 0 {
            last = if out.is_empty() { value } else { last + value };
            out.push(last as u32);
            value = 0;
            shift = 0;
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decodes_postings() {
        // 5, then +300 (0xac 0x02), then +1
        assert_eq!(unvarint_deltas(&[5, 0xac, 0x02, 1]), [5, 305, 306]);
        assert!(unvarint_deltas(&[]).is_empty());
    }
}
