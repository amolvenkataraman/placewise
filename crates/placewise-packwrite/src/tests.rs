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
        // read from the directory alone, and the same in both forms
        assert_eq!(pw.section_sha256(&s.name), Some(s.sha256), "{}", s.name);
        assert_eq!(raw.section_sha256(&s.name), Some(s.sha256), "{}", s.name);
        assert_eq!(r.codec, Codec::Raw);
        assert_eq!(r.offset % 64, 0);
        assert_eq!(*raw.bytes_of(&s.name).unwrap(), *pw.bytes_of(&s.name).unwrap());
        assert!(matches!(raw.bytes_of(&s.name).unwrap(), Cow::Borrowed(_)));
    }
    assert_eq!(&*raw.bytes_of("inflated_from").unwrap(), report.sha256.as_bytes());
    assert_eq!(pw.section_sha256("no/such/section"), None);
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

/// A names pack of `n` features, one name each, long enough that the strings span many frames
/// of [`small`] (and some names cross from one frame into the next).
fn many_names(n: u64) -> (Vec<u8>, Vec<String>) {
    let texts: Vec<String> = (0..n)
        .map(|i| format!("Place number {i} of the sample"))
        .collect();
    let fids: Vec<u64> = (0..n).collect();
    let features: Vec<Vec<(u16, &str, u8, u8)>> = texts.iter().map(|t| vec![(0, t.as_str(), 1, 1)]).collect();
    let manifest = json!({
        "schema": 3, "name": "world-names-en", "version": "2026.12", "sources": ["wikidata"],
        "kind": "names", "requires": ["t"], "targets": {"areas": "t"}, "layers": {},
        "languages": {"en": n},
        "names": names_meta(&["en"], n, "areas"),
    });
    let mut file = Vec::new();
    write(
        &manifest,
        names_inputs("areas", &features, Some(&fids)),
        &small(),
        &mut file,
    )
    .unwrap();
    (file, texts)
}

#[test]
fn a_names_table_decodes_only_the_frames_it_reads() {
    let (file, texts) = many_names(3000);
    let shared: std::sync::Arc<[u8]> = file.as_slice().into();
    let pack = Pack::open(Pw::open(shared).unwrap()).unwrap();
    let strings = pack.container().section("areas/names/strings").unwrap().clone();
    assert!(strings.frames.len() > 100, "{} frames", strings.frames.len());
    let names: Vec<_> = pack
        .container()
        .sections()
        .iter()
        .filter(|s| s.name.starts_with("areas/names/"))
        .cloned()
        .collect();
    let all: u64 = names.iter().map(|s| s.raw_length).sum();
    let before = pack.container().held_bytes();
    let t = pack.names_table("areas").unwrap().unwrap();
    assert_eq!(t.entry(1500).text, texts[1500]);
    let held = (pack.container().held_bytes() - before) as u64;
    // of each of the table's sections, the frames one name's entry lies in (two for a name that
    // runs into the next frame), not the sections whole (checked at open without keeping them)
    let frames: u64 = names.iter().map(|s| 2 * u64::from(s.frame_bytes)).sum();
    assert!(held <= frames, "{held} bytes held for one name, of {all}");
    // every name reads back, those crossing a frame's end too, as from a reader that decodes
    // the strings whole
    let whole = Pack::open(Pw::open(file.as_slice()).unwrap()).unwrap();
    let w = whole.names_table("areas").unwrap().unwrap();
    for e in (0..3000).rev() {
        assert_eq!(t.entry(e).text, texts[e]);
        assert_eq!(t.entry(e), w.entry(e));
    }
    assert_eq!(t, w);
    // a table opened again shares the frames already decoded
    let again = pack.container().stats().decoded_bytes;
    assert_eq!(
        pack.names_table("areas").unwrap().unwrap().entry(7).text,
        texts[7]
    );
    assert!(pack.container().stats().decoded_bytes - again < u64::from(strings.frame_bytes));
    assert!(pack.take_read_error().is_none());
}

