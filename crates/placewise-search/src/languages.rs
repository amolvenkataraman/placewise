//! The languages a query wants its names in (docs/search.md, "Every name"): the per-query
//! `languages`, else the setting's, else `local`. A name in one of them, or one of the place's own
//! names (its local and English names, which its location pack indexes), is the user's; a name
//! an attached names pack gives in any other language is foreign, and ranks below them.

use placewise_engine::names::{LOCAL, canonical_tag, match_level};

/// The BCP-47 tags a query wants, `local` left out (a place's local names are its own names).
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Languages {
    tags: Vec<String>,
}

impl Languages {
    /// From a languages list (`local` or BCP-47 tags, any case); items that are neither are left
    /// out, as `local` is: the names they would want are the place's own.
    pub fn new(list: &[String]) -> Self {
        let mut tags: Vec<String> = Vec::new();
        for item in list {
            let t = item.trim();
            if t.is_empty() || t.eq_ignore_ascii_case(LOCAL) {
                continue;
            }
            if let Ok(tag) = canonical_tag(t) {
                if !tags.contains(&tag) {
                    tags.push(tag);
                }
            }
        }
        Self { tags }
    }

    /// Whether a name tagged `tag` is in one of these languages: the same tag, a more specific
    /// one (`fr-CA` for `fr`) or a less specific one (`fr` for `fr-CA`); `und` never is.
    pub fn wants(&self, tag: &str) -> bool {
        self.tags.iter().any(|w| match_level(w, tag).is_some())
    }

    /// Whether no tag is wanted beyond the place's own names (`local` alone).
    pub fn is_local(&self) -> bool {
        self.tags.is_empty()
    }
}

/// How a names pack's languages stand to a query's.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Wanted {
    /// Every language of the pack is wanted.
    All,
    /// None is: every name it gives is foreign.
    None,
    /// Some are: each name is looked up.
    Some,
}

/// How the `tags` of a names pack stand to `langs`.
pub fn wanted(tags: &[String], langs: &Languages) -> Wanted {
    if langs.is_local() || tags.is_empty() {
        return Wanted::None;
    }
    let n = tags.iter().filter(|t| langs.wants(t)).count();
    if n == 0 {
        Wanted::None
    } else if n == tags.len() {
        Wanted::All
    } else {
        Wanted::Some
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn langs(list: &[&str]) -> Languages {
        Languages::new(&list.iter().map(|s| (*s).to_string()).collect::<Vec<_>>())
    }

    fn tags(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| (*s).to_string()).collect()
    }

    #[test]
    fn local_wants_no_translation() {
        assert!(langs(&["local"]).is_local());
        assert!(langs(&[]).is_local());
        assert_eq!(wanted(&tags(&["vai"]), &langs(&["local"])), Wanted::None);
    }

    #[test]
    fn a_tag_wants_its_variants() {
        let fr = langs(&["FR", "local"]);
        assert!(fr.wants("fr") && fr.wants("fr-CA") && !fr.wants("vai") && !fr.wants("und"));
        assert!(langs(&["fr-ca"]).wants("fr"));
        assert_eq!(wanted(&tags(&["fr", "fr-BE", "fr-CA"]), &fr), Wanted::All);
        assert_eq!(wanted(&tags(&["la", "co"]), &langs(&["la"])), Wanted::Some);
        assert_eq!(wanted(&tags(&["la", "co"]), &fr), Wanted::None);
    }
}
