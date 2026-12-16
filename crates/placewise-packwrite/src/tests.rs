//! Round trips: what the writer writes, the reader (`placewise_pack::pw`) reads back, in both
//! forms, whole and by range.

use std::borrow::Cow;

use placewise_pack::pw::format::{Codec, SectionType};
use placewise_pack::pw::{Options as ReadOptions, Pw};
use placewise_pack::{Container, ContainerExt, Dtype, Pack};
use serde_json::json;

use super::*;

fn bytes_of<T: bytemuck_like::Le>(v: &[T]) -> Vec<u8> {
    v.iter().flat_map(|x| x.le()).collect()
}

mod bytemuck_like {
    pub trait Le {
        fn le(&self) -> Vec<u8>;
    }
    macro_rules! le {
        ($($t:ty),*) => {$(impl Le for $t { fn le(&self) -> Vec<u8> { self.to_le_bytes().to_vec() } })*};
    }
    le!(u8, i8, u16, i16, u32, i32, u64, i64, f32, f64);
}

fn input(name: &str, d: Dtype, data: Vec<u8>) -> Input {
    let n = data.len() / d.size();
    Input {
        name: name.into(),
        ty: SectionType::Array(d),
        shape: vec![n as u64],
        data,
    }
}

/// A pack of two layers: `posts` (points) and `areas` (two squares), with NUL-terminated strings.
fn sample(n: usize) -> (serde_json::Value, Vec<Input>) {
    let manifest = json!({
        "schema": 3, "name": "t", "version": "2026.12", "sources": ["x"],
        "layers": {
            "areas": {"kind": "polygon", "count": 2, "sources": ["x"], "coords": "e7",
                      "fields": {"id": {"type": "str"}, "name": {"type": "str"}},
                      "grid": {"cell_deg": 1.0, "rows": 180, "cols": 360, "row0": 0, "col0": 0}},
            "posts": {"kind": "point", "count": n, "sources": ["x"], "coords": "e7",
                      "rows_per_frame": 64,
                      "fields": {"id": {"type": "str"}, "name": {"type": "str"}, "pop": {"type": "i4"}}}
        }
    });
    let mut strings = vec![0u8];
    let mut offsets = Vec::new();
    for k in 0..n {
        offsets.push(strings.len() as u32);
        strings.extend_from_slice(format!("post {k}").as_bytes());
        strings.push(0);
    }
    let mut out = vec![
        input(
            "posts/geom/lat",
            Dtype::I4,
            bytes_of(&(0..n as i32).map(|i| i * 1000).collect::<Vec<_>>()),
        ),
        input(
            "posts/geom/lon",
            Dtype::I4,
            bytes_of(&(0..n as i32).map(|i| -i * 999).collect::<Vec<_>>()),
        ),
        input(
            "posts/col/pop",
            Dtype::I4,
            bytes_of(&(0..n as i32).map(|i| i % 97).collect::<Vec<_>>()),
        ),
        input("posts/col/name", Dtype::U4, bytes_of(&offsets)),
        input("posts/col/id", Dtype::U4, bytes_of(&offsets)),
        Input {
            name: "posts/strings".into(),
            ty: SectionType::Utf8,
            shape: vec![strings.len() as u64],
            data: strings,
        },
    ];
    // two unit squares, the second a hole-free square east of the first
    let lat: Vec<i32> = vec![0, 0, 10_000_000, 10_000_000, 0, 0, 10_000_000, 10_000_000];
    let lon: Vec<i32> = vec![
        0, 10_000_000, 10_000_000, 0, 10_000_000, 20_000_000, 20_000_000, 10_000_000,
    ];
    let astr = b"\0a1\0A\0a2\0B\0".to_vec();
    out.extend([
        input("areas/geom/lat", Dtype::I4, bytes_of(&lat)),
        input("areas/geom/lon", Dtype::I4, bytes_of(&lon)),
        input("areas/geom/ring", Dtype::I8, bytes_of(&[0i64, 4, 8])),
        input("areas/geom/part", Dtype::I8, bytes_of(&[0i64, 1, 2])),
        input("areas/geom/feature", Dtype::I8, bytes_of(&[0i64, 1, 2])),
        Input {
            name: "areas/geom/bbox".into(),
            ty: SectionType::Array(Dtype::I4),
            shape: vec![2, 4],
            data: bytes_of(&[
                0i32, 0, 10_000_000, 10_000_000, 0, 10_000_000, 10_000_000, 20_000_000,
            ]),
        },
        input("areas/col/id", Dtype::U4, bytes_of(&[1u32, 6])),
        input("areas/col/name", Dtype::U4, bytes_of(&[4u32, 9])),
        Input {
            name: "areas/strings".into(),
            ty: SectionType::Utf8,
            shape: vec![astr.len() as u64],
            data: astr,
        },
    ]);
    let cells = 180 * 360usize;
    let mut cell = vec![0i64; cells + 1];
    let mut items = Vec::new();
    for c in 0..cells {
        let (row, col) = (c / 360, c % 360);
        if row == 90 && (180..182).contains(&col) {
            items.push((col - 180) as i32);
        }
        cell[c + 1] = items.len() as i64;
    }
    out.extend([
        input("areas/grid/cell", Dtype::I8, bytes_of(&cell)),
        input("areas/grid/items", Dtype::I4, bytes_of(&items)),
        input("areas/grid/inside", Dtype::I4, bytes_of(&vec![-1i32; cells])),
    ]);
    (manifest, out)
}