#[test]
fn a_names_frame_that_fails_its_check_reads_as_no_name_and_is_reported() {
    let (file, texts) = many_names(3000);
    let pw = Pw::open(file.as_slice()).unwrap();
    let strings = pw.section("areas/names/strings").unwrap().clone();
    let k = strings.frames.len() / 2;
    let mut bad = file.clone();
    bad[strings.frames[k].offset as usize + 3] ^= 0xff;
    let shared: std::sync::Arc<[u8]> = bad.as_slice().into();
    let pack = Pack::open(
        Pw::open_with(
            shared,
            ReadOptions {
                verify_frames: true,
                ..ReadOptions::default()
            },
        )
        .unwrap(),
    )
    .unwrap();
    let t = pack.names_table("areas").unwrap().unwrap();
    assert_eq!(t.entry(0).text, texts[0]);
    assert!(pack.take_read_error().is_none());
    // the first name wholly inside frame k
    let fb = u64::from(strings.frame_bytes);
    let e = (0..3000)
        .find(|&e| {
            let at: u64 = texts[..e].iter().map(|s| s.len() as u64 + 1).sum::<u64>() + 1;
            at >= k as u64 * fb && at + (texts[e].len() as u64) < (k as u64 + 1) * fb
        })
        .unwrap();
    assert_eq!(t.entry(e).text, "");
    assert!(matches!(
        pack.take_read_error(),
        Some(placewise_pack::Error::Integrity(_))
    ));
    assert!(pack.take_read_error().is_none(), "reported once");
    assert_eq!(t.entry(2999).text, texts[2999]);
}

/// A polygon layer large enough to be framed: `n` 96-gons, one per 1° cell of a 20-wide block.
fn polygons(n: usize) -> (serde_json::Value, Vec<Input>) {
    let manifest = json!({
        "schema": 3, "name": "p", "version": "2026.12", "sources": ["x"],
        "layers": {
            "areas": {"kind": "polygon", "count": n, "sources": ["x"], "coords": "e7",
                      "fields": {"id": {"type": "str"}},
                      "grid": {"cell_deg": 1.0, "rows": 180, "cols": 360, "row0": 0, "col0": 0}}
        }
    });
    let (mut lat, mut lon, mut ring, mut bbox) = (Vec::new(), Vec::new(), vec![0i64], Vec::new());
    let mut strings = vec![0u8];
    let mut ids = Vec::new();
    let mut items_of = vec![Vec::new(); 180 * 360];
    for k in 0..n {
        let (cy, cx) = (5.5 + (k / 20) as f64, 0.5 + (k % 20) as f64);
        let r = 0.3 + 0.1 * ((k % 7) as f64 / 7.0);
        for v in 0..96 {
            // round a square, counter-clockwise, each vertex pulled in a little
            let t = (v % 24) as f64 / 24.0 * 2.0 - 1.0;
            let (dy, dx) = match v / 24 {
                0 => (-1.0, t),
                1 => (t, 1.0),
                2 => (1.0, -t),
                _ => (-t, -1.0),
            };
            let pull = 1.0 - 0.05 * ((v * 7 + k) % 5) as f64 / 5.0;
            lat.push(((cy + r * pull * dy) * 1e7).round() as i32);
            lon.push(((cx + r * pull * dx) * 1e7).round() as i32);
        }
        ring.push(lat.len() as i64);
        let (ys, xs) = (&lat[lat.len() - 96..], &lon[lon.len() - 96..]);
        bbox.extend([
            *ys.iter().min().unwrap(),
            *xs.iter().min().unwrap(),
            *ys.iter().max().unwrap(),
            *xs.iter().max().unwrap(),
        ]);
        items_of[(cy as usize + 90) * 360 + (cx as usize + 180)].push(k as i32);
        ids.push(strings.len() as u32);
        strings.extend_from_slice(format!("f{k}").as_bytes());
        strings.push(0);
    }
    let offsets: Vec<i64> = (0..=n as i64).collect();
    let mut cell = vec![0i64];
    let mut items = Vec::new();
    for c in items_of {
        items.extend(c);
        cell.push(items.len() as i64);
    }
    let inputs = vec![
        input("areas/geom/lat", Dtype::I4, bytes_of(&lat)),
        input("areas/geom/lon", Dtype::I4, bytes_of(&lon)),
        input("areas/geom/ring", Dtype::I8, bytes_of(&ring)),
        input("areas/geom/part", Dtype::I8, bytes_of(&offsets)),
        input("areas/geom/feature", Dtype::I8, bytes_of(&offsets)),
        Input {
            name: "areas/geom/bbox".into(),
            ty: SectionType::Array(Dtype::I4),
            shape: vec![n as u64, 4],
            data: bytes_of(&bbox),
        },
        input("areas/col/id", Dtype::U4, bytes_of(&ids)),
        Input {
            name: "areas/strings".into(),
            ty: SectionType::Utf8,
            shape: vec![strings.len() as u64],
            data: strings,
        },
        input("areas/grid/cell", Dtype::I8, bytes_of(&cell)),
        input("areas/grid/items", Dtype::I4, bytes_of(&items)),
        input("areas/grid/inside", Dtype::I4, bytes_of(&vec![-1i32; 180 * 360])),
    ];
    (manifest, inputs)
}

