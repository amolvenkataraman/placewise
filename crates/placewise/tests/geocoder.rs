//! The typed API over small packs: every answer equals the Python package's, which
//! tests/search/test_rust_fixture.py writes and checks (`data/`).

use placewise::{Area, EntityOptions, Error, FindOptions, Geocoder, LookupOptions, PlaceKind, Relation};
use serde::Serialize;
use serde_json::Value;

const PACKS: [&str; 3] = [
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/world.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/alpha.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/parkspots.pw"),
];
const ANSWERS: &str = include_str!("data/answers.json");

fn same(ours: &impl Serialize, python: &Value, what: &str) {
    // through text, as Python's: serde_json may read a number's last bit differently than it was
    let ours: Value = serde_json::from_str(&serde_json::to_string(ours).unwrap()).unwrap();
    assert_eq!(&ours, python, "{what}");
}

#[test]
fn answers_are_the_python_packages() {
    let geo = Geocoder::open(PACKS).unwrap();
    let cases: Value = serde_json::from_str(ANSWERS).unwrap();
    for case in cases["lookup"].as_array().unwrap() {
        let (lat, lon) = (case["at"][0].as_f64().unwrap(), case["at"][1].as_f64().unwrap());
        let options = LookupOptions::default().near(case["near"].as_bool().unwrap());
        let got = geo.lookup(lat, lon, &options).unwrap();
        same(&got, &case["result"], &format!("lookup {lat}, {lon}"));
    }
    for case in cases["area"].as_array().unwrap() {
        let b: Vec<f64> = serde_json::from_value(case["box"].clone()).unwrap();
        let area = Area::rect(b[0], b[1], b[2], b[3]).unwrap();
        let got = geo.lookup_area(&area, &LookupOptions::default()).unwrap();
        same(&got, &case["result"], &format!("area {b:?}"));
    }
    for case in cases["find"].as_array().unwrap() {
        let text = case["text"].as_str().unwrap();
        let options = FindOptions::default()
            .geometry(true)
            .prefix(case["prefix"].as_bool().unwrap());
        let got = geo.find(text, &options).unwrap();
        same(&got, &case["result"], &format!("find {text}"));
    }
}

#[test]
fn answers_are_typed() {
    let geo = Geocoder::open(PACKS).unwrap();
    let here = geo.lookup(0.75, -138.25, &LookupOptions::default()).unwrap();
    let country = here.country.as_ref().unwrap();
    assert_eq!(country.kind, PlaceKind::Country);
    assert_eq!(here.matches["country"].relation, Relation::Within);
    assert!(here.certain());
    assert_eq!(here.country_code(), country.codes.get("iso2").map(String::as_str));
    assert_eq!(here.data_version.as_deref(), Some(&*geo.data_version()));

    let again = geo
        .get(&country.id, &EntityOptions::default().geometry(true))
        .unwrap()
        .unwrap();
    assert_eq!(again.place.name, country.name);
    assert!(again.outline.is_some());
    assert!(
        geo.get("geonames:0", &EntityOptions::default())
            .unwrap()
            .is_none()
    );

    let pack = geo.packs().next().unwrap();
    assert_eq!((pack.name.as_str(), pack.version.as_str()), ("world", "2026.11"));

    let few = geo
        .suggest("0.75, -138.25", &FindOptions::default().limit(1))
        .unwrap();
    assert_eq!(few.len(), 1);
}

#[test]
fn errors_say_whose_they_are() {
    let geo = Geocoder::open(PACKS).unwrap();
    let off = geo.lookup(91.0, 0.0, &LookupOptions::default()).unwrap_err();
    assert!(
        matches!(&off, Error::Invalid(m) if m.contains("latitude")),
        "{off}"
    );
    let nowhere = FindOptions::default().countries(["Atlantis"]);
    assert!(matches!(geo.find("x", &nowhere), Err(Error::Invalid(_))));
    assert!(matches!(
        Geocoder::open(["/no/such/pack"]).err(),
        Some(Error::Pack(_))
    ));
    assert!(matches!(
        Geocoder::open::<&str>([]).err(),
        Some(Error::Invalid(_))
    ));
}

#[test]
#[allow(clippy::disallowed_methods)] // whole packs in memory, as the browser's tests hold them
fn a_sessions_packs_change_without_opening_the_kept_ones_again() {
    type Bytes = placewise::pack::pw::Pw<Vec<u8>>;
    let pack = |path: &str| Bytes::open(std::fs::read(path).unwrap()).unwrap();
    let names = |list: &[&str]| list.iter().map(ToString::to_string).collect::<Vec<_>>();
    let answer = |s: &placewise::Session<Bytes>| {
        let at = s.lookup(&[0.75, 0.2], &[-138.25, -138.9], &LookupOptions::default());
        (s.data_version(), at.unwrap())
    };

    let one = placewise::Session::open(vec![pack(PACKS[0])], vec![]).unwrap();
    let both = one
        .with_packs(vec![pack(PACKS[1])], &names(&["world", "alpha"]), vec![])
        .unwrap();
    let fresh = placewise::Session::open(vec![pack(PACKS[0]), pack(PACKS[1])], vec![]).unwrap();
    assert_eq!(answer(&both), answer(&fresh));
    assert!(both.data_version().contains("alpha"));

    let without = both.with_packs(vec![], &names(&["world"]), vec![]).unwrap();
    assert_eq!(answer(&without), answer(&one));

    let missing = both.with_packs(vec![], &names(&["world", "beta"]), vec![]);
    assert!(missing.err().unwrap().to_string().contains("beta"));
}
