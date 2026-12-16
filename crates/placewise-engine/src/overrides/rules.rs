//! The rules (`placewise.model.overrides`): their layers, types and fields, read from an
//! overrides document (TOML or JSON parsed to JSON values) and checked as the Python model checks
//! them, and written back in `to_dict()` form.

use serde_json::{Map, Value, json};

use super::area::{Area, number, point, text, unknown};

/// Where rules come from; a higher layer wins.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Layer {
    Data,
    Repo,
    App,
    Local,
}

impl Layer {
    pub fn parse(name: &str) -> Result<Self, String> {
        Ok(match name {
            "data" => Self::Data,
            "repo" => Self::Repo,
            "app" => Self::App,
            "local" => Self::Local,
            _ => return Err(format!("'{name}' is not a valid Layer")),
        })
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Data => "data",
            Self::Repo => "repo",
            Self::App => "app",
            Self::Local => "local",
        }
    }
}

/// The fields a label rule may set.
pub const LABEL_FIELDS: [&str; 8] = [
    "admin1",
    "admin2",
    "borough",
    "city",
    "label",
    "locality",
    "region",
    "sublocality",
];

/// Rule types in their document table names' order (`RULE_TYPES`).
pub const RULE_TYPES: [&str; 8] = [
    "rename", "label", "city", "region", "alias", "hide", "add", "tune",
];

/// One rule.
#[derive(Debug, Clone, PartialEq)]
pub enum Rule {
    Rename {
        id: String,
        name: String,
        aliases: Vec<String>,
    },
    /// `fields` in the document's order.
    Label {
        within: Area,
        fields: Vec<(String, String)>,
    },
    City {
        locality: Option<String>,
        city: String,
        within: Option<Area>,
    },
    Region {
        id: String,
        label: Option<String>,
        aliases: Vec<String>,
        kind: String,
        /// code key ("ca_cd", "id") -> values, in the document's order.
        members: Vec<(String, Vec<Value>)>,
        polygon: Option<String>,
        remove: bool,
    },
    Alias {
        text: String,
        means: String,
        country: Option<String>,
        near: Option<(f64, f64)>,
    },
    Hide {
        id: String,
    },
    Add {
        kind: String,
        name: String,
        point: (f64, f64),
        radius_m: f64,
        id: Option<String>,
        within: Option<Area>,
    },
    /// Knobs as given (`tier` an integer, the rest numbers).
    Tune {
        id: Option<String>,
        kind: Option<String>,
        knobs: Vec<(&'static str, Value)>,
    },
}

/// The knobs a tune rule may set, in order.
pub const TUNE_KNOBS: [&str; 4] = ["tier", "near_km", "fame", "boost"];

impl Rule {
    /// The document table name of the rule's type.
    pub fn type_name(&self) -> &'static str {
        match self {
            Rule::Rename { .. } => "rename",
            Rule::Label { .. } => "label",
            Rule::City { .. } => "city",
            Rule::Region { .. } => "region",
            Rule::Alias { .. } => "alias",
            Rule::Hide { .. } => "hide",
            Rule::Add { .. } => "add",
            Rule::Tune { .. } => "tune",
        }
    }