#[test]
fn compressed_polygons_answer_as_inflated_without_decoding_whole() {
    let (manifest, inputs) = polygons(300);
    let mut file = Vec::new();
    write(&manifest, inputs, &small(), &mut file).unwrap();
    let cache = 4096;
    let pw = Pw::open_with(
        file.as_slice(),
        ReadOptions {
            frame_cache_bytes: cache,
            ..ReadOptions::default()
        },
    )
    .unwrap();
    assert!(pw.framed("areas/geom/lat").unwrap(), "coordinates are framed");
    let mut raw = Vec::new();
    pw.inflate(None, &mut raw).unwrap();
    let (a, b) = (
        Pack::open(pw).unwrap(),
        Pack::open(Pw::open(raw.as_slice()).unwrap()).unwrap(),
    );
    let (la, lb) = (
        a.polygon_layer("areas").unwrap(),
        b.polygon_layer("areas").unwrap(),
    );
    let mut ys = Vec::new();
    let mut xs = Vec::new();
    for i in 0..2000 {
        ys.push(5.0 + (i % 97) as f64 * 0.16);
        xs.push(0.03 + (i % 211) as f64 * 0.0973);
    }
    assert_eq!(la.query(&ys, &xs, true), lb.query(&ys, &xs, true));
    assert_eq!(la.query_every(&ys, &xs), lb.query_every(&ys, &xs));
    let (na, nb) = (
        la.nearest_boundary(&ys, &xs, Some(80.0)),
        lb.nearest_boundary(&ys, &xs, Some(80.0)),
    );
    assert_eq!((na.feature, na.km), (nb.feature, nb.km));
    assert_eq!(la.near_boundary(&ys, &xs, 15.0), lb.near_boundary(&ys, &xs, 15.0));
    let fs: Vec<i64> = (0..2000).map(|i| (i % 300) as i64).collect();
    assert_eq!(
        la.nearest_edge_km(&ys, &xs, &fs).unwrap(),
        lb.nearest_edge_km(&ys, &xs, &fs).unwrap()
    );
    assert_eq!(la.area_km2(17, 6371.0), lb.area_km2(17, 6371.0));
    // nothing decoded whole, the frame cache within its bound, no read failed
    let c = a.container();
    assert!(c.framed("areas/geom/lat").unwrap() && c.framed("areas/geom/lon").unwrap());
    assert!(
        c.frame_cache_bytes() <= cache.max(64 * 1024),
        "{}",
        c.frame_cache_bytes()
    );
    assert!(a.take_read_error().is_none());
}

