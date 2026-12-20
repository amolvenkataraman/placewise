//! Overrides documents: the `[[type]]` tables of a file (TOML or JSON, parsed to JSON values),
//! read rule by rule, each error naming the file and the rule's number through it.

use placewise_pack::Ordered;
use serde_json::Value;

use super::rules::{RULE_TYPES, Rule};

/// Python's name of a value's type, for error messages.
pub fn type_name(v: &Value) -> &'static str {
    match v {
        Value::Null => "NoneType",
        Value::Bool(_) => "bool",
        Value::Number(n) if n.is_f64() => "float",
        Value::Number(_) => "int",
        Value::String(_) => "str",
        Value::Array(_) => "list",
        Value::Object(_) => "dict",
    }
}

/// The rules of a parsed overrides document: (table name, rule) in document order, each
/// error naming `origin` and the rule's number through the file.
pub fn parse_document(
    document: &Ordered,
    origin: Option<&str>,
) -> Result<Vec<(Rule, Option<String>)>, String> {
    let where_ = origin.map_or(String::new(), |o| format!("{o}: "));
    let doc = document
        .as_object()
        .ok_or_else(|| format!("{where_}an overrides document is a mapping of [[type]] tables"))?;
    let mut rules = Vec::new();
    for (table, entries) in doc {
        let n = rules.len() + 1;
        if !RULE_TYPES.contains(&table.as_str()) {
            return Err(format!(
                "{where_}rule #{n}: unknown override type [[{table}]]; known: {}",
                RULE_TYPES.join(", ")
            ));
        }
        let Ordered::Array(entries) = entries else {
            return Err(format!(
                "{where_}rule #{n}: write [[{table}]] (an array of tables), not [{table}]"
            ));
        };
        for entry in entries {
            let n = rules.len() + 1;
            let tag = origin.map(|o| format!("{o}#{n}"));
            let rule = Rule::parse(table, &entry.to_value(), false)
                .map_err(|e| format!("{where_}rule #{n} [[{table}]]: {e}"))?;
            rules.push((rule, tag));
        }
    }
    Ok(rules)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn parse_document(doc: &str, origin: Option<&str>) -> Result<Vec<(Rule, Option<String>)>, String> {
        super::parse_document(&Ordered::parse(doc.as_bytes()).unwrap(), origin)
    }

    #[test]
    fn documents_parse_with_numbered_origins() {
        // not in alphabetical order: the rules apply in the document's
        let doc = r#"{
            "rename": [{"id": "a", "name": "A"}],
            "hide": [{"id": "b"}],
            "tune": [{"kind": "airport", "near_km": 5}]
        }"#;
        let rules = parse_document(doc, Some("repo:x.toml")).unwrap();
        assert_eq!(rules.len(), 3);
        assert_eq!(rules[1].1.as_deref(), Some("repo:x.toml#2"));
        assert_eq!(rules[2].0.to_json(), json!({"kind": "airport", "near_km": 5.0}));
        let bad = parse_document(
            r#"{"rename": [{"id": "a", "name": "A", "colour": 1}]}"#,
            Some("f"),
        );
        assert_eq!(
            bad.unwrap_err(),
            "f: rule #1 [[rename]]: Rename: unknown field(s) colour"
        );
        let bad = parse_document(r#"{"nope": []}"#, None).unwrap_err();
        assert!(bad.starts_with("rule #1: unknown override type [[nope]]"));
        assert!(parse_document(r#"{"hide": [{"id": "a", "origin": "x"}]}"#, None).is_err());
        assert!(
            parse_document(
                r#"{"label": [{"within": {"country": "CA"}, "fields": {"x": "y"}}]}"#,
                None
            )
            .is_err()
        );
        assert!(
            parse_document(
                r#"{"add": [{"kind": "nope", "name": "n", "point": {"lat": 0, "lon": 0}}]}"#,
                None
            )
            .is_err()
        );
    }
}
