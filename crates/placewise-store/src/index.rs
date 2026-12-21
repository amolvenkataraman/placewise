//! The published pack index, `index.json` (docs/pack-format-schema2.md, "Index"): what each pack is, where
//! to fetch it and what it covers.
//!
//! Schema 1 (`index.json`, schema-1 and -2 archives) and schema 3 (`index-v3.json`, `.pw` packs,
//! docs/pack-format.md) fill the same [`Entry`]. Schema 3 has one release-wide `version`; an
//! entry's own `version` is the release it was published in, that one or an earlier one (a pack
//! that didn't change is listed again, not published again). Its entries have no `schema` of their
//! own (3), are found at a `path` under a mirror's base (or, before data 2027.01, a `url`), and add
//! `fallback`, `head_bytes` and `dir_sha256`; `languages`, `worldviews` and the rest are the
//! resolver's and ignored here.

use std::collections::BTreeMap;

use serde_json::{Map, Value, json};

use crate::consts::{INDEX_SCHEMA, INDEX_V3_SCHEMA, PACK_FILE_SCHEMA};
use crate::coverage::{Coverage, strings};
use crate::url::{as_base, as_directory, check_path, join_path, location, release_base, resolve};
use crate::{Error, Sources, check_name, check_version, version_key};

/// One pack the index offers.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Entry {
    pub name: String,
    pub version: String,
    /// The pack's own format version (the store installs [`crate::consts::PACK_SCHEMAS`]).
    pub schema: u64,
    /// Of the download, lowercase hex.
    pub sha256: String,
    /// Of the download.
    pub size_bytes: u64,
    pub sources: Vec<String>,
    /// The URL as the index wrote it (often relative), or its `path`.
    pub href: String,
    /// `href` resolved against the index's own URL, or `path` joined to the index's base.
    pub url: String,
    /// The pack's path under a mirror's base, `<version>/<name>-<version>.pw` (index-v3 since
    /// data 2027.01; [`crate::url::check_path`]). Every copy of the pack is that path under a base.
    pub path: Option<String>,
    pub coverage: Coverage,
    /// Packs consulted when this one has no answer (schema 3); optional for an install.
    pub fallback: Vec<String>,
    /// Bytes a range reader fetches to open the pack (schema 3).
    pub head_bytes: Option<u64>,
    /// SHA-256 of the pack's directory, lowercase hex (schema 3).
    pub dir_sha256: Option<String>,
    /// What the pack resolver selects by besides coverage (schema 3): `bbox`, `languages` and
    /// `worldviews` as the index gives them, kept for the cache ([`Index::resolve`]).
    pub selection: Map<String, Value>,
}

/// A parsed, validated index.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Index {
    pub schema: u64,
    /// The release's version (schema 3; every entry has it).
    pub version: Option<String>,
    /// Where the index was read from; relative pack URLs resolve against it.
    pub source: String,
    /// For an index read from the data directory's cache: where it was downloaded from.
    pub fetched_from: Option<String>,
    /// Base URLs of copies of the release, tried in order after the pack's own URL (#18).
    pub mirrors: Vec<String>,
    /// What to credit, by source id (schema 3, since data 2026.12; empty before).
    pub sources: Sources,
    packs: Vec<Entry>,
    by_name: BTreeMap<String, usize>,
}

fn index_error(m: impl Into<String>) -> Error {
    Error::Store(m.into())
}

