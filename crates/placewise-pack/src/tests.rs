//! A whole pack built in memory, read end to end: manifests, polygon queries, strings, derived
//! ids, the name index, verify.

use sha2::{Digest, Sha256};

use crate::npy::tests::npy;
use crate::{DirContainer, Error, MemFiles, Pack};

const E: i32 = 10_000_000;

fn i32s(v: &[i32]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

fn i64s(v: &[i64]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

/// Strings as a layer stores them: blob and offsets, string 0 empty.
fn strings(list: &[&str]) -> (Vec<u8>, Vec<u8>) {
    let mut blob = Vec::new();
    let mut idx = vec![0i64, 0];
    for s in list {
        blob.extend_from_slice(s.as_bytes());
        idx.push(blob.len() as i64);
    }
    (blob, npy("<i8", &[idx.len()], &i64s(&idx)))
}

/// A pack with `areas`: 0 a 10° square with a 2° hole at its middle, 1 a box overlapping its
/// north-east corner; and `posts`: three points whose ids derive from a template.
fn files() -> MemFiles {
    let mut f = MemFiles::default();
    let mut put = |path: &str, data: Vec<u8>| f.insert(path, data);
    // areas: square (0..10, 0..10) with hole (4..6, 4..6); box (8..12, 8..12)
    let lat = [0, 0, 10, 10, 4, 6, 6, 4, 8, 8, 12, 12].map(|d| d * E);
    let lon = [0, 10, 10, 0, 4, 4, 6, 6, 8, 12, 12, 8].map(|d| d * E);
    put("areas/geom/lat.npy", npy("<i4", &[12], &i32s(&lat)));
    put("areas/geom/lon.npy", npy("<i4", &[12], &i32s(&lon)));
    put("areas/geom/ring.npy", npy("<i8", &[4], &i64s(&[0, 4, 8, 12])));
    put("areas/geom/part.npy", npy("<i8", &[3], &i64s(&[0, 2, 3])));
    put("areas/geom/feature.npy", npy("<i8", &[3], &i64s(&[0, 1, 2])));
    let bbox = [0, 0, 10, 10, 8, 8, 12, 12].map(|d| d * E);
    put("areas/geom/bbox.npy", npy("<i4", &[2, 4], &i32s(&bbox)));
    // a 10° grid cut to world rows 9..10, columns 18..19: both features in every cell
    put(
        "areas/grid/meta.json",
        br#"{"cell_deg": 10.0, "rows": 2, "cols": 2, "row0": 9, "col0": 18}"#.to_vec(),
    );
    put("areas/grid/cell.npy", npy("<i8", &[5], &i64s(&[0, 2, 4, 6, 8])));
    put(
        "areas/grid/items.npy",
        npy("<i4", &[8], &i32s(&[0, 1, 0, 1, 0, 1, 0, 1])),
    );
    put(
        "areas/grid/inside.npy",
        npy("<i4", &[4], &i32s(&[-1, -1, -1, -1])),
    );
    let (blob, idx) = strings(&["sq", "Square", "bx", "Box"]);
    put("areas/strings.bin", blob);
    put("areas/strings.idx.npy", idx);
    put("areas/col/id.npy", npy("<i4", &[2], &i32s(&[1, 3])));
    put("areas/col/name.npy", npy("<i4", &[2], &i32s(&[2, 4])));
    put(
        "areas/layer.json",
        br#"{"name": "areas", "kind": "polygon", "count": 2, "sources": ["synthetic"],
             "fields": {"id": {"type": "str"}, "name": {"type": "str"}}, "coords": "e7"}"#
            .to_vec(),
    );
    // posts: ids postal:{country}:{name:compact}, repeated codes numbered; row 2 an exception
    put("posts/geom/lat.npy", npy("<i4", &[3], &i32s(&[E, 2 * E, 3 * E])));
    put("posts/geom/lon.npy", npy("<i4", &[3], &i32s(&[E, 2 * E, 3 * E])));
    let (blob, idx) = strings(&["CA", "K1A 0B1", "special:1"]);
    put("posts/strings.bin", blob);
    put("posts/strings.idx.npy", idx);
    put("posts/col/country.npy", npy("<i4", &[3], &i32s(&[1, 1, 1])));
    put("posts/col/name.npy", npy("<i4", &[3], &i32s(&[2, 2, 2])));
    put("posts/col/id.except_rows.npy", npy("<i4", &[1], &i32s(&[2])));
    put("posts/col/id.except_ids.npy", npy("<i4", &[1], &i32s(&[3])));
    put(
        "posts/layer.json",
        br#"{"name": "posts", "kind": "point", "count": 3, "sources": ["synthetic"],
             "fields": {"id": {"type": "str", "template": "postal:{country}:{name:compact}",
                               "repeat": ":{n}", "exceptions": 1},
                        "country": {"type": "str"}, "name": {"type": "str"}}}"#
            .to_vec(),
    );
    // a name index over areas: keys "box", "square" (one entry each), no codes
    let key_blob = b"boxsquare".to_vec();
    put("names/name_keys.bin", key_blob);
    put("names/name_keys.idx.npy", npy("<i4", &[3], &i32s(&[0, 3, 9])));
    put("names/name_start.npy", npy("<i4", &[3], &i32s(&[0, 1, 2])));
    put("names/code_keys.bin", Vec::new());
    put("names/code_keys.idx.npy", npy("<i4", &[1], &i32s(&[0])));
    put("names/code_start.npy", npy("<i4", &[1], &i32s(&[0])));
    put("names/layer.npy", npy("|u1", &[2], &[0, 0]));
    put("names/row.npy", npy("<i4", &[2], &i32s(&[1, 0])));
    put("names/kind.npy", npy("|u1", &[2], &[3, 3]));
    put(
        "names/rank.npy",
        npy(
            "<f4",
            &[2],
            &[0.5f32, 0.25]
                .iter()
                .flat_map(|x| x.to_le_bytes())
                .collect::<Vec<_>>(),
        ),
    );
    put("names/name_kind.npy", npy("|u1", &[2], &[0, 0]));
    put("names/ids/areas.npy", npy("<i4", &[2], &i32s(&[1, 0]))); // "bx" < "sq"
    put(
        "names/names.json",
        br#"{"format": 1, "layers": ["areas"], "kinds": [], "name_kinds": [], "entries": 2, "names": 2, "codes": 0}"#
            .to_vec(),
    );
    let mut listed = serde_json::Map::new();
    for (path, data) in &f.0 {
        let sha: String = Sha256::digest(data).iter().map(|b| format!("{b:02x}")).collect();
        listed.insert(
            path.clone(),
            serde_json::json!({"sha256": sha, "size": data.len()}),
        );
    }
    let manifest = serde_json::json!({"schema": 2, "name": "test", "version": "2026.11",
        "layers": ["areas", "posts"], "sources": ["synthetic"], "files": listed});
    f.insert("pack.json", serde_json::to_vec(&manifest).unwrap());
    f
}

