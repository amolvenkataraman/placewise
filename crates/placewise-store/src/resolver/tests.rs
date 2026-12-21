//! The resolver on a small index (tests/store/resolve/resolve_kit.py's, in part). The Python suite
//! (tests/store/resolve/) runs every case through this code too, via `placewise._core`.

use serde_json::{Value, json};

use super::prefs::fmt_g;
use super::{Preferences, ResolveError, resolve_json};

fn pack(kind: &str, covers: &[&str], size: u64, bbox: [f64; 4], langs: &[&str], requires: &[&str]) -> Value {
    let languages: serde_json::Map<String, Value> =
        langs.iter().map(|l| ((*l).to_owned(), json!(100))).collect();
    json!({"kind": kind, "covers": covers, "bbox": bbox, "languages": languages, "requires": requires,
           "fallback": if kind == "country" { vec!["world"] } else { vec![] },
           "size_bytes": size, "installed_bytes": 2 * size, "head_bytes": size / 100})
}

fn index() -> Value {
    let world = [-90.0, -180.0, 90.0, 180.0];
    let hk = [22.1, 113.8, 22.6, 114.5];
    let mut packs = json!({
        "world": pack("base", &["*"], 20_000, world, &["en"], &[]),
        "hkg": pack("country", &["HK"], 800, hk, &["zh-Hant-HK", "en"], &[]),
        "melanesia": pack("country", &["FJ", "PG"], 2_600, [-22.0, 140.0, -1.0, -178.0], &["en"], &[]),
        "hkg-names-zh-hans": pack("names", &["HK"], 40, hk, &["zh-Hans"], &["hkg"]),
        "world-names-zh-hans-eastern-asia":
            pack("names", &["CN", "HK", "MO", "TW"], 600, [18.0, 73.0, 54.0, 135.0], &["zh-Hans"], &["world"]),
    });
    packs["world"]["worldviews"] = json!(["de_facto", "IN"]);
    json!({"schema": 3, "version": "2027.01", "packs": packs})
}

fn names(out: &Value, key: &str) -> Vec<String> {
    out[key]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c["name"].as_str().unwrap().to_owned())
        .collect()
}

fn run(prefs: Value, installed: Value, allow_replace: bool) -> Result<Value, ResolveError> {
    resolve_json(&index(), &prefs, &installed, allow_replace)
}

#[test]
fn hong_kong_with_simplified_chinese_names() {
    let out = run(
        json!({"languages": ["local", "zh-Hans"], "regions": ["hk"]}),
        json!({}),
        true,
    )
    .unwrap();
    assert_eq!(
        names(&out, "packs"),
        [
            "world",
            "hkg",
            "hkg-names-zh-hans",
            "world-names-zh-hans-eastern-asia"
        ]
    );
    assert_eq!(
        out["packs"][1]["reasons"],
        json!(["country: covers HK", "required by hkg-names-zh-hans"])
    );
    assert_eq!(out["download_bytes"], 21_440);
    assert_eq!(out["gaps"], json!([]));
}

#[test]
fn fallbacks_are_optional_and_a_bbox_crosses_the_antimeridian() {
    let out = run(
        json!({"regions": [[-19, 177, -16, -179]], "kinds": ["country"]}),
        json!({}),
        true,
    )
    .unwrap();
    assert_eq!(names(&out, "packs"), ["melanesia"]);
    assert_eq!(
        out["packs"][0]["reasons"],
        json!(["country: covers bbox -19,177,-16,-179"])
    );
    assert_eq!(names(&out, "optional"), ["world"]);
}

#[test]
fn installed_packs_are_kept_replaced_or_refused() {
    let installed = json!({"world": "2027.01", "hkg": "2026.11.1", "melanesia": "2026.11.1"});
    let out = run(json!({"regions": ["HK"]}), installed.clone(), true).unwrap();
    let actions: Vec<&str> = out["packs"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c["action"].as_str().unwrap())
        .collect();
    assert_eq!(actions, ["keep", "replace"]);
    assert_eq!(out["stale"], json!([["melanesia", "2026.11.1"]]));
    let err = run(json!({"regions": ["HK"]}), installed, false).unwrap_err();
    assert!(
        err.mixed_version && err.message.contains("hkg, melanesia"),
        "{err}"
    );
}

