//! Names tables (docs/pack-format.md, "Names tables"): every name of a layer's features with its
//! language, kind and source. A location pack keys them by row (`names/start`, with each row's
//! policy region in `names/region`); a names pack keys them by the target feature's `fid`.
//!
//! A table needs no borrow of the pack, so whoever holds one (an engine's lazily built index)
//! keeps it as long as it likes: its arrays are held by a shared owner where the container hands
//! them out (a memory-mapped schema-3 pack: the map's pages, shared by every process mapping it;
//! a compressed one: the reader's one decoded copy), and copied otherwise.

use std::collections::BTreeMap;
use std::ops::Range;

use serde_json::Value;
use sha2::{Digest, Sha256};

use crate::container::{Container, ContainerExt};
use crate::error::Error;
use crate::source::Shared;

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

/// An element of a table's array, read from its little-endian bytes.
trait Le: Copy + Default + PartialEq + core::fmt::Debug + crate::array::Element {
    const SIZE: usize;
    fn read(b: &[u8]) -> Self;
}

macro_rules! le {
    ($($t:ty),*) => {$(
        impl Le for $t {
            const SIZE: usize = core::mem::size_of::<$t>();
            fn read(b: &[u8]) -> Self {
                <$t>::from_le_bytes(b.try_into().expect("one element"))
            }
        }
    )*};
}
le!(u8, u16, u32, u64);

/// One array of a table: held by a shared owner (read in place), or copied.
#[derive(Clone)]
enum Column<T> {
    Owned(Vec<T>),
    Shared(Shared),
}

impl<T: Le> Column<T> {
    /// Array `name` of `len` elements (None: any), from the container's shared owner where it
    /// hands one out.
    fn read(c: &dyn Container, name: &str, len: Option<u64>) -> Result<Self, Error> {
        let info = c
            .array_info(name)?
            .ok_or_else(|| Error::Format(format!("{name}: missing")))?;
        if info.dtype == T::DTYPE && info.shape.len() == 1 && len.is_none_or(|n| info.shape[0] == n) {
            if let Some(shared) = c.shared(name)? {
                if shared.len() as u64 == info.shape[0] * T::SIZE as u64 {
                    return Ok(Self::Shared(shared));
                }
            }
        }
        Ok(Self::Owned(c.vector::<T>(name, len)?.into_owned()))
    }

    fn len(&self) -> usize {
        match self {
            Self::Owned(v) => v.len(),
            Self::Shared(s) => s.len() / T::SIZE,
        }
    }

    #[inline]
    fn get(&self, i: usize) -> T {
        match self {
            Self::Owned(v) => v[i],
            Self::Shared(s) => T::read(&s.bytes()[i * T::SIZE..(i + 1) * T::SIZE]),
        }
    }

    fn iter(&self) -> impl Iterator<Item = T> + '_ {
        (0..self.len()).map(|i| self.get(i))
    }

    /// The first index whose element fails `f` (the elements partitioned by it).
    fn partition_point(&self, from: usize, f: impl Fn(T) -> bool) -> usize {
        let (mut lo, mut hi) = (from, self.len());
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            if f(self.get(mid)) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        lo
    }
}

impl<T: Le> core::fmt::Debug for Column<T> {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(f, "Column({} elements)", self.len())
    }
}

impl<T: Le> PartialEq for Column<T> {
    fn eq(&self, other: &Self) -> bool {
        self.len() == other.len() && self.iter().eq(other.iter())
    }
}

/// A table's strings: a shared owner's bytes, or copied.
#[derive(Clone)]
enum Bytes {
    Owned(Vec<u8>),
    Shared(Shared),
}

impl Bytes {
    fn get(&self) -> &[u8] {
        match self {
            Self::Owned(v) => v,
            Self::Shared(s) => s.bytes(),
        }
    }
}

impl core::fmt::Debug for Bytes {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(f, "Bytes({})", self.get().len())
    }
}

impl PartialEq for Bytes {
    fn eq(&self, other: &Self) -> bool {
        self.get() == other.get()
    }
}

/// How a table's entries are found.
#[derive(Debug, Clone, PartialEq)]
enum Key {
    /// a location pack's: row r's entries are `start[r]..start[r + 1]`
    Rows { start: Column<u32>, region: Column<u16> },
    /// a names pack's: each entry's fid, ascending
    Fids(Column<u64>),
}

