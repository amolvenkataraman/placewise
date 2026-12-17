//! The pack resolver (#21, docs/pack-planning.md "Resolver"): from a caller's languages, regions,
//! worldviews and feature kinds, the ordered set of packs of one data release they need, with
//! sizes and the reason for each. A port of the Python reference (`placewise.store.resolve`),
//! which is now a binding of this; npm's `resolvePacks` is the same function built for wasm.
//!
//! Pure: no I/O, no clock, no randomness, and every output sorted, so the same inputs give the
//! same resolution on every platform. How each pack is kept once installed (compressed or
//! inflated) is the storage policy's choice, not the resolver's: a resolution carries both sizes.
//!
//! ```
//! use placewise_store::resolver::{Preferences, resolve_json};
//! let index = serde_json::json!({"schema": 3, "version": "2027.01", "packs": {
//!     "world": {"kind": "base", "covers": ["*"], "size_bytes": 10}}});
//! let prefs = serde_json::json!({"regions": ["HK"]});
//! let out = resolve_json(&index, &prefs, &serde_json::json!({}), true).unwrap();
//! assert_eq!(out["packs"][0]["name"], "world");
//! ```

mod index;
mod prefs;
mod select;

use std::collections::BTreeMap;
use std::fmt;

use serde_json::{Value, json};

pub use prefs::{DE_FACTO, LOCAL, Preferences, Region, code_overlap, tag_matches};
pub use select::resolve;

/// What the resolver refuses: preferences or an index that can't be resolved as given. A
/// `mixed_version` refusal is one where packs of two data releases would be used together.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ResolveError {
    pub message: String,
    pub mixed_version: bool,
}

impl ResolveError {
    pub(crate) fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            mixed_version: false,
        }
    }

    pub(crate) fn mixed(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            mixed_version: true,
        }
    }
}

impl fmt::Display for ResolveError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for ResolveError {}

/// What to do with a chosen pack.
pub const DOWNLOAD: &str = "download";
/// Installed at this release's version.
pub const KEEP: &str = "keep";
/// Installed at another version.
pub const REPLACE: &str = "replace";

/// One pack of a resolution.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Choice {
    pub name: String,
    pub kind: String,
    pub size_bytes: u64,
    pub installed_bytes: u64,
    pub head_bytes: u64,
    /// [`DOWNLOAD`], [`KEEP`] or [`REPLACE`].
    pub action: &'static str,
    /// Sorted.
    pub reasons: Vec<String>,
}

/// Something asked for that no pack provides; `note` says what answers instead.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Gap {
    /// `kind`, `language`, `names` or `worldview`.
    pub what: String,
    pub value: String,
    pub region: String,
    pub note: String,
}

/// The ordered pack set.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Resolution {
    pub version: String,
    /// What the preferences need, dependencies first.
    pub packs: Vec<Choice>,
    /// Fallbacks: consulted when a pack has no answer; the caller decides.
    pub optional: Vec<Choice>,
    pub gaps: Vec<Gap>,
    /// Installed packs of another version outside the set, (name, version), sorted.
    pub stale: Vec<(String, String)>,
}

impl Resolution {
    /// Bytes to download: every pack not kept.
    pub fn download_bytes(&self) -> u64 {
        self.packs
            .iter()
            .filter(|c| c.action != KEEP)
            .map(|c| c.size_bytes)
            .sum()
    }

    /// Bytes the set takes inflated.
    pub fn installed_bytes(&self) -> u64 {
        self.packs.iter().map(|c| c.installed_bytes).sum()
    }

    /// The resolution as JSON, the form every binding returns.
    pub fn to_json(&self) -> Value {
        let choice = |c: &Choice| {
            json!({
                "name": c.name,
                "kind": c.kind,
                "size_bytes": c.size_bytes,
                "installed_bytes": c.installed_bytes,
                "head_bytes": c.head_bytes,
                "action": c.action,
                "reasons": c.reasons,
            })
        };
        let gap = |g: &Gap| json!({"what": g.what, "value": g.value, "region": g.region, "note": g.note});
        json!({
            "version": self.version,
            "packs": self.packs.iter().map(choice).collect::<Vec<_>>(),
            "optional": self.optional.iter().map(choice).collect::<Vec<_>>(),
            "gaps": self.gaps.iter().map(gap).collect::<Vec<_>>(),
            "stale": self.stale,
            "download_bytes": self.download_bytes(),
            "installed_bytes": self.installed_bytes(),
        })
    }
}

/// [`resolve`] over JSON: the index-v3.json document, the preferences ([`Preferences::from_json`])
/// and the installed packs (`{name: version}`), giving [`Resolution::to_json`].
pub fn resolve_json(
    index: &Value,
    preferences: &Value,
    installed: &Value,
    allow_replace: bool,
) -> Result<Value, ResolveError> {
    let prefs = Preferences::from_json(preferences)?;
    let installed = match installed {
        Value::Null => BTreeMap::new(),
        Value::Object(m) => m
            .iter()
            .map(|(k, v)| v.as_str().map(|v| (k.clone(), v.to_owned())))
            .collect::<Option<_>>()
            .ok_or_else(|| ResolveError::new("installed must map pack names to versions"))?,
        _ => return Err(ResolveError::new("installed must map pack names to versions")),
    };
    Ok(resolve(index, &prefs, &installed, allow_replace)?.to_json())
}

/// A name as Python's `repr` quotes it in messages.
pub(crate) fn quote(s: &str) -> String {
    format!("'{s}'")
}

#[cfg(test)]
mod tests;