impl Index {
    /// Parse `index.json` bytes read from `source` (a URL: relative pack URLs and mirrors resolve
    /// against it). Unknown keys are ignored; a malformed entry fails the whole index.
    pub fn parse(data: &[u8], source: &str) -> Result<Self, Error> {
        let doc: Value = serde_json::from_slice(data)
            .map_err(|e| index_error(format!("index is not valid JSON ({e})")))?;
        let Value::Object(doc) = doc else {
            return Err(index_error("index is not a JSON object"));
        };
        let schema = doc.get("schema");
        let found = schema
            .and_then(Value::as_u64)
            .filter(|_| !schema.is_some_and(Value::is_f64));
        let Some(schema) = found.filter(|s| [INDEX_SCHEMA, INDEX_V3_SCHEMA].contains(s)) else {
            let shown = schema.map_or("None".into(), Value::to_string);
            return Err(index_error(format!(
                "index schema {shown} isn't supported (expected {INDEX_SCHEMA} or {INDEX_V3_SCHEMA})"
            )));
        };
        let version = if schema == INDEX_V3_SCHEMA {
            let v = doc
                .get("version")
                .and_then(Value::as_str)
                .ok_or_else(|| index_error("index-v3 has no version"))?;
            check_version(v)?;
            Some(v.to_owned())
        } else {
            None
        };
        let mirrors: Vec<String> = strings(&doc, "mirrors")
            .map_err(|_| index_error("index mirrors must be a list of URLs"))?
            .unwrap_or_default()
            .iter()
            .map(|m| as_directory(&resolve(source, m)))
            .collect();
        // where a `path` is joined for the entry's own URL: the base of the release directory the
        // index was read from, else its first mirror's
        let base = release_base(source).or_else(|| mirrors.first().map(|m| as_base(m)));
        let Some(Value::Object(entries)) = doc.get("packs") else {
            return Err(index_error("index has no packs table"));
        };
        let mut packs = Vec::with_capacity(entries.len());
        let mut by_name = BTreeMap::new();
        for (name, entry) in entries.iter().collect::<BTreeMap<_, _>>() {
            let at = Place {
                source,
                base: base.as_deref(),
                release: version.as_deref(),
            };
            let parsed = parse_entry(name, entry, &at)
                .map_err(|e| index_error(format!("index entry '{name}' is invalid: {e}")))?;
            by_name.insert(name.clone(), packs.len());
            packs.push(parsed);
        }
        Ok(Self {
            schema,
            version,
            source: source.to_owned(),
            fetched_from: doc.get("source").and_then(Value::as_str).map(str::to_owned),
            mirrors,
            sources: Sources::of_index(&doc).map_err(|e| index_error(format!("index: {e}")))?,
            packs,
            by_name,
        })
    }

    /// The entries, by name.
    pub fn entries(&self) -> &[Entry] {
        &self.packs
    }

    pub fn get(&self, name: &str) -> Option<&Entry> {
        self.by_name.get(name).map(|&i| &self.packs[i])
    }

    /// The pack names, sorted.
    pub fn names(&self) -> impl Iterator<Item = &str> {
        self.by_name.keys().map(String::as_str)
    }

    /// Where to fetch pack `name`, in order (#18): the same file on each of `extra` (base URLs or
    /// local directories the caller or its settings add), then its URL (resolved against the
    /// index), then the same file on each of the index's mirrors. Duplicates are dropped. Empty
    /// for a pack the index doesn't offer.
    ///
    /// The caller's mirrors come first because they are a choice the person running it made (a
    /// local copy, a cache near them, a host that isn't throttled), and trying a slow or blocked
    /// primary first would cost every pack a failed request; the index's mirrors are the
    /// publisher's fallbacks for its own URL, so they follow it. Which host sends the bytes never
    /// matters to integrity: every candidate is checked against the index's size and SHA-256.
    ///
    /// An entry with a `path` is that path under each mirror's base ([`crate::url::as_base`]: a
    /// mirror given as one release's directory stands for the base holding every release's).
    pub fn candidates(&self, name: &str, extra: &[String]) -> Vec<String> {
        let Some(entry) = self.get(name) else {
            return Vec::new();
        };
        let on = |base: &str| match &entry.path {
            Some(path) => join_path(base, path).ok(),
            None => Some(resolve(base, &entry.href)),
        };
        let mut out: Vec<String> = Vec::new();
        let urls = extra
            .iter()
            .filter_map(|m| on(&as_directory(&location(m))))
            .chain(std::iter::once(entry.url.clone()))
            .chain(self.mirrors.iter().filter_map(|base| on(base)));
        for url in urls {
            if !out.contains(&url) {
                out.push(url);
            }
        }
        out
    }

