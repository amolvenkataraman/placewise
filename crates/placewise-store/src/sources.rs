//! What to credit for a set of packs: the `sources` of an `index-v3.json` (docs/pack-format.md),
//! by source id. Pure, and here without the `install` feature too.

use std::collections::BTreeMap;

use serde_json::{Map, Value};

/// A source's credit, as the index gives it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SourceRecord {
    pub title: String,
    pub url: String,
    /// The licence's id: SPDX's, or `LicenseRef-…` for one SPDX lacks.
    pub licence: String,
    /// The licence's text online.
    pub licence_url: Option<String>,
    /// The line to show.
    pub credit: String,
    /// What the licence requires to be shown beyond the credit line.
    pub notice: Option<String>,
}

/// The sources of a release, or of some packs, by id.
///
/// ```
/// # let index = br#"{"schema": 3, "version": "2026.12", "packs": {"world": {"sources": ["geonames"]}},
/// #   "sources": {"geonames": {"title": "GeoNames", "url": "https://www.geonames.org",
/// #   "licence": "CC-BY-4.0", "credit": "GeoNames (geonames.org), CC BY 4.0"}}}"#;
/// let sources = placewise_store::Sources::from_index(index)?;
/// for (id, source) in sources.of_packs(["world"])? {
///     println!("{id}: {} ({})", source.credit, source.licence);
/// }
/// # Ok::<(), placewise_store::SourcesError>(())
/// ```
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Sources {
    records: BTreeMap<String, SourceRecord>,
    /// the source ids of each pack the index lists
    packs: BTreeMap<String, Vec<String>>,
}

/// Why credits can't be given: malformed records, or a pack or source with none.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SourcesError(String);

impl std::fmt::Display for SourcesError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for SourcesError {}

impl Sources {
    /// The sources of an index's bytes; none for one without `sources` (before data 2026.12).
    pub fn from_index(index: &[u8]) -> Result<Self, SourcesError> {
        let Value::Object(doc) = parse(index)? else {
            return Err(SourcesError("the index is not a JSON object".into()));
        };
        Self::of_index(&doc)
    }

    /// The records of a JSON object by source id: the index's `sources` alone, or
    /// `placewise_world_admin::SOURCES_JSON`.
    pub fn from_records(json: &[u8]) -> Result<Self, SourcesError> {
        Ok(Self {
            records: records(&parse(json)?)?,
            packs: BTreeMap::new(),
        })
    }

    pub(crate) fn of_index(doc: &Map<String, Value>) -> Result<Self, SourcesError> {
        let Some(sources) = doc.get("sources") else {
            return Ok(Self::default());
        };
        let packs = doc.get("packs").and_then(Value::as_object);
        let ids = |e: &Value| {
            let list = e.get("sources").and_then(Value::as_array);
            list.into_iter()
                .flatten()
                .filter_map(|s| s.as_str().map(str::to_owned))
                .collect()
        };
        Ok(Self {
            records: records(sources)?,
            packs: packs
                .into_iter()
                .flatten()
                .map(|(name, e)| (name.clone(), ids(e)))
                .collect(),
        })
    }

    pub fn get(&self, id: &str) -> Option<&SourceRecord> {
        self.records.get(id)
    }

    /// Every record, by id.
    pub fn iter(&self) -> impl Iterator<Item = (&str, &SourceRecord)> {
        self.records.iter().map(|(id, r)| (id.as_str(), r))
    }

    pub fn is_empty(&self) -> bool {
        self.records.is_empty()
    }