fn written(o: &Options, n: usize) -> (Vec<u8>, Report) {
    let (manifest, inputs) = sample(n);
    let mut out = Vec::new();
    let report = write(&manifest, inputs, o, &mut out).unwrap();
    (out, report)
}

fn small() -> Options {
    Options {
        small_frame: 256,
        large_frame: 1024,
        threads: 3,
        ..Options::default()
    }
}

#[test]
fn reads_back_what_it_wrote() {
    let (file, report) = written(&small(), 5000);
    assert_eq!(report.file_bytes, file.len() as u64);
    assert_eq!(report.file_bytes % 64, 0);
    let pw = Pw::open(file.as_slice()).unwrap();
    assert!(!pw.inflated());
    assert_eq!(pw.head_bytes(), report.head_bytes);
    assert_eq!(pw.sections()[0].name, "manifest");
    pw.verify().unwrap();
    let lat = pw.vector::<i32>("posts/geom/lat", Some(5000)).unwrap();
    assert_eq!(lat[4999], 4_999_000);
    let pop = pw.section("posts/col/pop").unwrap();
    assert_ne!(pop.codec, Codec::Raw);
    assert_eq!(pop.frame_bytes, 64 * 4);
    // str columns read as string-table indexes, the table as schema 2's
    let names = pw.vector::<i32>("posts/col/name", None).unwrap();
    assert_eq!(names[0], 1);
    assert_eq!(names[4999], 5000);
    let table = pw.strings("posts").unwrap().unwrap();
    assert_eq!(table.len(), 5001);
    assert_eq!(table.get(0).unwrap(), "");
    assert_eq!(table.get(5000).unwrap(), "post 4999");
    // the layer code reads it as any pack
    let pack = Pack::open(pw).unwrap();
    assert_eq!(pack.manifest().schema, 3);
    assert_eq!(
        pack.layer("posts").unwrap().string("name", 17).unwrap(),
        "post 17"
    );
    assert_eq!(pack.layer("areas").unwrap().id(1).unwrap(), "a2");
    let areas = pack.polygon_layer("areas").unwrap();
    assert_eq!(
        areas.query(&[0.5, 0.5, 5.0], &[0.5, 1.5, 5.0], true),
        vec![0, 1, -1]
    );
}

#[test]
fn row_groups_interleave() {
    let (file, _) = written(&small(), 5000);
    let pw = Pw::open(file.as_slice()).unwrap();
    let rows: Vec<_> = ["posts/col/pop", "posts/geom/lat", "posts/geom/lon"]
        .iter()
        .map(|n| pw.section(n).unwrap())
        .collect();
    // frame k of each lies next to frame k of the others
    for k in [0usize, 7, 70] {
        let mut at: Vec<(u64, u32)> = rows
            .iter()
            .map(|s| (s.frames[k].offset, s.frames[k].length))
            .collect();
        at.sort_unstable();
        for w in at.windows(2) {
            assert!(w[0].0 + u64::from(w[0].1) <= w[1].0);
        }
        let span = at.last().unwrap().0 + u64::from(at.last().unwrap().1) - at[0].0;
        let sum: u64 = at.iter().map(|x| u64::from(x.1)).sum();
        assert!(span < sum + 3 * 64, "frames {k} spread over {span} bytes");
    }
}

