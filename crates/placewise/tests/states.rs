//! Official states over the world pack's outlines: every answer equals the Python package's, which
//! tests/search/test_rust_states_fixture.py writes and checks (`data/`).

use placewise::{Area, EntityOptions, FindOptions, Geocoder, LookupOptions};
use serde::Serialize;
use serde_json::Value;

const PACKS: [&str; 2] = [
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/states-world.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/states.pw"),
];
const ANSWERS: &str = include_str!("data/answers-states.json");

fn same(ours: &impl Serialize, python: &Value, what: &str) {
    // through text, as Python's: serde_json may read a number's last bit differently than it was
    let ours: Value = serde_json::from_str(&serde_json::to_string(ours).unwrap()).unwrap();
    assert_eq!(&ours, python, "{what}");
}

#[test]
fn states_are_the_python_packages() {
    let geo = Geocoder::open(PACKS).unwrap();
    let cases: Value = serde_json::from_str(ANSWERS).unwrap();
    let options = LookupOptions::default();
    for case in cases["lookup"].as_array().unwrap() {
        let (lat, lon) = (case["at"][0].as_f64().unwrap(), case["at"][1].as_f64().unwrap());
        let got = geo.lookup(lat, lon, &options).unwrap();
        same(&got, &case["result"], &format!("lookup {lat}, {lon}"));
    }
    for case in cases["area"].as_array().unwrap() {
        let b: Vec<f64> = serde_json::from_value(case["box"].clone()).unwrap();
        let area = Area::rect(b[0], b[1], b[2], b[3]).unwrap();
        let got = geo.lookup_area(&area, &options).unwrap();
        same(&got, &case["result"], &format!("area {b:?}"));
    }
    for case in cases["get"].as_array().unwrap() {
        let id = case["id"].as_str().unwrap();
        same(
            &geo.get(id, &EntityOptions::default()).unwrap(),
            &case["result"],
            id,
        );
    }
    for case in cases["find"].as_array().unwrap() {
        let text = case["text"].as_str().unwrap();
        let got = geo.find(text, &FindOptions::default().geometry(true)).unwrap();
        same(&got, &case["result"], &format!("find {text}"));
    }
}