    /// The index as the data directory caches it for offline use: absolute URLs, so it means the
    /// same thing wherever it is read from, and each pack's `href` where the index wrote a relative
    /// one, so its mirrors still apply ([`Index::candidates`]).
    pub fn to_cache_json(&self) -> Vec<u8> {
        let mut packs = Map::new();
        let mut names: Vec<&Entry> = self.packs.iter().collect();
        names.sort_by(|a, b| a.name.cmp(&b.name));
        for e in names {
            let mut entry = Map::new();
            // sorted keys, as Python's json.dumps(sort_keys=True) wrote them
            if let Some(b) = e.selection.get("bbox") {
                entry.insert("bbox".into(), b.clone());
            }
            entry.insert("covers".into(), json!(e.coverage.covers));
            if let Some(d) = &e.dir_sha256 {
                entry.insert("dir_sha256".into(), json!(d));
            }
            if !e.fallback.is_empty() {
                entry.insert("fallback".into(), json!(e.fallback));
            }
            if let Some(b) = e.head_bytes {
                entry.insert("head_bytes".into(), json!(b));
            }
            if e.path.is_none() && e.href != e.url {
                entry.insert("href".into(), json!(e.href));
            }
            if let Some(b) = e.coverage.installed_bytes {
                entry.insert("installed_bytes".into(), json!(b));
            }
            entry.insert("kind".into(), json!(e.coverage.kind));
            if let Some(l) = e.selection.get("languages") {
                entry.insert("languages".into(), l.clone());
            }
            if let Some(p) = &e.path {
                entry.insert("path".into(), json!(p));
            }
            entry.insert("requires".into(), json!(e.coverage.requires));
            entry.insert("schema".into(), json!(e.schema));
            entry.insert("sha256".into(), json!(e.sha256));
            if e.coverage.share_alike {
                entry.insert("share_alike".into(), json!(true));
            }
            entry.insert("size_bytes".into(), json!(e.size_bytes));
            entry.insert("sources".into(), json!(e.sources));
            entry.insert("url".into(), json!(e.url));
            entry.insert("version".into(), json!(e.version));
            if let Some(w) = e.selection.get("worldviews") {
                entry.insert("worldviews".into(), w.clone());
            }
            packs.insert(e.name.clone(), Value::Object(entry));
        }
        let mut doc = Map::new();
        if !self.mirrors.is_empty() {
            doc.insert("mirrors".into(), json!(self.mirrors));
        }
        doc.insert("packs".into(), Value::Object(packs));
        doc.insert("schema".into(), json!(self.schema));
        doc.insert("source".into(), json!(self.source));
        if !self.sources.is_empty() {
            doc.insert("sources".into(), self.sources.to_json());
        }
        if let Some(v) = &self.version {
            doc.insert("version".into(), json!(v));
        }
        serde_json::to_vec_pretty(&Value::Object(doc)).unwrap_or_default()
    }

    /// The pack resolver ([`crate::resolver`], #21) over this index: the packs `preferences`
    /// need, against `installed` (name -> version). An index.json (schema 1) is refused: only
    /// index-v3.json describes what packs hold.
    pub fn resolve(
        &self,
        preferences: &crate::resolver::Preferences,
        installed: &BTreeMap<String, String>,
        allow_replace: bool,
    ) -> Result<crate::resolver::Resolution, crate::resolver::ResolveError> {
        let doc: Value = serde_json::from_slice(&self.to_cache_json()).unwrap_or(Value::Null);
        crate::resolver::resolve(&doc, preferences, installed, allow_replace)
    }
}

/// The index-v3 keys only the pack resolver reads, which the cache keeps.
const SELECTION: [&str; 3] = ["bbox", "languages", "worldviews"];

/// Where an index was read from, for its entries: its URL, the base its paths join, and its
/// release (index-v3).
struct Place<'a> {
    source: &'a str,
    base: Option<&'a str>,
    release: Option<&'a str>,
}