#[test]
fn range_reads_fetch_only_their_frames() {
    let (file, _) = written(&small(), 5000);
    let pw = Pw::open_with(
        file.as_slice(),
        ReadOptions {
            frame_cache_bytes: 2048,
            verify_frames: true,
            ..ReadOptions::default()
        },
    )
    .unwrap();
    let lat: Vec<i32> = pw.read_rows("posts/geom/lat", 1000, 1003).unwrap();
    assert_eq!(lat, vec![1_000_000, 1_001_000, 1_002_000]);
    assert_eq!(pw.stats().frames_decoded, 1);
    let _: Vec<i32> = pw.read_rows("posts/geom/lat", 1000, 1001).unwrap();
    assert_eq!(pw.stats().frames_decoded, 1, "cached");
    for r in (0..5000).step_by(64) {
        let _: Vec<i32> = pw.read_rows("posts/col/pop", r, r + 1).unwrap();
    }
    assert!(pw.frame_cache_bytes() <= 2048, "{}", pw.frame_cache_bytes());
    assert_eq!(pw.string_at("posts", 1).unwrap(), "post 0");
    let offsets: Vec<u32> = pw.read_rows("posts/col/name", 4321, 4322).unwrap();
    assert_eq!(pw.string_at("posts", u64::from(offsets[0])).unwrap(), "post 4321");
}

#[test]
fn inflates_to_the_same_sections() {
    let (file, report) = written(&small(), 3000);
    let pw = Pw::open(file.as_slice()).unwrap();
    let mut inflated = Vec::new();
    let n = pw.inflate(Some(&report.sha256), &mut inflated).unwrap();
    assert_eq!(n, inflated.len() as u64);
    let raw = Pw::open(inflated.as_slice()).unwrap();
    assert!(raw.inflated());
    raw.verify().unwrap();
    for s in pw.sections() {
        let r = raw.section(&s.name).unwrap();
        assert_eq!(r.sha256, s.sha256, "{}", s.name);
        assert_eq!(r.codec, Codec::Raw);
        assert_eq!(r.offset % 64, 0);
        assert_eq!(*raw.bytes_of(&s.name).unwrap(), *pw.bytes_of(&s.name).unwrap());
        assert!(matches!(raw.bytes_of(&s.name).unwrap(), Cow::Borrowed(_)));
    }
    assert_eq!(&*raw.bytes_of("inflated_from").unwrap(), report.sha256.as_bytes());
    // inflating again keeps the record
    let mut again = Vec::new();
    raw.inflate(Some(&report.sha256), &mut again).unwrap();
    assert_eq!(again, inflated);
}

#[test]
fn the_uncompressed_form_is_written_directly_too() {
    let o = Options {
        compress: false,
        ..small()
    };
    let (file, _) = written(&o, 100);
    let pw = Pw::open(file.as_slice()).unwrap();
    assert!(pw.inflated());
    assert!(pw.sections().iter().all(|s| s.codec == Codec::Raw));
    pw.verify().unwrap();
}

#[test]
fn deterministic_whatever_the_threads() {
    let (a, ra) = written(&small(), 4000);
    let (b, _) = written(
        &Options {
            threads: 1,
            ..small()
        },
        4000,
    );
    assert_eq!(a, b);
    assert_eq!(ra.sha256.len(), 64);
}

#[test]
fn dictionaries_and_delta_where_they_pay() {
    let o = Options {
        small_frame: 4096,
        threads: 4,
        level: 3,
        ..Options::default()
    };
    let (file, report) = written(&o, 200_000);
    let pw = Pw::open(file.as_slice()).unwrap();
    pw.verify().unwrap();
    let lat = pw.section("posts/geom/lat").unwrap();
    assert!(lat.codec.delta(), "{:?}", lat.codec);
    let all: Vec<i32> = pw.vector::<i32>("posts/geom/lon", None).unwrap().into_owned();
    assert_eq!(all[123_456], -123_456 * 999);
    for s in &report.sections {
        assert!(s.stored_bytes <= s.raw_bytes, "{}", s.name);
    }
    // whatever was chosen, a range read agrees with the whole section
    let pop: Vec<i32> = pw.read_rows("posts/col/pop", 150_000, 150_010).unwrap();
    assert_eq!(pop, (150_000..150_010).map(|i| i % 97).collect::<Vec<_>>());
}