fn open(f: MemFiles) -> Pack<DirContainer<MemFiles>> {
    Pack::open(DirContainer::open(f).unwrap()).unwrap()
}

#[test]
fn polygon_queries() {
    let pack = open(files());
    assert_eq!(pack.manifest().name, "test");
    let areas = pack.polygon_layer("areas").unwrap();
    let (lat, lon) = (
        [2.0, 5.0, 9.0, 11.0, 50.0, f64::NAN],
        [2.0, 5.0, 9.0, 11.0, 50.0, 0.0],
    );
    assert_eq!(areas.query(&lat, &lon, true), [0, -1, 0, 1, -1, -1]);
    assert_eq!(areas.query_all(9.0, 9.0), [0, 1]);
    assert_eq!(areas.query_all(5.0, 5.0), Vec::<i64>::new());
    let (p, f) = areas.query_every(&[9.0, 5.0, 11.0], &[9.0, 5.0, 11.0]);
    assert_eq!((p, f), (vec![0, 0, 2], vec![0, 1, 1]));
    assert_eq!(
        areas
            .contains(&[9.0, 9.0, 5.0], &[9.0, 9.0, 5.0], &[1, -1, 0])
            .unwrap(),
        [true, false, false]
    );
    assert!(matches!(
        areas.contains(&[0.0], &[0.0], &[2]),
        Err(Error::NotFound(_))
    ));
}