fn parse_entry(name: &str, entry: &Value, at: &Place<'_>) -> Result<Entry, String> {
    let (source, release) = (at.source, at.release);
    check_name(name).map_err(|e| e.to_string())?;
    let Value::Object(entry) = entry else {
        return Err("not an object".into());
    };
    let text = |key: &str| {
        entry
            .get(key)
            .and_then(Value::as_str)
            .map(str::to_owned)
            .ok_or_else(|| format!("{key} must be a str"))
    };
    let whole = |key: &str| {
        let v = entry.get(key);
        match v.and_then(Value::as_i64) {
            Some(n) if !v.is_some_and(Value::is_f64) => Ok(n),
            _ => Err(format!("{key} must be a int")),
        }
    };
    let version = match (release, entry.get("version")) {
        (Some(r), None) => r.to_owned(),
        (Some(r), Some(_)) => {
            // the release the pack was published in: this one, or an earlier one it is listed again from
            let v = text("version")?;
            check_version(&v).map_err(|e| e.to_string())?;
            if version_key(&v) > version_key(r) {
                return Err(format!(
                    "version {v} is after the release's {r}; an index lists packs of its own \
                     release and earlier ones"
                ));
            }
            v
        }
        (None, _) => text("version")?,
    };
    check_version(&version).map_err(|e| e.to_string())?;
    let path = match entry.get("path") {
        None => None,
        Some(_) if release.is_none() => return Err("path is index-v3's, not index.json's".into()),
        Some(_) => Some(check_path(&text("path")?)?.to_owned()),
    };
    let (url, href) = match (&path, entry.get("url")) {
        // a cached index's `url` is absolute; what the published one said is beside it
        (_, Some(_)) => {
            let url = text("url")?;
            let href = match (&path, entry.get("href")) {
                (Some(p), _) => p.clone(),
                (None, None) => url.clone(),
                (None, Some(_)) => text("href")?,
            };
            (resolve(source, &url), href)
        }
        (Some(p), None) => {
            let base = at.base.ok_or_else(|| {
                format!(
                    "path {p} has no base to join: the index was read from {source}, which is no \
                     release's directory, and it lists no mirror"
                )
            })?;
            (join_path(base, p)?, p.clone())
        }
        (None, None) => return Err("url must be a str".into()),
    };
    let sources = strings(entry, "sources")?.unwrap_or_default();
    let schema = match (release, entry.get("schema")) {
        (Some(_), None) => PACK_FILE_SCHEMA as i64,
        _ => whole("schema")?,
    };
    if release.is_some() && schema != PACK_FILE_SCHEMA as i64 {
        return Err(format!("schema must be {PACK_FILE_SCHEMA} in index-v3"));
    }
    let optional_whole = |key: &str| match entry.get(key) {
        None => Ok(None),
        Some(v) => v
            .as_u64()
            .filter(|_| !v.is_f64())
            .map(Some)
            .ok_or_else(|| format!("{key} must be a whole number")),
    };
    let head_bytes = optional_whole("head_bytes")?;
    let dir_sha256 = match entry.get("dir_sha256") {
        None => None,
        Some(v) => match v.as_str() {
            Some(h) if h.len() == 64 && h.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) => {
                Some(h.to_owned())
            }
            _ => return Err("dir_sha256 must be 64 lowercase hex characters".into()),
        },
    };
    let sha256 = text("sha256")?;
    let size = whole("size_bytes")?;
    if sha256.len() != 64 || !sha256.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) {
        return Err("sha256 must be 64 lowercase hex characters".into());
    }
    let (Ok(schema), Ok(size_bytes)) = (u64::try_from(schema), u64::try_from(size)) else {
        return Err("schema must be >= 1 and size can't be negative".into());
    };
    if schema < 1 {
        return Err("schema must be >= 1 and size can't be negative".into());
    }
    let coverage = Coverage::from_entry(name, entry)?;
    let fallback = strings(entry, "fallback")?.unwrap_or_default();
    Ok(Entry {
        name: name.to_owned(),
        version,
        schema,
        sha256,
        size_bytes,
        sources,
        url,
        href,
        path,
        coverage,
        fallback,
        head_bytes,
        dir_sha256,
        selection: SELECTION
            .iter()
            .filter_map(|k| entry.get(*k).map(|v| ((*k).to_owned(), v.clone())))
            .collect(),
    })
}