#[test]
fn a_pack_compiled_into_the_program_reads_in_place() {
    let (manifest, inputs) = polygons(50);
    let mut file = Vec::new();
    write(&manifest, inputs, &small(), &mut file).unwrap();
    // as include_pw! leaves it: 'static and 64-byte aligned
    let store: &'static mut [u8] = Vec::leak(vec![0u8; file.len() + 64]);
    let skip = store.as_ptr().align_offset(64);
    let bytes: &'static mut [u8] = &mut store[skip..skip + file.len()];
    bytes.copy_from_slice(&file);
    let bytes: &'static [u8] = bytes;
    let (a, b) = (
        Pack::open(Pw::open_static(bytes).unwrap()).unwrap(),
        Pack::open(Pw::open(file.as_slice()).unwrap()).unwrap(),
    );
    let (la, lb) = (
        a.polygon_layer("areas").unwrap(),
        b.polygon_layer("areas").unwrap(),
    );
    let ys: Vec<f64> = (0..500).map(|i| 5.0 + (i % 23) as f64 * 0.31).collect();
    let xs: Vec<f64> = (0..500).map(|i| 0.03 + (i % 41) as f64 * 0.17).collect();
    assert_eq!(la.query(&ys, &xs, true), lb.query(&ys, &xs, true));
    assert!(a.take_read_error().is_none());
}

/// A pack whose `areas/geom/lon` reads as raw: what the writer does when zstd doesn't pay on
/// one axis (it picks each section's codec), with the other axis framed.
struct LonRaw<C>(C);

impl<C: Container> Container for LonRaw<C> {
    fn schema(&self) -> u32 {
        self.0.schema()
    }
    fn json(&self, name: &str) -> Result<Option<serde_json::Value>, placewise_pack::Error> {
        self.0.json(name)
    }
    fn array(&self, name: &str) -> Result<Option<placewise_pack::RawArray<'_>>, placewise_pack::Error> {
        self.0.array(name)
    }
    fn blob(&self, name: &str) -> Result<Option<Cow<'_, [u8]>>, placewise_pack::Error> {
        self.0.blob(name)
    }
    fn verify(&self) -> Result<(), placewise_pack::Error> {
        self.0.verify()
    }
    fn framed(&self, name: &str) -> Result<bool, placewise_pack::Error> {
        Ok(name != "areas/geom/lon" && self.0.framed(name)?)
    }
    fn array_frames(
        &self,
        name: &str,
        start: u64,
        end: u64,
    ) -> Result<Option<placewise_pack::Frames>, placewise_pack::Error> {
        if name == "areas/geom/lon" {
            return Ok(None); // as for a raw section
        }
        self.0.array_frames(name, start, end)
    }
    fn array_info(&self, name: &str) -> Result<Option<placewise_pack::ArrayInfo>, placewise_pack::Error> {
        self.0.array_info(name)
    }
}

#[test]
fn one_axis_raw_and_the_other_framed_answer_as_inflated() {
    let (manifest, inputs) = polygons(120);
    let mut file = Vec::new();
    write(&manifest, inputs, &small(), &mut file).unwrap();
    let pw = LonRaw(Pw::open(file.as_slice()).unwrap());
    assert_eq!(
        (
            pw.framed("areas/geom/lat").unwrap(),
            pw.framed("areas/geom/lon").unwrap()
        ),
        (true, false)
    );
    let mut raw = Vec::new();
    pw.0.inflate(None, &mut raw).unwrap();
    let (a, b) = (
        Pack::open(pw).unwrap(),
        Pack::open(Pw::open(raw.as_slice()).unwrap()).unwrap(),
    );
    let (la, lb) = (
        a.polygon_layer("areas").unwrap(),
        b.polygon_layer("areas").unwrap(),
    );
    let ys: Vec<f64> = (0..1000).map(|i| 5.0 + (i % 97) as f64 * 0.12).collect();
    let xs: Vec<f64> = (0..1000).map(|i| 0.03 + (i % 211) as f64 * 0.0573).collect();
    let found = la.query(&ys, &xs, true);
    assert_eq!(found, lb.query(&ys, &xs, true));
    assert!(found.iter().any(|&f| f >= 0), "points fall in features");
    assert!(a.take_read_error().is_none());
}