#[test]
fn corruption_is_caught() {
    let (file, _) = written(&small(), 2000);
    // the directory
    let mut bad = file.clone();
    bad[100] ^= 1;
    assert!(matches!(
        Pw::open(bad.as_slice()),
        Err(placewise_pack::Error::Integrity(_))
    ));
    // a frame, found by verify and by a checking range reader
    let pw = Pw::open(file.as_slice()).unwrap();
    let f = pw.section("posts/col/pop").unwrap().frames[3].clone();
    let mut bad = file.clone();
    bad[f.offset as usize + 5] ^= 0xff;
    let pw = Pw::open(bad.as_slice()).unwrap();
    assert!(pw.verify().is_err());
    let checking = Pw::open_with(
        bad.as_slice(),
        ReadOptions {
            verify_frames: true,
            ..ReadOptions::default()
        },
    )
    .unwrap();
    let r: Result<Vec<i32>, _> = checking.read_rows("posts/col/pop", 64 * 3, 64 * 3 + 1);
    assert!(matches!(r, Err(placewise_pack::Error::Integrity(_))));
    // unknown flags and schemas are refused
    let mut bad = file.clone();
    bad[10] = 2;
    assert!(Pw::open(bad.as_slice()).is_err());
    let mut bad = file;
    bad[8] = 4;
    assert!(Pw::open(bad.as_slice()).is_err());
}

#[test]
fn refuses_bad_inputs() {
    let (manifest, mut inputs) = sample(10);
    inputs.push(inputs[0].clone());
    assert!(write(&manifest, inputs, &small(), &mut Vec::new()).is_err());
    let (manifest, mut inputs) = sample(10);
    inputs[0].shape = vec![11];
    assert!(write(&manifest, inputs, &small(), &mut Vec::new()).is_err());
    let (_, inputs) = sample(10);
    assert!(
        write(
            &json!({"schema": 2, "layers": {}}),
            inputs,
            &small(),
            &mut Vec::new()
        )
        .is_err()
    );
}

/// Names sections for `layer`: per feature (rows, or fids for a names pack) its (tag index,
/// text, kind index, source index) entries, as the spec orders them.
fn names_inputs(layer: &str, features: &[Vec<(u16, &str, u8, u8)>], fids: Option<&[u64]>) -> Vec<Input> {
    let (mut tag, mut text, mut kind, mut source, mut start, mut fid) =
        (vec![], vec![], vec![], vec![], vec![0u32], vec![]);
    let mut strings = vec![0u8];
    let mut at: std::collections::BTreeMap<String, u32> = Default::default();
    for (f, entries) in features.iter().enumerate() {
        for &(t, s, k, src) in entries {
            let off = *at.entry(s.to_string()).or_insert_with(|| {
                let o = strings.len() as u32;
                strings.extend_from_slice(s.as_bytes());
                strings.push(0);
                o
            });
            tag.push(t);
            text.push(off);
            kind.push(k);
            source.push(src);
            if let Some(fids) = fids {
                fid.push(fids[f]);
            }
        }
        start.push(tag.len() as u32);
    }
    let p = |s: &str| format!("{layer}/names/{s}");
    let mut out = vec![
        input(&p("tag"), Dtype::U2, bytes_of(&tag)),
        input(&p("text"), Dtype::U4, bytes_of(&text)),
        input(&p("kind"), Dtype::U1, kind),
        input(&p("source"), Dtype::U1, source),
        Input {
            name: p("strings"),
            ty: SectionType::Utf8,
            shape: vec![strings.len() as u64],
            data: strings,
        },
    ];
    match fids {
        Some(_) => {
            let fence: Vec<u64> = fid.iter().step_by(4096).copied().collect();
            out.push(input(&p("fid"), Dtype::U8, bytes_of(&fid)));
            out.push(input(&p("fid.fence"), Dtype::U8, bytes_of(&fence)));
        }
        None => {
            let n = features.len();
            out.push(input(&p("start"), Dtype::U4, bytes_of(&start)));
            out.push(input(&p("region"), Dtype::U2, bytes_of(&vec![1u16; n])));
        }
    }
    out
}