    /// A rule of table `table` from its document entry; an `origin` key is allowed only when
    /// `allow_origin` (the Python model's `to_dict()` carries it), and is ignored here.
    pub fn parse(table: &str, entry: &Value, allow_origin: bool) -> Result<Rule, String> {
        let m = entry
            .as_object()
            .ok_or_else(|| format!("expected a table, got {}", type_name(entry)))?;
        if !allow_origin && m.contains_key("origin") {
            return Err("'origin' is set by the loader, not in the file".into());
        }
        let get = |k: &str| m.get(k).filter(|v| !v.is_null());
        let req = |k: &str, what: &str| {
            get(k).ok_or_else(|| format!("{what}.__init__() missing required argument: '{k}'"))
        };
        let opt_text = |k: &str| get(k).map(|v| text(v, k)).transpose();
        let strings = |k: &str| -> Result<Vec<String>, String> {
            match get(k) {
                None => Ok(Vec::new()),
                Some(Value::Array(a)) => a.iter().map(|v| text(v, k)).collect(),
                Some(v) => Err(format!("{k}: expected a list, got {v}")),
            }
        };
        let fields: &[&str] = match table {
            "rename" => &["id", "name", "aliases", "origin"],
            "label" => &["within", "fields", "origin"],
            "city" => &["locality", "city", "origin", "within"],
            "region" => &[
                "id", "label", "aliases", "kind", "members", "polygon", "remove", "origin",
            ],
            "alias" => &["text", "means", "country", "near", "origin"],
            "hide" => &["id", "origin"],
            "add" => &["kind", "name", "point", "radius_m", "id", "origin", "within"],
            "tune" => &["id", "kind", "tier", "near_km", "fame", "boost", "origin"],
            _ => {
                return Err(format!(
                    "unknown override type [[{table}]]; known: {}",
                    RULE_TYPES.join(", ")
                ));
            }
        };
        let what = class_name(table);
        unknown(m, fields, what)?;
        Ok(match table {
            "rename" => Rule::Rename {
                id: text(req("id", what)?, "id")?,
                name: text(req("name", what)?, "name")?,
                aliases: strings("aliases")?,
            },
            "label" => {
                let within = Area::parse(req("within", what)?)?;
                let f = req("fields", what)?
                    .as_object()
                    .ok_or("fields: expected a mapping")?;
                if f.is_empty() {
                    return Err("a label rule must set at least one field".into());
                }
                let mut bad: Vec<&str> = f
                    .keys()
                    .map(String::as_str)
                    .filter(|k| !LABEL_FIELDS.contains(k))
                    .collect();
                if !bad.is_empty() {
                    bad.sort_unstable();
                    return Err(format!("label rules can set {:?}, not {bad:?}", LABEL_FIELDS));
                }
                let fields = f
                    .iter()
                    .map(|(k, v)| Ok((k.clone(), text(v, k)?)))
                    .collect::<Result<_, String>>()?;
                Rule::Label { within, fields }
            }
            "city" => {
                let city = opt_text("city")?.unwrap_or_default();
                if city.is_empty() {
                    return Err("a city rule needs a city".into());
                }
                let locality = opt_text("locality")?;
                let within = get("within").map(Area::parse).transpose()?;
                if locality.is_none() == within.is_none() {
                    return Err("a city rule targets exactly one of: locality, within".into());
                }
                Rule::City {
                    locality,
                    city,
                    within,
                }
            }
            "region" => {
                let id = text(req("id", what)?, "id")?;
                let mut members = Vec::new();
                if let Some(v) = get("members") {
                    for (k, codes) in v.as_object().ok_or("members: expected a mapping")? {
                        let codes = codes.as_array().ok_or("members: expected lists")?.clone();
                        members.push((k.clone(), codes));
                    }
                }
                let polygon = opt_text("polygon")?;
                let remove = match get("remove") {
                    None => false,
                    Some(v) => v.as_bool().ok_or("remove: expected true or false")?,
                };
                if !remove && members.is_empty() && polygon.is_none() {
                    return Err(format!(
                        "region '{id}' needs members or a polygon (or remove = true)"
                    ));
                }
                Rule::Region {
                    id,
                    label: opt_text("label")?,
                    aliases: strings("aliases")?,
                    kind: opt_text("kind")?.unwrap_or_else(|| "vernacular".into()),
                    members,
                    polygon,
                    remove,
                }
            }
            "alias" => Rule::Alias {
                text: text(req("text", what)?, "text")?,
                means: text(req("means", what)?, "means")?,
                country: opt_text("country")?,
                near: get("near").map(point).transpose()?,
            },
            "hide" => Rule::Hide {
                id: text(req("id", what)?, "id")?,
            },
            "add" => {
                let kind = place_kind(req("kind", what)?)?;
                let radius_m = get("radius_m")
                    .map(|v| number(v, "radius_m"))
                    .transpose()?
                    .unwrap_or(100.0);
                if radius_m <= 0.0 {
                    return Err("radius must be positive".into());
                }
                Rule::Add {
                    kind,
                    name: text(req("name", what)?, "name")?,
                    point: point(req("point", what)?)?,
                    radius_m,
                    id: opt_text("id")?,
                    within: get("within").map(Area::parse).transpose()?,
                }
            }
            _ => {
                let id = opt_text("id")?;
                let kind = get("kind").map(place_kind).transpose()?;
                if id.is_none() == kind.is_none() {
                    return Err("a tune rule targets exactly one of: id, kind".into());
                }
                let mut knobs = Vec::new();
                for knob in TUNE_KNOBS {
                    if let Some(v) = get(knob) {
                        let v = if knob == "tier" {
                            match v.as_f64() {
                                Some(x) if x.fract() == 0.0 && !v.is_boolean() => json!(x as i64),
                                _ => return Err(format!("tier: expected an integer, got {v}")),
                            }
                        } else {
                            json!(number(v, knob)?)
                        };
                        knobs.push((knob, v));
                    }
                }
                if knobs.is_empty() {
                    return Err("a tune rule must change something".into());
                }
                Rule::Tune { id, kind, knobs }
            }
        })
    }

