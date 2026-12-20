//! Pack digests: the SHA-256 of the file a data release publishes for each pack (#15), so an
//! application can pin the packs it ships with at build time and check them at run time.
//!
//! A release lists each file's SHA-256 three times: in its index (`sha256` per pack), in
//! `SHA256SUMS`, and in `build-manifest.json` (`outputs`), which is what its Sigstore attestation
//! covers (docs/determinism.md, "build-manifest.json"). [`Index::digests`] gives the index's;
//! [`Store::published_sha256`] the one an installed pack was installed as, whether it is kept
//! compressed (the file itself) or inflated (the published file's hash, recorded inside it at
//! install); [`Pins`] reads `SHA256SUMS` or `build-manifest.json`, for example compiled in with
//! `include_str!`, and checks an index or the installed packs against it.
//!
//! ```
//! use placewise_store::{Index, Pins};
//!
//! # fn main() -> Result<(), placewise_store::Error> {
//! let sha = "a".repeat(64);
//! // at build time: let pins = Pins::from_sha256sums(include_str!("SHA256SUMS"))?;
//! let pins = Pins::from_sha256sums(&format!("{sha}  world-2027.01.pw\n"))?;
//! let index = Index::parse(
//!     format!(
//!         r#"{{"schema": 3, "version": "2027.01", "packs": {{"world": {{"url": "world-2027.01.pw",
//!         "sha256": "{sha}", "size_bytes": 1, "sources": []}}}}}}"#
//!     )
//!     .as_bytes(),
//!     "https://example.org/index-v3.json",
//! )?;
//! assert!(pins.check_index(&index).is_empty());
//! # Ok(())
//! # }
//! ```

use std::collections::BTreeMap;
use std::fs;

use serde_json::Value;

use crate::pwfile::published_sha256;
use crate::verify::sha256_file;
use crate::{Error, Index, Store, check_name, check_version};

/// The file a release publishes for one pack, as its index names it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PackDigest {
    pub name: String,
    pub version: String,
    /// The published file's name (the last segment of the index's URL for it).
    pub file: String,
    /// Its SHA-256, lowercase hex.
    pub sha256: String,
    pub size_bytes: u64,
}

impl Index {
    /// Every pack's published file and its digest, in index order.
    pub fn digests(&self) -> Vec<PackDigest> {
        self.entries()
            .iter()
            .map(|e| PackDigest {
                name: e.name.clone(),
                version: e.version.clone(),
                file: file_name(&e.href),
                sha256: e.sha256.clone(),
                size_bytes: e.size_bytes,
            })
            .collect()
    }
}

fn file_name(href: &str) -> String {
    let path = href.split(['?', '#']).next().unwrap_or(href);
    path.rsplit('/').next().unwrap_or(path).to_owned()
}

impl Store {
    /// The SHA-256 of the file the release published for installed pack `name` `version`: the
    /// `.pw` itself when kept compressed, the hash recorded in it at install when inflated.
    /// `None` when it isn't installed as a `.pw` (a schema-1 or -2 directory keeps no archive).
    pub fn published_sha256(&self, name: &str, version: &str) -> Result<Option<String>, Error> {
        check_name(name)?;
        check_version(version)?;
        let file = self.layout.pack_file(name, version)?;
        if !fs::symlink_metadata(&file).is_ok_and(|m| m.is_file()) {
            return Ok(None);
        }
        match published_sha256(&file).map_err(|e| Error::io(file.display(), e))? {
            Some(recorded) => Ok(Some(recorded)),
            None => sha256_file(&file)
                .map(Some)
                .map_err(|e| Error::io(file.display(), e)),
        }
    }
}

/// Expected digests by published file name, from a release's `SHA256SUMS` or
/// `build-manifest.json`.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Pins {
    by_file: BTreeMap<String, String>,
}

impl Pins {
    /// From `sha256sum` output: `<64 hex>  <file>` per line (`*` before the name, binary mode,
    /// is accepted too).
    pub fn from_sha256sums(text: &str) -> Result<Self, Error> {
        let mut by_file = BTreeMap::new();
        for (n, line) in text.lines().enumerate() {
            if line.trim().is_empty() {
                continue;
            }
            let bad = || Error::Store(format!("SHA256SUMS line {}: not `<sha256>  <file>`", n + 1));
            let (sha, file) = line.split_once(' ').ok_or_else(bad)?;
            let file = file.strip_prefix([' ', '*']).ok_or_else(bad)?;
            if !is_sha256(sha) || file.is_empty() {
                return Err(bad());
            }
            by_file.insert(file.to_owned(), sha.to_owned());
        }
        Ok(Self { by_file })
    }

    /// From a `build-manifest.json`'s `outputs` (`[{"name", "sha256", "size"}, ...]`).
    pub fn from_build_manifest(data: &[u8]) -> Result<Self, Error> {
        let bad = |m: &str| Error::Store(format!("build-manifest.json: {m}"));
        let doc: Value = serde_json::from_slice(data).map_err(|e| bad(&e.to_string()))?;
        let outputs = doc
            .get("outputs")
            .and_then(Value::as_array)
            .ok_or_else(|| bad("no outputs"))?;
        let mut by_file = BTreeMap::new();
        for out in outputs {
            let name = out.get("name").and_then(Value::as_str);
            let sha = out.get("sha256").and_then(Value::as_str);
            match (name, sha) {
                (Some(name), Some(sha)) if is_sha256(sha) && !name.is_empty() => {
                    by_file.insert(name.to_owned(), sha.to_owned());
                }
                _ => return Err(bad("an output without a name and a sha256")),
            }
        }
        Ok(Self { by_file })
    }

