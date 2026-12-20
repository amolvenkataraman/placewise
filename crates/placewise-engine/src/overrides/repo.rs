//! The repo layer: the override rules the Python package ships (`src/placewise/overrides/repo/*`,
//! docs/overrides.md), written by `python -m placewise.tools.repo_layer` to
//! `data/repo_overrides.json` and embedded here, so clients without its files (the wasm build)
//! apply the same rules, cited as Python cites them ("repo:aliases.toml#1").

use placewise_pack::Ordered;

use super::rules::Layer;
use super::{Overrides, Shapes};

/// The documents as written by `placewise.tools.repo_layer`: `[{"layer", "origin", "rules"}]`.
pub const JSON: &str = include_str!("../../data/repo_overrides.json");

/// The repo layer's documents, in the order the Python package reads them: (layer, document,
/// origin to cite, base directory), as [`Overrides::from_documents`] takes them.
pub fn documents() -> Vec<(Layer, Ordered, Option<String>, Option<String>)> {
    let docs = Ordered::parse(JSON.as_bytes()).expect("repo_overrides.json is valid JSON");
    let Ordered::Array(docs) = docs else {
        panic!("repo_overrides.json is a list of documents");
    };
    docs.iter()
        .map(|d| {
            let origin = d.get("origin").and_then(Ordered::as_str).map(str::to_string);
            let rules = d.get("rules").cloned();
            (
                Layer::Repo,
                rules.unwrap_or(Ordered::Object(Vec::new())),
                origin,
                None,
            )
        })
        .collect()
}

/// The rules of the repo layer alone.
pub fn overrides() -> Overrides {
    Overrides::from_documents(&documents(), Shapes::new())
        .expect("the shipped repo layer parses (tests/tools/test_repo_layer.py)")
}

#[cfg(test)]
mod tests {
    #[test]
    fn the_repo_layer_parses_and_cites_its_file() {
        let rules = super::overrides();
        assert!(!rules.entries().is_empty());
        for r in rules.explain() {
            assert_eq!(r["layer"], "repo");
            assert!(r["origin"].as_str().unwrap().starts_with("repo:aliases.toml#"));
        }
    }
}