/// Polygons and points in one pack, with the prebuilt index sections placewise_pack::prebuilt
/// computes from it added; and the same pack without them.
fn with_prebuilt() -> (Vec<u8>, Vec<u8>) {
    let (mut manifest, mut inputs) = polygons(300);
    let (m2, posts) = sample(4000);
    manifest["layers"]["posts"] = m2["layers"]["posts"].clone();
    inputs.extend(posts.into_iter().filter(|i| i.name.starts_with("posts/")));
    let mut plain = Vec::new();
    write(&manifest, inputs.clone(), &small(), &mut plain).unwrap();
    let pack = Pack::open(Pw::open(plain.as_slice()).unwrap()).unwrap();
    let extra = placewise_pack::prebuilt::sections(&pack, placewise_pack::prebuilt::Which::ALL).unwrap();
    let names: Vec<&str> = extra.iter().map(|s| s.name.as_str()).collect();
    assert_eq!(
        names,
        [
            "areas/edges/cap",
            "areas/edges/node",
            "areas/edges/kids",
            "areas/ftree/start",
            "areas/ftree/cap",
            "areas/ftree/node",
            "areas/ftree/kids",
            "areas/pip/feature",
            "areas/pip/start",
            "areas/pip/edges",
            "posts/kd/order",
            "posts/kd/box",
            "posts/kd/node"
        ]
    );
    inputs.extend(extra.into_iter().map(|s| Input {
        name: s.name,
        ty: SectionType::Array(s.dtype),
        shape: s.shape,
        data: s.data,
    }));
    let mut file = Vec::new();
    write(&manifest, inputs, &small(), &mut file).unwrap();
    (plain, file)
}

struct Fetch(Vec<u8>);

impl placewise_pack::RangeFetch for Fetch {
    fn size(&self) -> u64 {
        self.0.len() as u64
    }
    fn fetch(&self, offset: u64, len: usize) -> Result<Vec<u8>, String> {
        Ok(self.0[offset as usize..offset as usize + len].to_vec())
    }
}

#[test]
fn prebuilt_indexes_are_raw_and_answer_as_built() {
    let (plain, file) = with_prebuilt();
    let pw = Pw::open(file.as_slice()).unwrap();
    for name in placewise_pack::prebuilt::section_names("areas")
        .iter()
        .chain(&placewise_pack::prebuilt::section_names("posts"))
    {
        if let Some(s) = pw.section(name) {
            assert_eq!(s.codec, Codec::Raw, "{name}");
            assert_eq!(s.offset % 64, 0, "{name}");
            assert!(matches!(pw.bytes_of(name).unwrap(), Cow::Borrowed(_)), "{name}");
        }
    }
    let ys: Vec<f64> = (0..1500).map(|i| 4.0 + (i % 97) as f64 * 0.19).collect();
    let xs: Vec<f64> = (0..1500).map(|i| -2.0 + (i % 211) as f64 * 0.113).collect();
    let built = Pack::open(Pw::open(plain.as_slice()).unwrap()).unwrap();
    assert!(built.point_index("posts").unwrap().is_none());
    let ranged = Pw::open(placewise_pack::RangeSource::with_block(Fetch(file.clone()), 512)).unwrap();
    let (stored, ranged) = (Pack::open(pw).unwrap(), Pack::open(ranged).unwrap());
    let (lb, ls, lr) = (
        built.polygon_layer("areas").unwrap(),
        stored.polygon_layer("areas").unwrap(),
        ranged.polygon_layer("areas").unwrap(),
    );
    for km in [None, Some(40.0)] {
        let want = lb.nearest_boundary(&ys, &xs, km);
        let bits = |v: &[f64]| v.iter().map(|x| x.to_bits()).collect::<Vec<_>>();
        for got in [
            ls.nearest_boundary(&ys, &xs, km),
            lr.nearest_boundary(&ys, &xs, km),
        ] {
            assert_eq!(got.feature, want.feature);
            assert_eq!(bits(&got.km), bits(&want.km));
            assert_eq!(
                (bits(&got.lat), bits(&got.lon)),
                (bits(&want.lat), bits(&want.lon))
            );
        }
    }
    let want = lb.near_boundary(&ys, &xs, 25.0);
    assert_eq!(ls.near_boundary(&ys, &xs, 25.0), want);
    assert_eq!(lr.near_boundary(&ys, &xs, 25.0), want);
    // every feature's border tree and bands: read in place, built by the range reader
    let rows: Vec<i64> = (0..ys.len() as i64).map(|i| i % lb.count() as i64).collect();
    let want = lb.nearest_edge_km(&ys, &xs, &rows).unwrap();
    assert_eq!(ls.nearest_edge_km(&ys, &xs, &rows).unwrap(), want);
    assert_eq!(lr.nearest_edge_km(&ys, &xs, &rows).unwrap(), want);
    let want = lb.query_every(&ys, &xs);
    assert!(!want.0.is_empty());
    assert_eq!(ls.query_every(&ys, &xs), want);
    assert_eq!(lr.query_every(&ys, &xs), want);
    assert_eq!(ls.query(&ys, &xs, false), lb.query(&ys, &xs, false));
    // points: the stored tree, in place and copied from a range source, against one built
    let (lat, lon) = built.points("posts").unwrap();
    let deg = |v: &[i32]| v.iter().map(|&x| f64::from(x) / 1e7).collect::<Vec<_>>();
    let rank = built
        .layer("posts")
        .unwrap()
        .priority()
        .unwrap()
        .map(|r| r.into_owned());
    let index = placewise_pack::PointIndex::ranked(deg(&lat), deg(&lon), rank).unwrap();
    let (a, b) = (
        stored.point_index("posts").unwrap().unwrap(),
        ranged.point_index("posts").unwrap().unwrap(),
    );
    assert!(a.is_borrowed());
    for (&y, &x) in ys.iter().zip(&xs).step_by(7) {
        let want = index.nearest(y * 0.3, -x, 5, Some(900.0));
        assert_eq!(a.nearest(y * 0.3, -x, 5, Some(900.0)), want);
        assert_eq!(b.nearest(y * 0.3, -x, 5, Some(900.0)), want);
        assert_eq!(a.within(y * 0.3, -x, 300.0), index.within(y * 0.3, -x, 300.0));
    }
    assert!(stored.take_read_error().is_none() && ranged.take_read_error().is_none());
}

