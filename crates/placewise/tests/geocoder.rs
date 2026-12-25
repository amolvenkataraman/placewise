//! The typed API over small packs: every answer equals the Python package's, which
//! tests/search/test_rust_fixture.py writes and checks (`data/`).

use placewise::{
    Area, EntityOptions, Error, FindOptions, Geocoder, Label, LookupOptions, PlaceKind, Relation,
};
use serde::Serialize;
use serde_json::Value;

const PACKS: [&str; 3] = [
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/world.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/alpha.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/parkspots.pw"),
];
/// A sea, lakes and reservoirs; parks.
const AREA_PACKS: [&str; 2] = [
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/water.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/parks.pw"),
];
const ANSWERS: &str = include_str!("data/answers.json");
/// Official and drawn towns, drawn postcode areas, and urban outlines that cross them.
const MUNICIPAL_PACKS: [&str; 3] = [
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/municipal-world.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/municipal-towns.pw"),
    concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/municipal.pw"),
];
const MUNICIPAL_ANSWERS: &str = include_str!("data/answers-municipal.json");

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
fn towns_are_the_python_packages() {
    let geo = Geocoder::open(MUNICIPAL_PACKS).unwrap();
    let cases: Value = serde_json::from_str(MUNICIPAL_ANSWERS).unwrap();
    let options = LookupOptions::default();
    for case in cases["lookup"].as_array().unwrap() {
        let (lat, lon) = (case["at"][0].as_f64().unwrap(), case["at"][1].as_f64().unwrap());
        let got = geo.lookup(lat, lon, &options).unwrap();
        same(&got, &case["result"], &format!("lookup {lat}, {lon}"));
    }
    for case in cases["area"].as_array().unwrap() {
        let b: Vec<f64> = serde_json::from_value(case["box"].clone()).unwrap();
        let area = Area::rect(b[0], b[1], b[2], b[3]).unwrap();
        same(
            &geo.lookup_area(&area, &options).unwrap(),
            &case["result"],
            &format!("area {b:?}"),
        );
    }
    for case in cases["get"].as_array().unwrap() {
        let id = case["id"].as_str().unwrap();
        let got = geo.get(id, &EntityOptions::default()).unwrap();
        same(&got, &case["result"], id);
    }
}

#[test]
fn a_unit_beats_the_outline_that_crosses_it_and_a_drawn_one_says_so() {
    let geo = Geocoder::open(MUNICIPAL_PACKS).unwrap();
    let at = |lat, lon| geo.lookup(lat, lon, &LookupOptions::default()).unwrap();
    let r = at(0.75, -139.365);
    assert_eq!(r.city.as_ref().unwrap().name, "Tinyville");
    assert!(r.matches["city"].relation == Relation::Within && !r.matches["city"].derived);
    let drawn = at(0.2, -139.5).matches["city"];
    assert!(drawn.derived && drawn.accuracy == Some(93.5));
    let near = at(0.002, -139.5).matches["city"];
    assert!(near.relation == Relation::Near && near.derived);
    // the smaller place inside the town is a point near, not a border
    let r = at(0.765, -139.5);
    assert_eq!(r.sublocality.as_ref().unwrap().name, "Alpha Docks");
    let m = r.matches["sublocality"];
    assert!(m.relation == Relation::Near && !m.derived && m.accuracy.is_none());
}