    /// The sources of the packs named, each once, by id: what an application that installed them
    /// from this index credits. A pack the index doesn't list, or a source it has no record of, is
    /// an error: something would go uncredited.
    pub fn of_packs<'a>(
        &self,
        packs: impl IntoIterator<Item = &'a str>,
    ) -> Result<BTreeMap<&str, &SourceRecord>, SourcesError> {
        let mut ids = Vec::new();
        for pack in packs {
            let Some(own) = self.packs.get(pack) else {
                return Err(SourcesError(format!(
                    "the index gives no sources for pack '{pack}'"
                )));
            };
            ids.extend(own.iter().map(String::as_str));
        }
        self.of(ids)
    }

    /// The sources with these ids (the `sources` of open packs, `PackInfo::sources`), each once.
    /// One there is no record of is an error.
    pub fn of<'a>(
        &self,
        ids: impl IntoIterator<Item = &'a str>,
    ) -> Result<BTreeMap<&str, &SourceRecord>, SourcesError> {
        ids.into_iter()
            .map(|id| match self.records.get_key_value(id) {
                Some((id, record)) => Ok((id.as_str(), record)),
                None => Err(SourcesError(format!("no record of source '{id}'"))),
            })
            .collect()
    }

    /// The records as the index has them.
    #[cfg(feature = "install")]
    pub(crate) fn to_json(&self) -> Value {
        let record = |r: &SourceRecord| {
            let mut m = Map::new();
            let mut put = |key: &str, text: &str| m.insert(key.into(), text.into());
            put("title", &r.title);
            put("url", &r.url);
            put("licence", &r.licence);
            put("credit", &r.credit);
            if let Some(url) = &r.licence_url {
                put("licence_url", url);
            }
            if let Some(notice) = &r.notice {
                put("notice", notice);
            }
            Value::Object(m)
        };
        Value::Object(
            self.records
                .iter()
                .map(|(id, r)| (id.clone(), record(r)))
                .collect(),
        )
    }
}

fn parse(json: &[u8]) -> Result<Value, SourcesError> {
    serde_json::from_slice(json).map_err(|e| SourcesError(format!("not valid JSON ({e})")))
}

fn records(doc: &Value) -> Result<BTreeMap<String, SourceRecord>, SourcesError> {
    let Value::Object(doc) = doc else {
        return Err(SourcesError("sources must be an object by source id".into()));
    };
    doc.iter()
        .map(|(id, r)| {
            let bad = |key: &str| SourcesError(format!("source '{id}': {key} must be a str"));
            let optional = |key: &str| match r.get(key) {
                None | Some(Value::Null) => Ok(None),
                Some(v) => v.as_str().map(|s| Some(s.to_owned())).ok_or_else(|| bad(key)),
            };
            let text = |key: &str| optional(key)?.ok_or_else(|| bad(key));
            let record = SourceRecord {
                title: text("title")?,
                url: text("url")?,
                licence: text("licence")?,
                licence_url: optional("licence_url")?,
                credit: text("credit")?,
                notice: optional("notice")?,
            };
            Ok((id.clone(), record))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    const INDEX: &str = r#"{"schema": 3, "version": "2026.12",
        "packs": {"world": {"sources": ["a", "b"]}, "usa": {"sources": ["b"]}, "odd": {"sources": ["z"]}},
        "sources": {
            "a": {"title": "A", "url": "https://a.example", "licence": "CC-BY-4.0",
                  "licence_url": "https://l.example", "credit": "© A", "notice": "Changes: some"},
            "b": {"title": "B", "url": "https://b.example", "licence": "CC0-1.0", "credit": "B"}}}"#;

    #[test]
    fn the_credits_of_installed_packs() {
        let sources = Sources::from_index(INDEX.as_bytes()).unwrap();
        assert_eq!(sources.iter().map(|(id, _)| id).collect::<Vec<_>>(), ["a", "b"]);
        let usa = sources.of_packs(["usa"]).unwrap();
        assert_eq!(usa["b"].credit, "B");
        assert_eq!(
            (usa.len(), &usa["b"].licence_url, &usa["b"].notice),
            (1, &None, &None)
        );
        let both = sources.of_packs(["usa", "world"]).unwrap();
        assert_eq!(both.keys().copied().collect::<Vec<_>>(), ["a", "b"]);
        assert_eq!(both["a"].notice.as_deref(), Some("Changes: some"));
        // nothing goes uncredited in silence
        assert!(sources.of_packs(["odd"]).unwrap_err().to_string().contains("'z'"));
        assert!(
            sources
                .of_packs(["fra"])
                .unwrap_err()
                .to_string()
                .contains("'fra'")
        );
    }

    #[test]
    fn records_alone_and_indexes_without_any() {
        let one = br#"{"a": {"title": "A", "url": "u", "licence": "CC0-1.0", "credit": "c"}}"#;
        assert_eq!(
            Sources::from_records(one).unwrap().of(["a"]).unwrap()["a"].title,
            "A"
        );
        assert!(Sources::from_records(br#"{"a": {"title": "A"}}"#).is_err());
        assert!(
            Sources::from_index(br#"{"schema": 3, "packs": {}}"#)
                .unwrap()
                .is_empty()
        );
    }
}
