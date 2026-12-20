//! The override engine on hand-built answers (tests/overrides' kit, as `Result.to_dict()`).

use placewise_pack::Ordered;
use serde_json::{Value, json};

use super::rules::Layer;
use super::{Overrides, Shapes};
use crate::results::label::Composed;

const MISSISSAUGA: (f64, f64) = (43.5890, -79.6441);

fn mississauga() -> Value {
    json!({
        "lat": MISSISSAUGA.0, "lon": MISSISSAUGA.1, "label": "Mississauga, Ontario",
        "country": {"id": "wikidata:Q16", "name": "Canada", "kind": "country", "codes": {"iso2": "CA"}},
        "admin1": {"id": "wikidata:Q1904", "name": "Ontario", "kind": "admin1", "codes": {"iso2": "CA-ON"}},
        "admin2": {"id": "statcan:cd:3521", "name": "Peel", "kind": "admin2", "codes": {"ca_cd": "3521"}},
        "city": {"id": "wikidata:Q50816", "name": "Mississauga", "kind": "locality"},
        "locality": {"id": "wikidata:Q50816", "name": "Mississauga", "kind": "locality"},
        "within": [{"id": "osm:way/kariya-park", "name": "Kariya Park", "kind": "park", "tier": 3}],
        "near": [
            {"place": {"id": "wikidata:Q1062", "name": "Lake Ontario", "kind": "water"}, "relation": "near", "distance_km": 4.0},
            {"place": {"id": "osm:way/rattray-marsh", "name": "Rattray Marsh", "kind": "park", "tier": 3}, "relation": "near", "distance_km": 6.0},
        ],
        "airport": {"place": {"id": "wikidata:Q29415", "name": "Toronto Pearson International Airport", "kind": "airport", "codes": {"iata": "YYZ"}}, "relation": "near", "distance_km": 7.0},
        "sources": {"locality": "data:can-2026.11"},
        "matches": {"locality": {"relation": "within", "distance_km": 0.0}, "city": {"relation": "near", "distance_km": 1.0}},
    })
}

/// A document of these tests: rules of one table, or whose order between tables doesn't matter.
fn ordered(doc: &Value) -> Ordered {
    Ordered::parse(doc.to_string().as_bytes()).unwrap()
}

fn engine(layers: &[(&str, Value)]) -> Overrides {
    let docs: Vec<_> = layers
        .iter()
        .map(|(l, d)| {
            (
                Layer::parse(l).unwrap(),
                ordered(d),
                Some(format!("{l}:{l}.toml")),
                None,
            )
        })
        .collect();
    Overrides::from_documents(&docs, Shapes::new()).unwrap()
}

fn apply(e: &Overrides) -> Value {
    e.apply(&mississauga(), MISSISSAUGA.0, MISSISSAUGA.1)
        .unwrap()
        .result
}

#[test]
fn precedence_is_by_layer_then_rule_order() {
    let rename = |n: &str| json!({"rename": [{"id": "wikidata:Q50816", "name": n}]});
    let e = engine(&[
        ("local", rename("local")),
        ("repo", rename("repo")),
        ("app", rename("app")),
    ]);
    let out = apply(&e);
    assert_eq!(out["locality"]["name"], "local");
    assert_eq!(out["locality"]["aliases"], json!(["Mississauga", "repo", "app"]));
    assert_eq!(out["sources"]["locality"], "override:local:local.toml#1");
    // a rename keeps the field's match: the same place
    assert_eq!(out["matches"], mississauga()["matches"]);
    let origins: Vec<_> = e.explain().iter().map(|r| r["origin"].clone()).collect();
    assert_eq!(
        origins,
        [
            json!("repo:repo.toml#1"),
            json!("app:app.toml#1"),
            json!("local:local.toml#1")
        ]
    );
}

#[test]
fn nothing_applies_and_nothing_changes() {
    let e = engine(&[]);
    assert_eq!(apply(&e), mississauga());
    let e = engine(&[("repo", json!({"rename": [{"id": "elsewhere", "name": "X"}]}))]);
    assert_eq!(apply(&e), mississauga());
}

#[test]
fn city_rules_replace_the_place_and_its_match() {
    let e = engine(&[(
        "repo",
        json!({"city": [{"locality": "wikidata:Q50816", "city": "Toronto"}]}),
    )]);
    let applied = e.apply(&mississauga(), MISSISSAUGA.0, MISSISSAUGA.1).unwrap();
    let out = &applied.result;
    assert_eq!(
        out["city"],
        json!({"id": "override:repo:repo.toml#1", "name": "Toronto", "kind": "locality"})
    );
    assert!(out["matches"].get("city").is_none() && out["matches"].get("locality").is_some());
    assert_eq!(applied.names_changed.as_deref(), Some("repo:repo.toml#1"));
    let mut a = applied.clone();
    a.relabel(|r| Composed {
        text: format!("{}, x", r["city"]["name"].as_str().unwrap()),
        ..Composed::one("city", "Toronto")
    });
    assert_eq!(a.result["label"], "Toronto, x");
    assert_eq!(
        a.result["label_parts"],
        json!([{"field": "city", "name": "Toronto"}])
    );
    assert_eq!(a.result["sources"]["label"], "override:repo:repo.toml#1");
}