#[test]
fn packs_come_in_any_order() {
    // the world pack is read first wherever it is given
    let geo = Geocoder::open(PACKS).unwrap();
    for order in [[1, 0, 2], [1, 2, 0], [2, 0, 1]] {
        let other = Geocoder::open(order.map(|i| PACKS[i])).unwrap();
        assert_eq!(other.packs().next().unwrap().name, "world");
        let cases: Value = serde_json::from_str(ANSWERS).unwrap();
        for case in cases["lookup"].as_array().unwrap() {
            let (lat, lon) = (case["at"][0].as_f64().unwrap(), case["at"][1].as_f64().unwrap());
            let options = LookupOptions::default();
            let mut a = geo.lookup(lat, lon, &options).unwrap();
            let mut b = other.lookup(lat, lon, &options).unwrap();
            (a.data_version, b.data_version) = (None, None);
            assert_eq!(
                serde_json::to_string(&a).unwrap(),
                serde_json::to_string(&b).unwrap()
            );
        }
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

/// Numbers in 0..1, the same on every run.
fn random(seed: &mut u64) -> f64 {
    *seed = seed
        .wrapping_mul(6_364_136_223_846_793_005)
        .wrapping_add(1_442_695_040_888_963_407);
    (*seed >> 33) as f64 / (1u64 << 31) as f64
}

/// Where everything a label is made of is uniform over an area, the label is that of every point
/// in it (at sea without the distance from shore, which varies): on lakes, coasts and in parks.
#[test]
fn an_areas_label_is_that_of_the_points_in_it() {
    let geo = Geocoder::open(PACKS.into_iter().chain(AREA_PACKS)).unwrap();
    let options = LookupOptions::default();
    let label_fields = [
        "country", "admin1", "city", "locality", "within", "water", "disputed",
    ];
    let (mut seed, mut labels) = (7, std::collections::BTreeSet::new());
    for [south, west, north, east] in [
        [0.28, -139.96, 0.47, -139.68], // Lake Alpha and Alpha Pool
        [0.08, -139.72, 0.17, -139.58], // the Southam Reservoir
        [0.55, -139.95, 0.95, -139.55], // parks, and a river
        [-9.0, -161.0, -8.0, -159.0],   // far offshore
        [0.9, -139.9, 1.6, -139.5],     // the coast, and Gamma Bay
    ] {
        for k in 0..60 {
            let half = if k % 2 == 0 { 0.001 } else { 0.01 };
            let lat = south + (north - south) * random(&mut seed);
            let lon = west + (east - west) * random(&mut seed);
            let area = Area::rect(lat - half, lon - half, lat + half, lon + half).unwrap();
            let found = geo.lookup_area(&area, &options).unwrap();
            if found.straddles.iter().any(|f| label_fields.contains(&f.as_str())) {
                continue;
            }
            for _ in 0..30 {
                let y = lat + half * (2.0 * random(&mut seed) - 1.0);
                let x = lon + half * (2.0 * random(&mut seed) - 1.0);
                let point = geo.lookup(y, x, &options).unwrap().label;
                let at_sea = point.split_once(" km ").and_then(|(a, _)| a.rsplit_once(", "));
                assert_eq!(at_sea.map_or(&*point, |(a, _)| a), found.answer.label, "{y}, {x}");
            }
            labels.insert(found.answer.label);
        }
    }
    for want in ["On Lake Alpha", "On the Southam Reservoir", "On the Test Ocean"] {
        assert!(labels.contains(want), "{want}: {labels:?}");
    }
    assert!(labels.iter().any(|l| l.ends_with("Alphaland")), "{labels:?}");
}

#[test]
fn a_label_is_composed_as_asked() {
    let geo = Geocoder::open(PACKS.into_iter().chain(AREA_PACKS)).unwrap();
    let label = |at: (f64, f64), label: Option<Label>| {
        let options = LookupOptions {
            label,
            ..LookupOptions::default()
        };
        let point = geo.lookup(at.0, at.1, &options).unwrap();
        let area = Area::rect(at.0, at.1, at.0, at.1).unwrap();
        let all_over = geo.lookup_area(&area, &options).unwrap().answer;
        assert_eq!(point.label, all_over.label);
        point.label
    };
    let in_park = (0.85, -139.65);
    let no_parks = Label {
        parks: false,
        ..Label::default()
    };
    assert!(label(in_park, None).ends_with("Alpha National Park"));
    assert!(label(in_park, Some(no_parks)).ends_with("Alphaland"));
    let template = placewise::Template::parse("{country}").unwrap();
    let options = LookupOptions::default().label(Label {
        template: Some(template),
        ..Label::default()
    });
    assert_eq!(geo.lookup(0.35, -139.8, &options).unwrap().label, "Alphaland");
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

/// The alpha pack carrying a table of retired ids (tests/search/search_kit.py's `RETIRED`).
const ALPHA_RETIRED: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/alpha-retired.pw");

#[test]
fn a_retired_id_answers_its_successor_and_says_so() {
    let geo = Geocoder::open([PACKS[0], ALPHA_RETIRED, PACKS[2]]).unwrap();
    let how = EntityOptions::default();
    let get = |id: &str| geo.get(id, &how).unwrap();

    let e = get("old:alpha-city").unwrap();
    assert_eq!(e.place.id, "geonames:1");
    assert_eq!(e.redirected_from.as_deref(), Some("old:alpha-city"));
    let now = get("geonames:1").unwrap();
    assert_eq!(now.redirected_from, None);
    assert_eq!(e.place.name, now.place.name);
    // a successor retired in turn is followed
    let e = get("old:older").unwrap();
    assert_eq!(
        (e.place.id.as_str(), e.redirected_from.as_deref()),
        ("geonames:1", Some("old:older"))
    );
    // no successor, or never an id: nothing
    assert!(get("old:gone").is_none());
    assert!(get("old:never").is_none());
    // an id a pack still has answers as before
    assert_eq!(get("geonames:2").unwrap().redirected_from, None);
    // without the table, a retired id is not found
    assert!(
        Geocoder::open(PACKS)
            .unwrap()
            .get("old:alpha-city", &how)
            .unwrap()
            .is_none()
    );
}

#[test]
fn a_rule_naming_a_retired_id_applies_to_its_successor() {
    let mut geo = Geocoder::open([PACKS[0], ALPHA_RETIRED, PACKS[2]]).unwrap();
    let rules =
        r#"{"rename": [{"id": "old:alpha-city", "name": "Alphaburg"}], "hide": [{"id": "old:gone"}]}"#;
    geo.set_overrides(rules, "").unwrap();
    let how = EntityOptions::default();
    assert_eq!(
        geo.get("geonames:1", &how).unwrap().unwrap().place.name,
        "Alphaburg"
    );
    let at = geo.lookup(0.75, -139.5, &LookupOptions::default()).unwrap();
    assert_eq!(at.city.unwrap().name, "Alphaburg");

    let explained = geo.session().explain_overrides();
    let redirected = |kind: &str| {
        explained
            .as_array()
            .unwrap()
            .iter()
            .find(|x| x["layer"] == "app" && x["type"] == kind)
            .map(|x| x["redirected"].clone())
            .unwrap()
    };
    assert_eq!(
        redirected("rename"),
        serde_json::json!([{"from": "old:alpha-city", "to": "geonames:1", "note": "0.1 km"}])
    );
    assert_eq!(
        redirected("hide"),
        serde_json::json!([{"from": "old:gone", "to": null, "note": "ambiguous: two of its name"}])
    );
}