    /// The pinned SHA-256 of `file`.
    pub fn get(&self, file: &str) -> Option<&str> {
        self.by_file.get(file).map(String::as_str)
    }

    /// Pinned files and their SHA-256, by name.
    pub fn iter(&self) -> impl Iterator<Item = (&str, &str)> {
        self.by_file.iter().map(|(f, s)| (f.as_str(), s.as_str()))
    }

    /// Problems with `index` against the pins, one line each ([] if every pack it offers is a
    /// pinned file with the pinned digest).
    pub fn check_index(&self, index: &Index) -> Vec<String> {
        index
            .digests()
            .into_iter()
            .filter_map(|d| self.problem(&d.name, &d.file, &d.sha256))
            .collect()
    }

    /// Problems with the packs installed in `store` against the pins, one line each ([] if every
    /// installed `.pw` was installed from a pinned file). Directories (schemas 1 and 2) are
    /// reported: their archives aren't kept, so they can't be checked against a pin.
    pub fn check_installed(&self, store: &Store) -> Result<Vec<String>, Error> {
        let mut problems = Vec::new();
        for (name, versions) in store.installed()? {
            for version in versions {
                let pack = format!("{name}-{version}");
                let file = format!("{pack}{}", crate::consts::PACK_FILE_SUFFIX);
                match store.published_sha256(&name, &version)? {
                    Some(sha) => problems.extend(self.problem(&pack, &file, &sha)),
                    None => problems.push(format!("{pack}: not a .pw pack; no published digest to check")),
                }
            }
        }
        Ok(problems)
    }

    fn problem(&self, what: &str, file: &str, sha: &str) -> Option<String> {
        match self.get(file) {
            None => Some(format!("{what}: {file} is not pinned")),
            Some(pinned) if pinned != sha => Some(format!("{what}: sha256 {sha}, pinned {pinned}")),
            Some(_) => None,
        }
    }
}

fn is_sha256(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sha(c: char) -> String {
        c.to_string().repeat(64)
    }

    fn index() -> Index {
        let doc = format!(
            r#"{{"schema": 3, "version": "2027.01", "packs": {{
            "world": {{"url": "world-2027.01.pw", "sha256": "{}", "size_bytes": 10, "sources": []}},
            "usa": {{"url": "https://mirror.example/r/usa-2027.01.pw?x=1", "sha256": "{}",
                     "size_bytes": 20, "sources": []}}}}}}"#,
            sha('a'),
            sha('b')
        );
        Index::parse(doc.as_bytes(), "https://example.org/r/index-v3.json").unwrap()
    }

    #[test]
    fn the_index_gives_each_packs_file_and_digest() {
        let digests = index().digests();
        assert_eq!(
            digests
                .iter()
                .map(|d| (d.name.as_str(), d.file.as_str()))
                .collect::<Vec<_>>(),
            [("world", "world-2027.01.pw"), ("usa", "usa-2027.01.pw")]
        );
        assert_eq!(digests[0].sha256, sha('a'));
        assert_eq!(
            (digests[1].version.as_str(), digests[1].size_bytes),
            ("2027.01", 20)
        );
    }

    #[test]
    fn sha256sums_and_build_manifests_give_the_same_pins() {
        let sums = format!("{}  world-2027.01.pw\n{} *usa-2027.01.pw\n\n", sha('a'), sha('b'));
        let manifest = format!(
            r#"{{"schema": 1, "outputs": [{{"name": "world-2027.01.pw", "sha256": "{}", "size": 10}},
            {{"name": "usa-2027.01.pw", "sha256": "{}", "size": 20}}]}}"#,
            sha('a'),
            sha('b')
        );
        let a = Pins::from_sha256sums(&sums).unwrap();
        assert_eq!(a, Pins::from_build_manifest(manifest.as_bytes()).unwrap());
        assert_eq!(a.get("usa-2027.01.pw"), Some(sha('b').as_str()));
        assert_eq!(a.iter().count(), 2);
        assert!(a.check_index(&index()).is_empty());
    }

    #[test]
    fn a_changed_or_unpinned_pack_is_reported() {
        let pins = Pins::from_sha256sums(&format!("{}  world-2027.01.pw\n", sha('c'))).unwrap();
        assert_eq!(
            pins.check_index(&index()),
            [
                format!("world: sha256 {}, pinned {}", sha('a'), sha('c')),
                "usa: usa-2027.01.pw is not pinned".to_owned(),
            ]
        );
    }

    #[test]
    fn malformed_pins_are_refused() {
        assert!(Pins::from_sha256sums("abc  world.pw").is_err());
        assert!(Pins::from_sha256sums(&format!("{} world.pw", sha('a'))).is_err());
        assert!(Pins::from_sha256sums(&format!("{}  ", sha('a'))).is_err());
        assert!(Pins::from_build_manifest(b"{}").is_err());
        assert!(Pins::from_build_manifest(br#"{"outputs": [{"name": "x"}]}"#).is_err());
    }

    #[test]
    fn a_directory_pack_has_no_published_digest() {
        let root = std::env::temp_dir().join(format!("pw-digest-{}", std::process::id()));
        let store = Store::new(&root);
        fs::create_dir_all(store.layout.pack("world", "2026.11.1").unwrap()).unwrap();
        assert_eq!(store.published_sha256("world", "2026.11.1").unwrap(), None);
        assert_eq!(store.published_sha256("usa", "2026.11.1").unwrap(), None); // not installed
        let pins = Pins::default();
        assert_eq!(
            pins.check_installed(&store).unwrap(),
            ["world-2026.11.1: not a .pw pack; no published digest to check"]
        );
        assert!(store.published_sha256("../x", "2026.11.1").is_err());
        fs::remove_dir_all(&root).unwrap();
    }
}