    /// The rule as the Python model's `to_dict()` writes it, without its origin: fields in
    /// order, None and empty collections left out.
    pub fn to_json(&self) -> Value {
        let mut m = Map::new();
        let mut put = |k: &str, v: Value| {
            let empty = v.is_null()
                || v.as_array().is_some_and(Vec::is_empty)
                || v.as_object().is_some_and(Map::is_empty);
            if !empty {
                m.insert(k.to_string(), v);
            }
        };
        let pt = |(lat, lon): (f64, f64)| json!({"lat": lat, "lon": lon});
        match self {
            Rule::Rename { id, name, aliases } => {
                put("id", json!(id));
                put("name", json!(name));
                put("aliases", json!(aliases));
            }
            Rule::Label { within, fields } => {
                put("within", within.to_json());
                put(
                    "fields",
                    Value::Object(fields.iter().map(|(k, v)| (k.clone(), json!(v))).collect()),
                );
            }
            Rule::City {
                locality,
                city,
                within,
            } => {
                put("locality", json!(locality));
                put("city", json!(city));
                put("within", within.as_ref().map_or(Value::Null, Area::to_json));
            }
            Rule::Region {
                id,
                label,
                aliases,
                kind,
                members,
                polygon,
                remove,
            } => {
                put("id", json!(id));
                put("label", json!(label));
                put("aliases", json!(aliases));
                put("kind", json!(kind));
                put(
                    "members",
                    Value::Object(members.iter().map(|(k, v)| (k.clone(), json!(v))).collect()),
                );
                put("polygon", json!(polygon));
                put("remove", json!(remove));
            }
            Rule::Alias {
                text,
                means,
                country,
                near,
            } => {
                put("text", json!(text));
                put("means", json!(means));
                put("country", json!(country));
                put("near", near.map_or(Value::Null, pt));
            }
            Rule::Hide { id } => put("id", json!(id)),
            Rule::Add {
                kind,
                name,
                point,
                radius_m,
                id,
                within,
            } => {
                put("kind", json!(kind));
                put("name", json!(name));
                put("point", pt(*point));
                put("radius_m", json!(radius_m));
                put("id", json!(id));
                put("within", within.as_ref().map_or(Value::Null, Area::to_json));
            }
            Rule::Tune { id, kind, knobs } => {
                put("id", json!(id));
                put("kind", json!(kind));
                for (k, v) in knobs {
                    put(k, v.clone());
                }
            }
        }
        Value::Object(m)
    }
}

fn class_name(table: &str) -> &'static str {
    match table {
        "rename" => "Rename",
        "label" => "Label",
        "city" => "CityRule",
        "region" => "RegionRule",
        "alias" => "Alias",
        "hide" => "Hide",
        "add" => "Add",
        _ => "Tune",
    }
}

fn type_name(v: &Value) -> &'static str {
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

/// A place kind (`PlaceKind`'s values), checked.
fn place_kind(v: &Value) -> Result<String, String> {
    let k = text(v, "kind")?;
    if crate::reference::Reference::get().place_kinds.contains(&k) || k == "custom" {
        Ok(k)
    } else {
        Err(format!("'{k}' is not a valid PlaceKind"))
    }
}

/// The rules of a parsed overrides document: (table name, rule) in document order, each
/// error naming `origin` and the rule's number through the file.
pub fn parse_document(document: &Value, origin: Option<&str>) -> Result<Vec<(Rule, Option<String>)>, String> {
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
        let entries = entries.as_array().ok_or_else(|| {
            format!("{where_}rule #{n}: write [[{table}]] (an array of tables), not [{table}]")
        })?;
        for entry in entries {
            let n = rules.len() + 1;
            let tag = origin.map(|o| format!("{o}#{n}"));
            let rule = Rule::parse(table, entry, false)
                .map_err(|e| format!("{where_}rule #{n} [[{table}]]: {e}"))?;
            rules.push((rule, tag));
        }
    }
    Ok(rules)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn documents_parse_with_numbered_origins() {
        let doc = json!({
            "rename": [{"id": "a", "name": "A"}],
            "hide": [{"id": "b"}],
            "tune": [{"kind": "airport", "near_km": 5}],
        });
        let rules = parse_document(&doc, Some("repo:x.toml")).unwrap();
        assert_eq!(rules.len(), 3);
        assert_eq!(rules[1].1.as_deref(), Some("repo:x.toml#2"));
        assert_eq!(rules[2].0.to_json(), json!({"kind": "airport", "near_km": 5.0}));
        let bad = parse_document(
            &json!({"rename": [{"id": "a", "name": "A", "colour": 1}]}),
            Some("f"),
        );
        assert_eq!(
            bad.unwrap_err(),
            "f: rule #1 [[rename]]: Rename: unknown field(s) colour"
        );
        let bad = parse_document(&json!({"nope": []}), None).unwrap_err();
        assert!(bad.starts_with("rule #1: unknown override type [[nope]]"));
        assert!(parse_document(&json!({"hide": [{"id": "a", "origin": "x"}]}), None).is_err());
        assert!(
            parse_document(
                &json!({"label": [{"within": {"country": "CA"}, "fields": {"x": "y"}}]}),
                None
            )
            .is_err()
        );
        assert!(
            parse_document(
                &json!({"add": [{"kind": "nope", "name": "n", "point": {"lat": 0, "lon": 0}}]}),
                None
            )
            .is_err()
        );
    }
}