fn names_meta(tags: &[&str], entries: u64, layer: &str) -> serde_json::Value {
    json!({"format": 1, "tags": tags, "kinds": placewise_pack::NAME_KINDS, "sources": ["cldr", "wikidata"],
           "regions": ["", "BE-BRU"], "policy": {"BE-BRU": ["fr", "nl"], "BE": ["nl", "fr"]},
           "layers": {layer: {"entries": entries}}})
}

#[test]
fn names_tables_round_trip() {
    let (mut manifest, mut inputs) = sample(10);
    // tags: 0 en, 1 fr, 2 nl
    let areas = vec![
        vec![
            (0, "Brussels", 1, 0),
            (1, "Bruxelles", 0, 0),
            (1, "Brussel-Hoofdstad", 2, 1),
            (2, "Brussel", 0, 0),
        ],
        vec![(2, "Antwerpen", 1, 1)],
    ];
    inputs.extend(names_inputs("areas", &areas, None));
    manifest["names"] = names_meta(&["en", "fr", "nl"], 5, "areas");
    manifest["languages"] = json!({"en": 1, "fr": 2, "nl": 2});
    let mut file = Vec::new();
    write(&manifest, inputs.clone(), &small(), &mut file).unwrap();
    let pack = Pack::open(Pw::open(file.as_slice()).unwrap()).unwrap();
    let t = pack.names_table("areas").unwrap().unwrap();
    assert!(!t.by_fid());
    assert_eq!(t.row(0), 0..4);
    assert_eq!(t.region(0), "BE-BRU");
    let e = t.entry(1);
    assert_eq!(
        (e.text, e.tag, e.kind, e.source),
        ("Bruxelles", "fr", "official", "cldr")
    );
    assert_eq!(t.entry(4).text, "Antwerpen");
    assert!(pack.names_table("posts").unwrap().is_none());
    assert_eq!(pack.names_meta().unwrap().unwrap().policy["BE"], ["nl", "fr"]);

    // wrong counts, an unsorted row and a bad offset are refused
    let mut bad = manifest.clone();
    bad["languages"] = json!({"en": 1, "fr": 2, "nl": 1});
    assert!(write(&bad, inputs.clone(), &small(), &mut Vec::new()).is_err());
    let (m2, mut i2) = sample(10);
    let mut m2 = m2;
    i2.extend(names_inputs(
        "areas",
        &[vec![(2, "Brussel", 0, 0), (0, "Brussels", 1, 0)], vec![]],
        None,
    ));
    m2["names"] = names_meta(&["en", "fr", "nl"], 2, "areas");
    m2["languages"] = json!({"en": 1, "nl": 1});
    let e = write(&m2, i2, &small(), &mut Vec::new()).unwrap_err();
    assert!(e.0.contains("ascending tag"), "{e}");
}

#[test]
fn names_pack_round_trip() {
    let fids = [3u64, 9];
    let manifest = json!({
        "schema": 3, "name": "world-names-de", "version": "2026.12", "sources": ["wikidata"],
        "kind": "names", "requires": ["t"], "targets": {"areas": "t"}, "layers": {},
        "languages": {"de": 2},
        "names": names_meta(&["de"], 2, "areas"),
    });
    let inputs = names_inputs(
        "areas",
        &[vec![(0, "Brüssel", 1, 1)], vec![(0, "Antwerpen", 1, 1)]],
        Some(&fids),
    );
    let mut file = Vec::new();
    let report = write(&manifest, inputs.clone(), &small(), &mut file).unwrap();
    assert!(
        report
            .sections
            .iter()
            .any(|s| s.name == "areas/names/fid.fence" && s.role == "index")
    );
    assert!(
        report
            .sections
            .iter()
            .any(|s| s.name == "areas/names/strings" && s.role == "text")
    );
    let pack = Pack::open(Pw::open(file.as_slice()).unwrap()).unwrap();
    assert!(pack.layers().is_empty());
    let t = pack.names_table("areas").unwrap().unwrap();
    assert!(t.by_fid());
    assert_eq!(t.fid_run(9), 1..2);
    assert_eq!(t.fid_run(4), 1..1);
    assert_eq!(t.entry(0).text, "Brüssel");
    // fids out of order are refused
    let bad = names_inputs(
        "areas",
        &[vec![(0, "Brüssel", 1, 1)], vec![(0, "Antwerpen", 1, 1)]],
        Some(&[9, 3]),
    );
    assert!(write(&manifest, bad, &small(), &mut Vec::new()).is_err());
}