#[test]
fn labels_regions_hide_and_add() {
    // not in alphabetical order: each rule is cited by its place in the document
    let doc = r#"{
        "label": [{"within": {"country": "CA"}, "fields": {"label": "Sauga!", "sublocality": "Cooksville", "region": "GTA"}}],
        "region": [{"id": "region:gta", "label": "Greater Toronto", "members": {"ca_cd": ["3521"]}}],
        "hide": [{"id": "osm:way/kariya-park"}, {"id": "wikidata:Q29415"}],
        "add": [{"kind": "park", "name": "Civic Square", "point": {"lat": 43.589, "lon": -79.6441}, "id": "x:civic"}]
    }"#;
    let docs = [(
        Layer::Local,
        Ordered::parse(doc.as_bytes()).unwrap(),
        Some("local:local.toml".to_string()),
        None,
    )];
    let applied = Overrides::from_documents(&docs, Shapes::new())
        .unwrap()
        .apply(&mississauga(), MISSISSAUGA.0, MISSISSAUGA.1)
        .unwrap();
    let out = applied.result;
    assert_eq!(out["label"], "Sauga!");
    assert!(applied.label_set);
    assert_eq!(
        out["sublocality"]["id"],
        "override:local:local.toml#1/sublocality"
    );
    let regions: Vec<_> = out["regions"]
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r["name"].clone())
        .collect();
    assert_eq!(regions, [json!("GTA"), json!("Greater Toronto")]);
    assert_eq!(
        out["within"],
        json!([{"id": "x:civic", "name": "Civic Square", "kind": "park", "point": {"lat": 43.589, "lon": -79.6441}}])
    );
    assert!(out["airport"].is_null() && out["sources"]["airport"] == "override:local:local.toml#4");
}

#[test]
fn tune_retiers_and_trims_near() {
    let e = engine(&[
        (
            "repo",
            json!({"tune": [{"id": "osm:way/kariya-park", "tier": 2}, {"kind": "park", "near_km": 5, "boost": 1.5}]}),
        ),
        ("local", json!({"tune": [{"id": "wikidata:Q1062", "near_km": 3}]})),
    ]);
    let out = apply(&e);
    assert_eq!(out["within"][0]["tier"], 2);
    assert_eq!(out["near"].as_array().unwrap().len(), 0);
    assert_eq!(out["sources"]["near"], "override:repo:repo.toml#2");
    assert_eq!(
        e.tuning(None, Some("park")),
        [("near_km", json!(5.0)), ("boost", json!(1.5))]
    );
}

#[test]
fn names_resolve_by_precedence() {
    let e = engine(&[
        (
            "repo",
            json!({"alias": [{"text": "GTA", "means": "region:gta"}, {"text": "The Six", "means": "t", "country": "US"}]}),
        ),
        (
            "local",
            json!({"rename": [{"id": "region:gta2", "name": "gta"}], "hide": [{"id": "gone"}], "alias": [{"text": "gta", "means": "gone"}]}),
        ),
    ]);
    assert_eq!(
        e.resolve_name("  gta ", None, None),
        ["region:gta2", "region:gta"]
    );
    assert!(e.resolve_name("the six", Some("CA"), None).is_empty());
    assert_eq!(e.resolve_name("THE  SIX", None, None), ["t"]);
}

#[test]
fn geojson_areas_read_or_fail_where_they_apply() {
    let doc = json!({"label": [{"within": {"geojson": "a.geojson"}, "fields": {"city": "In"}}]});
    let docs = [(
        Layer::Local,
        ordered(&doc),
        Some("local:l.toml".to_string()),
        Some("/d".to_string()),
    )];
    let e = Overrides::from_documents(&docs, Shapes::new()).unwrap();
    assert!(e.apply(&mississauga(), MISSISSAUGA.0, MISSISSAUGA.1).is_err());
    let square =
        json!({"type": "Polygon", "coordinates": [[[-80, 43], [-79, 43], [-79, 44], [-80, 44], [-80, 43]]]});
    let mut shapes = Shapes::new();
    shapes.insert(
        (Some("/d".into()), "a.geojson".into()),
        Ok(super::area::read_geojson(&square).unwrap().into()),
    );
    let e = Overrides::from_documents(&docs, shapes).unwrap();
    assert_eq!(apply(&e)["city"]["name"], "In");
}