#[test]
fn packs_listed_from_an_earlier_release_are_kept() {
    let mut doc = index();
    doc["version"] = json!("2027.02");
    doc["packs"]["world"]["version"] = json!("2027.01");
    // world unchanged since 2027.01, hkg published again in 2027.02
    let installed = json!({"world": "2027.01", "hkg": "2027.01"});
    let out = resolve_json(&doc, &json!({"regions": ["HK"]}), &installed, true).unwrap();
    let actions: Vec<(&str, &str)> = out["packs"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| (c["name"].as_str().unwrap(), c["action"].as_str().unwrap()))
        .collect();
    assert_eq!(actions, [("world", "keep"), ("hkg", "replace")]);
    assert_eq!(out["download_bytes"], 800);
    // world is no stale pack outside the set either, at the version its release lists
    let out = resolve_json(
        &doc,
        &json!({"regions": ["HK"], "kinds": ["country"]}),
        &installed,
        true,
    )
    .unwrap();
    assert_eq!(out["stale"], json!([]));
    // a locked store keeps world and refuses only the pack it would have to replace
    let err = resolve_json(&doc, &json!({"regions": ["HK"]}), &installed, false).unwrap_err();
    assert!(
        err.mixed_version && err.message.contains("hkg") && !err.message.contains("world"),
        "{err}"
    );
    // a pack of a later release than its index's is no part of it
    doc["packs"]["world"]["version"] = json!("2027.03");
    let err = resolve_json(&doc, &json!({}), &json!({}), true).unwrap_err();
    assert!(
        !err.mixed_version && err.message.contains("'world' at 2027.03"),
        "{err}"
    );
}

#[test]
fn gaps_name_what_answers_instead() {
    let out = run(
        json!({"languages": ["eo"], "regions": ["FR"], "worldviews": ["XX"]}),
        json!({}),
        true,
    )
    .unwrap();
    let gaps: Vec<(&str, &str)> = out["gaps"]
        .as_array()
        .unwrap()
        .iter()
        .map(|g| (g["what"].as_str().unwrap(), g["value"].as_str().unwrap()))
        .collect();
    assert_eq!(
        gaps,
        [("kind", "country"), ("language", "eo"), ("worldview", "XX")]
    );
}

#[test]
fn preferences_are_canonical_and_checked() {
    let p = Preferences::from_json(&json!({"languages": ["ta", "local", "ta"],
        "regions": ["in-tn", "*", [1, 2, 3, 4]], "kinds": ["country", "base"]}))
    .unwrap();
    assert_eq!(
        p.to_json()["regions"],
        json!(["*", "IN-TN", [1.0, 2.0, 3.0, 4.0]])
    );
    assert_eq!(p.languages, ["ta", "local"]);
    for (bad, message) in [
        (json!({"regions": ["India"]}), "ISO 3166"),
        (json!({"regions": [[10, 0, 5, 1]]}), "out of range"),
        (json!({"regions": [[1, 2, 3]]}), "four numbers"),
        (json!({"languages": ["english please"]}), "BCP-47"),
        (json!({"kinds": ["names"]}), "follow from languages"),
        (json!({"region_languages": {"Tamil Nadu": ["ta"]}}), "ISO 3166"),
    ] {
        let err = Preferences::from_json(&bad).unwrap_err();
        assert!(err.message.contains(message), "{bad}: {err}");
    }
}

#[test]
fn numbers_are_written_as_python_writes_them() {
    for (v, s) in [
        (0.0, "0"),
        (80.0, "80"),
        (12.8, "12.8"),
        (-179.5, "-179.5"),
        (1e-5, "1e-05"),
        (1234567.0, "1.23457e+06"),
        (0.0001, "0.0001"),
        (1.0 / 3.0, "0.333333"),
    ] {
        assert_eq!(fmt_g(v), s);
    }
}

/// The cross-client matrix (tests/store/resolve/resolve-matrix.json, written through the Python
/// binding and checked by npm's too): natively, every case resolves as recorded.
#[test]
fn the_cross_client_matrix() {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/store/resolve/resolve-matrix.json");
    let Ok(text) = std::fs::read_to_string(&path) else {
        return; // a crate outside the repository
    };
    let matrix: Value = serde_json::from_str(&text).unwrap();
    let cases = matrix["cases"].as_array().unwrap();
    assert!(cases.len() > 250);
    for (i, case) in cases.iter().enumerate() {
        let index = &matrix["indexes"][case["index"].as_str().unwrap()];
        let allow = case["allow_replace"].as_bool().unwrap();
        let got = resolve_json(index, &case["preferences"], &case["installed"], allow)
            .unwrap_or_else(|e| json!({"error": e.message, "mixed_version": e.mixed_version}));
        assert_eq!(got, case["expected"], "case {i}");
    }
}