/// One name of a feature.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NameEntry<'t> {
    pub text: &'t str,
    pub tag: &'t str,
    pub kind: &'t str,
    pub source: &'t str,
}

/// One layer's names table, needing no borrow of its pack.
#[derive(Debug, Clone, PartialEq)]
pub struct NamesTable {
    key: Key,
    tag: Column<u16>,
    text: Column<u32>,
    kind: Column<u8>,
    source: Column<u8>,
    strings: Bytes,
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
        let strings = match c.shared(&path("strings"))? {
            Some(s) => Bytes::Shared(s),
            None => match c.blob(&path("strings"))? {
                Some(blob) => Bytes::Owned(blob.into_owned()),
                None => return Ok(None),
            },
        };
        let tag = Column::<u16>::read(c, &path("tag"), None)?;
        let e = tag.len() as u64;
        let text = Column::read(c, &path("text"), Some(e))?;
        let kind = Column::read(c, &path("kind"), Some(e))?;
        let source = Column::read(c, &path("source"), Some(e))?;
        let key = if meta.is_names_pack() {
            Key::Fids(Column::read(c, &path("fid"), Some(e))?)
        } else {
            let start = Column::<u32>::read(c, &path("start"), rows.map(|n| n + 1))?;
            let n = start.len().saturating_sub(1) as u64;
            let region = Column::read(c, &path("region"), Some(n))?;
            let last = start.len().checked_sub(1).map(|i| u64::from(start.get(i)));
            if last != Some(e) {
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
            strings,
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
        if self.tag.iter().any(|t| usize::from(t) >= self.tags.len()) {
            return Err(bad("a tag outside the manifest's tags".into()));
        }
        let strings = self.strings.get().len();
        if self.text.iter().any(|o| o as usize >= strings) {
            return Err(bad("a text offset outside the strings".into()));
        }
        let ascending = |n: usize, at: &dyn Fn(usize) -> u64| (1..n).all(|i| at(i - 1) <= at(i));
        match &self.key {
            Key::Rows { start, region } => {
                if !ascending(start.len(), &|i| u64::from(start.get(i))) {
                    return Err(bad("start is not ascending".into()));
                }
                if region.iter().any(|r| usize::from(r) >= self.regions.len()) {
                    return Err(bad("a region outside the manifest's regions".into()));
                }
            }
            Key::Fids(f) => {
                if !ascending(f.len(), &|i| f.get(i)) {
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
        self.tag.len() == 0
    }

    /// Whether it is a names pack's table (keyed by fid).
    pub fn by_fid(&self) -> bool {
        matches!(self.key, Key::Fids(_))
    }

    /// Row r's entries (a location table; empty for a names pack's or a row out of range).
    pub fn row(&self, r: usize) -> Range<usize> {
        match &self.key {
            Key::Rows { start, .. } if r + 1 < start.len() => {
                start.get(r) as usize..start.get(r + 1) as usize
            }
            _ => 0..0,
        }
    }

    /// Row r's policy region (`""`: none, or a names pack's table).
    pub fn region(&self, r: usize) -> &str {
        match &self.key {
            Key::Rows { region, .. } => (r < region.len())
                .then(|| region.get(r))
                .and_then(|i| self.regions.get(usize::from(i)))
                .map_or("", String::as_str),
            Key::Fids(_) => "",
        }
    }

    /// The run of entries of feature `fid` (a names pack's table; empty for a location table).
    pub fn fid_run(&self, fid: u64) -> Range<usize> {
        match &self.key {
            Key::Fids(f) => {
                let lo = f.partition_point(0, |x| x < fid);
                let hi = f.partition_point(lo, |x| x == fid);
                lo..hi
            }
            Key::Rows { .. } => 0..0,
        }
    }

    /// Entry e.
    pub fn entry(&self, e: usize) -> NameEntry<'_> {
        let strings = self.strings.get();
        let at = self.text.get(e) as usize;
        let end = strings[at..]
            .iter()
            .position(|&b| b == 0)
            .map_or(strings.len(), |n| at + n);
        let text = core::str::from_utf8(&strings[at..end]).unwrap_or("");
        NameEntry {
            text,
            tag: pick(&self.tags, usize::from(self.tag.get(e))),
            kind: pick(&self.kinds, usize::from(self.kind.get(e))),
            source: pick(&self.sources, usize::from(self.source.get(e))),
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