#[test]
fn a_bad_prebuilt_index_is_built_instead() {
    let (plain, file) = with_prebuilt();
    // the stored k-d tree's root claims itself as a child: the pack's tree is not used
    let pw = Pw::open(file.as_slice()).unwrap();
    let mut links: Vec<u32> = pw.read_rows("posts/kd/node", 0, 1).unwrap();
    links[2] = 0;
    let s = pw.section("posts/kd/node").unwrap();
    let mut bad = file.clone();
    let at = s.offset as usize;
    for (k, v) in links.iter().enumerate() {
        bad[at + 4 * k..at + 4 * k + 4].copy_from_slice(&v.to_le_bytes());
    }
    let pack = Pack::open(Pw::open(bad.as_slice()).unwrap()).unwrap();
    // its hash no longer matches, and the tree is refused
    assert!(pack.container().verify().is_err());
    assert!(pack.point_index("posts").unwrap().is_none());
    // a feature's stored tree whose leaf runs past its ring, and bands naming another feature's
    // edges: those features' are built instead, and the answers stay the built ones
    let pw = Pw::open(file.as_slice()).unwrap();
    let mut bad = file.clone();
    let poke = |bad: &mut Vec<u8>, name: &str, k: usize, v: u32| {
        let at = pw.section(name).unwrap().offset as usize + 4 * k;
        bad[at..at + 4].copy_from_slice(&v.to_le_bytes());
    };
    let node: Vec<u32> = pw
        .read_rows(
            "areas/ftree/node",
            0,
            pw.section("areas/ftree/node").unwrap().shape[0],
        )
        .unwrap();
    let leaf = node.chunks(3).position(|n| n[2] != u32::MAX).unwrap();
    poke(&mut bad, "areas/ftree/node", 3 * leaf + 1, 1 << 30);
    let edges = pw.section("areas/pip/edges").unwrap().shape[0] as usize;
    for k in 0..edges {
        poke(&mut bad, "areas/pip/edges", k, 1 << 31); // the closing edge of no ring
    }
    let (built, broken) = (
        Pack::open(Pw::open(plain.as_slice()).unwrap()).unwrap(),
        Pack::open(Pw::open(bad.as_slice()).unwrap()).unwrap(),
    );
    let (lb, lx) = (
        built.polygon_layer("areas").unwrap(),
        broken.polygon_layer("areas").unwrap(),
    );
    let ys: Vec<f64> = (0..1500).map(|i| 4.0 + (i % 97) as f64 * 0.19).collect();
    let xs: Vec<f64> = (0..1500).map(|i| -2.0 + (i % 211) as f64 * 0.113).collect();
    let rows: Vec<i64> = (0..ys.len() as i64).map(|i| i % lb.count() as i64).collect();
    assert_eq!(
        lx.nearest_edge_km(&ys, &xs, &rows).unwrap(),
        lb.nearest_edge_km(&ys, &xs, &rows).unwrap()
    );
    assert_eq!(lx.near_boundary(&ys, &xs, 25.0), lb.near_boundary(&ys, &xs, 25.0));
    assert_eq!(lx.query_every(&ys, &xs), lb.query_every(&ys, &xs));
}