#[test]
fn areas_on_the_sphere_take_out_holes() {
    let pack = open(files());
    let areas = pack.polygon_layer("areas").unwrap();
    let km = crate::sphere::MEAN_RADIUS_KM;
    let deg = km * std::f64::consts::PI / 180.0; // km per degree of a great circle
    let near = |got: f64, want: f64| (got / want - 1.0).abs() < 0.01;
    // 4 x 4 degrees around 10 N, and 10 x 10 around 5 N less its 2 x 2 hole
    let (box4, holed) = (areas.area_km2(1, km), areas.area_km2(0, km));
    assert!(
        near(box4, 16.0 * deg * deg * libm::cos(10f64.to_radians())),
        "{box4}"
    );
    assert!(
        near(holed, 96.0 * deg * deg * libm::cos(5f64.to_radians())),
        "{holed}"
    );
}

#[test]
fn points_on_edges_belong_to_one_side() {
    let pack = open(files());
    let areas = pack.polygon_layer("areas").unwrap();
    // the hole's west edge (lon 4) belongs east of it: the hole, so outside; its east edge
    // (lon 6) belongs to the ring east of it: inside. South edge (lat 4) belongs north: the hole.
    let got = areas.query(&[5.0, 5.0, 4.0, 6.0], &[4.0, 6.0, 5.0, 5.0], false);
    assert_eq!(got, [-1, 0, -1, 0]);
    // a point 0.4e-7 off the edge rounds onto it
    assert_eq!(areas.query(&[5.0], &[6.0 - 4e-8], false), [0]);
}

#[test]
fn strings_and_ids() {
    let pack = open(files());
    let areas = pack.layer("areas").unwrap();
    assert_eq!(areas.ids().unwrap(), ["sq", "bx"]);
    assert_eq!(areas.string("name", 1).unwrap(), "Box");
    assert!(matches!(areas.string("name", 2), Err(Error::NotFound(_))));
    assert!(matches!(areas.string("nope", 0), Err(Error::NotFound(_))));
    let posts = pack.layer("posts").unwrap();
    assert_eq!(
        posts.ids().unwrap(),
        ["postal:CA:K1A0B1", "postal:CA:K1A0B1:2", "special:1"]
    );
    assert_eq!(posts.id(1).unwrap(), "postal:CA:K1A0B1:2");
    let (lat, _) = pack.points("posts").unwrap();
    assert_eq!(&*lat, &[E, 2 * E, 3 * E]);
}

#[test]
fn name_index() {
    let pack = open(files());
    let names = pack.names().unwrap().unwrap();
    assert_eq!(names.layers(), ["areas"]);
    let k = names.names().find("square").unwrap();
    let entries = names.entries(names.names().entries(k)).unwrap();
    assert_eq!((entries[0].row, entries[0].rank), (0, 0.25));
    assert_eq!(names.names().prefix_range("b"), 0..1);
    assert_eq!(names.names().prefix_range("c"), 1..1);
    assert!(names.names().find("squ").is_none());
    let areas = pack.layer("areas").unwrap();
    assert_eq!(names.find_id(&areas, "sq").unwrap(), Some(0));
    assert_eq!(names.find_id(&areas, "bx").unwrap(), Some(1));
    assert_eq!(names.find_id(&areas, "zz").unwrap(), None);
    assert_eq!(names.posting(42).unwrap(), None); // no stored postings
}

#[test]
fn verify_and_bad_geometry() {
    let good = files();
    open(good.clone()).verify().unwrap();
    let mut bad = good.clone();
    let mut ring = bad.0["areas/geom/ring.npy"].to_vec();
    let n = ring.len();
    ring[n - 8..].copy_from_slice(&99i64.to_le_bytes()); // past the vertices
    bad.insert("areas/geom/ring.npy", ring);
    let pack = open(bad);
    assert!(matches!(pack.verify(), Err(Error::Integrity(_))));
    assert!(matches!(pack.polygon_layer("areas"), Err(Error::Format(_))));
    assert!(matches!(pack.polygon_layer("posts"), Err(Error::Format(_))));
    assert!(matches!(pack.layer("nope"), Err(Error::NotFound(_))));
}
