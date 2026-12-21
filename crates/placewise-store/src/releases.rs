//! `releases.json` (docs/pack-format.md, "releases.json"): every data release with its schema and
//! the path of its index under the mirror's base. Each release publishes it, so the newest one,
//! read from `<base>/releases.json` (GitHub: `releases/latest/download/releases.json`), lists them
//! all; a client takes the newest release whose schema it reads, and stays on it once a release
//! needs a schema it doesn't.
//!
//! ```
//! # #[cfg(feature = "install")] {
//! use placewise_store::Releases;
//! let doc = br#"{"schema": 1, "releases": [
//!     {"version": "2027.01", "schema": 4, "index": "2027.01/index-v4.json"},
//!     {"version": "2026.12.2", "schema": 3, "index": "2026.12.2/index-v3.json"}]}"#;
//! let releases = Releases::parse(doc).unwrap();
//! let release = releases.newest(&[3]).unwrap();
//! assert_eq!(release.version, "2026.12.2");
//! assert_eq!(
//!     release.index_url("https://example.org/data/").unwrap(),
//!     "https://example.org/data/2026.12.2/index-v3.json"
//! );
//! # }
//! ```

use serde_json::Value;

use crate::url::{check_path, join_path};
use crate::{Error, check_version, version_key};

/// The layout of `releases.json` this store reads.
pub const RELEASES_SCHEMA: u64 = 1;

/// One release `releases.json` lists.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Release {
    /// Its CalVer, the tag it is published under.
    pub version: String,
    /// The schema of its packs and index (2 for data 2026.11.1, 3 since).
    pub schema: u64,
    /// Its index's path under the mirror's base (`2026.12.2/index-v3.json`).
    pub index: String,
}

impl Release {
    /// Where its index is on the mirror whose base is `base`.
    pub fn index_url(&self, base: &str) -> Result<String, Error> {
        join_path(base, &self.index).map_err(Error::Store)
    }
}

/// A parsed `releases.json`: its releases, newest first.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Releases {
    pub releases: Vec<Release>,
}

fn refuse(m: impl Into<String>) -> Error {
    Error::Store(format!("releases.json: {}", m.into()))
}

impl Releases {
    /// Parse `releases.json` bytes. Unknown keys are ignored; a malformed release, or one listed
    /// twice, fails the whole file.
    pub fn parse(data: &[u8]) -> Result<Self, Error> {
        let doc: Value = serde_json::from_slice(data).map_err(|e| refuse(format!("not valid JSON ({e})")))?;
        let schema = doc.get("schema");
        if schema.and_then(Value::as_u64) != Some(RELEASES_SCHEMA) || schema.is_some_and(Value::is_f64) {
            let shown = schema.map_or("None".into(), Value::to_string);
            return Err(refuse(format!(
                "schema {shown} isn't supported (expected {RELEASES_SCHEMA})"
            )));
        }
        let Some(Value::Array(items)) = doc.get("releases") else {
            return Err(refuse("no releases list"));
        };
        let mut releases = Vec::with_capacity(items.len());
        for item in items {
            let text = |key: &str| item.get(key).and_then(Value::as_str);
            let Some(version) = text("version") else {
                return Err(refuse("a release has no version"));
            };
            check_version(version).map_err(|e| refuse(e.to_string()))?;
            let schema = item
                .get("schema")
                .filter(|v| !v.is_f64())
                .and_then(Value::as_u64)
                .ok_or_else(|| refuse(format!("{version}: schema must be a whole number")))?;
            let index = text("index").ok_or_else(|| refuse(format!("{version}: index must be a path")))?;
            check_path(index).map_err(|e| refuse(format!("{version}: {e}")))?;
            if releases.iter().any(|r: &Release| r.version == version) {
                return Err(refuse(format!("{version} is listed twice")));
            }
            releases.push(Release {
                version: version.to_owned(),
                schema,
                index: index.to_owned(),
            });
        }
        releases.sort_by_key(|r| std::cmp::Reverse(version_key(&r.version)));
        Ok(Self { releases })
    }

    /// The newest release of a schema in `schemas` (those the client reads), None when there is
    /// none.
    pub fn newest(&self, schemas: &[u64]) -> Option<&Release> {
        self.releases.iter().find(|r| schemas.contains(&r.schema))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_newest_release_a_client_reads() {
        let doc = br#"{"schema": 1, "created": "x", "releases": [
            {"version": "2026.11.1", "schema": 2, "index": "2026.11.1/index.json"},
            {"version": "2026.12.10", "schema": 3, "index": "2026.12.10/index-v3.json"},
            {"version": "2026.12.2", "schema": 3, "index": "2026.12.2/index-v3.json"},
            {"version": "2027.04", "schema": 4, "index": "2027.04/index-v4.json"}]}"#;
        let r = Releases::parse(doc).unwrap();
        let versions: Vec<&str> = r.releases.iter().map(|r| r.version.as_str()).collect();
        assert_eq!(versions, ["2027.04", "2026.12.10", "2026.12.2", "2026.11.1"]);
        assert_eq!(r.newest(&[3]).unwrap().version, "2026.12.10");
        assert_eq!(r.newest(&[1, 2]).unwrap().version, "2026.11.1");
        assert_eq!(r.newest(&[5]), None);
        // a mirror's base, or one release's directory on it
        for base in ["file:///srv/pw", "file:///srv/pw/", "file:///srv/pw/2026.12.2/"] {
            assert_eq!(
                r.newest(&[3]).unwrap().index_url(base).unwrap(),
                "file:///srv/pw/2026.12.10/index-v3.json"
            );
        }
    }

    #[test]
    fn a_malformed_file_is_refused() {
        let bad = |releases: &str| {
            let doc = format!(r#"{{"schema": 1, "releases": {releases}}}"#);
            Releases::parse(doc.as_bytes()).unwrap_err().to_string()
        };
        let one = |version: &str, index: &str| {
            format!(r#"[{{"version": "{version}", "schema": 3, "index": "{index}"}}]"#)
        };
        assert!(bad(&one("2026.12", "https://elsewhere.example/i.json")).contains("scheme or host"));
        assert!(bad(&one("2026.12", "../2026.12/index-v3.json")).contains("'..'"));
        assert!(bad(&one("2026.12", "2026.12//index-v3.json")).contains("empty segment"));
        assert!(bad(&one("12", "12/index-v3.json")).contains("invalid pack version"));
        assert!(bad("{}").contains("no releases list"));
        let twice = r#"[{"version": "2026.12", "schema": 3, "index": "a.json"},
                        {"version": "2026.12", "schema": 3, "index": "b.json"}]"#;
        assert!(bad(twice).contains("listed twice"));
        assert!(Releases::parse(br#"{"schema": 2, "releases": []}"#).is_err());
    }
}