#[test]
fn inflating_adds_the_prebuilt_indexes_a_pack_lacks() {
    use placewise_pack::prebuilt::Which;
    let (plain, file) = with_prebuilt();
    // a published pack with the layers' trees only
    let pack = Pack::open(Pw::open(plain.as_slice()).unwrap()).unwrap();
    let trees = placewise_pack::prebuilt::sections(&pack, Which::LAYER_TREES).unwrap();
    assert!(
        trees
            .iter()
            .all(|s| !s.name.contains("/ftree/") && !s.name.contains("/pip/"))
    );
    let (manifest, inputs) = crate::inputs_with_prebuilt(pack.container(), trees).unwrap();
    let mut published = Vec::new();
    write(&manifest, inputs, &small(), &mut published).unwrap();
    // inflated: the per-feature indexes are added, every section hashed
    let pack = Pack::open(Pw::open(published.as_slice()).unwrap()).unwrap();
    let missing = placewise_pack::prebuilt::sections(&pack, Which::MISSING).unwrap();
    let names: Vec<&str> = missing.iter().map(|s| s.name.as_str()).collect();
    assert_eq!(
        names,
        [
            "areas/ftree/start",
            "areas/ftree/cap",
            "areas/ftree/node",
            "areas/ftree/kids",
            "areas/pip/feature",
            "areas/pip/start",
            "areas/pip/edges"
        ]
    );
    let mut inflated = Vec::new();
    pack.container()
        .inflate_with(Some(&"a".repeat(64)), missing, &mut inflated)
        .unwrap();
    let pw = Pw::open(inflated.as_slice()).unwrap();
    assert!(pw.inflated());
    pw.verify_sections().unwrap();
    // what it now holds, the full set, answers as the pack built at runtime
    let full = Pack::open(Pw::open(file.as_slice()).unwrap()).unwrap();
    assert!(
        placewise_pack::prebuilt::sections(&full, Which::MISSING)
            .unwrap()
            .is_empty()
    );
    let pack = Pack::open(pw).unwrap();
    let (la, lb) = (
        pack.polygon_layer("areas").unwrap(),
        Pack::open(Pw::open(plain.as_slice()).unwrap()).unwrap(),
    );
    let lb = lb.polygon_layer("areas").unwrap();
    let ys: Vec<f64> = (0..1500).map(|i| 4.0 + (i % 97) as f64 * 0.19).collect();
    let xs: Vec<f64> = (0..1500).map(|i| -2.0 + (i % 211) as f64 * 0.113).collect();
    assert_eq!(la.near_boundary(&ys, &xs, 25.0), lb.near_boundary(&ys, &xs, 25.0));
    assert_eq!(la.query_every(&ys, &xs), lb.query_every(&ys, &xs));
    assert!(
        placewise_pack::prebuilt::sections(&pack, Which::MISSING)
            .unwrap()
            .is_empty()
    );
}
