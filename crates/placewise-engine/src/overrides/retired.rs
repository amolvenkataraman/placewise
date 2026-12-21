//! Rules naming an id a release retired follow it to its successor (docs/overrides.md, "Retired
//! ids"), through the same resolver `get()` uses (`placewise_pack::retired::resolve`).
//!
//! A rule names places by id in `rename`, `hide` and `tune` (`id`), `city` (`locality`), `alias`
//! (`means`), `region` (members by `id`) and any `within = { place = ... }`. An `add` rule's own
//! `id` and a region's own `id` name what the rule makes, and are left as written.

use placewise_pack::Redirect;
use serde_json::{Value, json};

use super::area::Area;
use super::rules::Rule;

fn follow(id: &mut String, resolve: &dyn Fn(&str) -> Option<Redirect>, out: &mut Vec<Redirect>) {
    if let Some(r) = resolve(id) {
        if let Some(to) = &r.to {
            id.clone_from(to);
        }
        out.push(r);
    }
}

fn follow_area(area: Option<&mut Area>, resolve: &dyn Fn(&str) -> Option<Redirect>, out: &mut Vec<Redirect>) {
    if let Some(Area::Place(id)) = area {
        follow(id, resolve, out);
    }
}

impl Rule {
    /// Replace every place id the rule names that `resolve` says was retired by its successor; what
    /// was found, in the rule's order. An id retired with no successor stays as written (the rule
    /// then matches nothing) and is listed with `to` None.
    pub fn redirect(&mut self, resolve: &dyn Fn(&str) -> Option<Redirect>) -> Vec<Redirect> {
        let mut out = Vec::new();
        match self {
            Rule::Rename { id, .. } | Rule::Hide { id } | Rule::Tune { id: Some(id), .. } => {
                follow(id, resolve, &mut out);
            }
            Rule::Alias { means, .. } => follow(means, resolve, &mut out),
            Rule::City { locality, within, .. } => {
                if let Some(l) = locality {
                    follow(l, resolve, &mut out);
                }
                follow_area(within.as_mut(), resolve, &mut out);
            }
            Rule::Label { within, .. } => follow_area(Some(within), resolve, &mut out),
            Rule::Add { within, .. } => follow_area(within.as_mut(), resolve, &mut out),
            Rule::Region { members, .. } => {
                for (_, values) in members.iter_mut().filter(|(k, _)| k == "id") {
                    for v in values.iter_mut() {
                        if let Value::String(s) = v {
                            follow(s, resolve, &mut out);
                        }
                    }
                }
            }
            Rule::Tune { id: None, .. } => {}
        }
        out
    }
}

/// `explain()`'s `redirected`: [{"from", "to", "note"}], `to` null for an id with no successor.
pub fn redirects_json(redirects: &[Redirect]) -> Value {
    Value::Array(
        redirects
            .iter()
            .map(|r| json!({"from": r.from, "to": r.to, "note": r.note}))
            .collect(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use placewise_pack::retired::{Retired, resolve};

    fn resolver() -> impl Fn(&str) -> Option<Redirect> {
        let t = Retired::from_entries([
            ("lgd:state:29", Some("iso:IN-KA"), ""),
            ("lgd:ulb:1", None, "ambiguous"),
        ]);
        move |id| resolve([&t], id)
    }

    fn parsed(table: &str, doc: Value) -> Rule {
        Rule::parse(table, &doc, false).unwrap()
    }

    #[test]
    fn a_rename_of_a_retired_id_renames_its_successor() {
        let mut rule = parsed("rename", json!({"id": "lgd:state:29", "name": "Karunadu"}));
        let found = rule.redirect(&resolver());
        assert_eq!(found.len(), 1);
        assert_eq!(rule.to_json()["id"], "iso:IN-KA");
    }

    #[test]
    fn region_members_and_areas_follow_and_other_ids_stay() {
        let mut rule = parsed(
            "region",
            json!({"id": "region:x", "label": "X", "members": {"id": ["lgd:state:29", "iso:IN-TN"]}}),
        );
        rule.redirect(&resolver());
        let doc = rule.to_json();
        assert_eq!(doc["id"], "region:x");
        assert_eq!(doc["members"]["id"], json!(["iso:IN-KA", "iso:IN-TN"]));
        let mut rule = parsed(
            "label",
            json!({"within": {"place": "lgd:state:29"}, "fields": {"city": "B"}}),
        );
        rule.redirect(&resolver());
        assert_eq!(rule.to_json()["within"]["place"], "iso:IN-KA");
    }

    #[test]
    fn an_id_with_no_successor_stays_and_is_listed() {
        let mut rule = parsed("hide", json!({"id": "lgd:ulb:1"}));
        let found = rule.redirect(&resolver());
        assert_eq!(rule.to_json()["id"], "lgd:ulb:1");
        assert_eq!(found[0].to, None);
        assert_eq!(redirects_json(&found)[0]["to"], Value::Null);
    }
}
