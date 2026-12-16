//! The schema-3 pack writer (docs/pack-format.md, "Schema 3"): sections in, one `.pw` file out.
//!
//! The caller (packbuild, through `placewise._core.write_pw`) hands over the manifest and every
//! section's bytes; this crate owns every layout decision, so they live in one place:
//!
//! - what each section is for (its **role**, from its name and the manifest's layer kinds), and
//!   from that its frame size and its place in the file;
//! - the codec of each section, by trying them: raw unless compression saves 10%; delta coding
//!   for integer sections and per-kind zstd dictionaries where they save 5% over plain frames;
//! - row groups: a layer's row-aligned sections cut at the same rows, their frames interleaved;
//! - the directory, its hash, and the frame hashes.
//!
//! It links libzstd (level 19 and dictionary training) and runs threads, so it is a build-side
//! crate: the readers ([`placewise_pack::pw`]) decode with pure-Rust ruzstd.

#![forbid(unsafe_code)]

use std::collections::BTreeMap;
use std::io::Write;

use placewise_pack::Dtype;
use placewise_pack::pw::codec::delta_planes;
use placewise_pack::pw::format::{
    self, Codec, FLAG_INFLATED, Frame, HEADER_BYTES, MANIFEST, Section, SectionType,
};
use serde_json::Value;
use sha2::{Digest, Sha256};

/// How to write.
#[derive(Debug, Clone)]
pub struct Options {
    /// zstd level (19: the build is offline, and decoding speed doesn't depend on it).
    pub level: i32,
    /// Bytes of each frame's SHA-256 kept in the directory.
    pub frame_hash_bytes: usize,
    /// Compress at all (false: the inflated form, every section raw).
    pub compress: bool,
    /// Train per-kind dictionaries (codecs 3 and 4).
    pub dictionaries: bool,
    /// Frames for sections read a few elements at a time.
    pub small_frame: u32,
    /// Frames for sections read in runs (polygon coordinates, finer overviews, search).
    pub large_frame: u32,
    /// Rows per row group, unless a layer's manifest entry says otherwise (`rows_per_frame`).
    pub rows_per_frame: u64,
    /// Index sections are stored one frame each when their total (stored) is at most this, so
    /// a range reader prefetches them whole in one request.
    pub prefetch_limit: u64,
    /// Threads compressing frames (1: none).
    pub threads: usize,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            level: 19,
            frame_hash_bytes: 16,
            compress: true,
            dictionaries: true,
            small_frame: 16 << 10,
            large_frame: 64 << 10,
            rows_per_frame: 1024,
            prefetch_limit: 512 << 10,
            threads: 1,
        }
    }
}

/// One section to write.
#[derive(Debug, Clone)]
pub struct Input {
    pub name: String,
    pub ty: SectionType,
    pub shape: Vec<u64>,
    pub data: Vec<u8>,
}

/// What a section is for: its frame size and place in the file follow.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Role {
    /// Read before a query knows which features it needs (grids, offsets, bboxes, id lookups).
    Index,
    /// Prebuilt indexes (`<layer>/kd/*`, `<layer>/edges/*`; placewise_pack::prebuilt): always
    /// raw, so they are read in place from a memory map in both installed forms, and fetched by
    /// range, not prefetched with the index sections.
    Prebuilt,
    /// Simplified geometry of one zoom band.
    Overview(u32),
    /// A layer's row-aligned sections: columns, `fid`, `priority`, point coordinates.
    Rows,
    /// Polygon coordinates.
    Coords,
    /// Strings and names tables.
    Text,
    /// Worldview tables.
    Worldview,
    /// The forward-search index.
    Search,
    /// Anything else.
    Other,
}

impl Role {
    fn name(self) -> String {
        match self {
            Self::Index => "index".into(),
            Self::Prebuilt => "prebuilt".into(),
            Self::Overview(b) => format!("overview{b}"),
            Self::Rows => "rows".into(),
            Self::Coords => "coords".into(),
            Self::Text => "text".into(),
            Self::Worldview => "worldview".into(),
            Self::Search => "search".into(),
            Self::Other => "other".into(),
        }
    }
}

/// What the writer did with one section.
#[derive(Debug, Clone)]
pub struct SectionReport {
    pub name: String,
    pub role: String,
    pub raw_bytes: u64,
    pub stored_bytes: u64,
    pub codec: u8,
    pub frames: usize,
    /// Stored bytes under each codec tried (code, bytes).
    pub tried: Vec<(u8, u64)>,
}

/// What the writer wrote.
#[derive(Debug, Clone, Default)]
pub struct Report {
    pub file_bytes: u64,
    /// Header, directory and manifest: what opening reads.
    pub head_bytes: u64,
    pub dir_bytes: u64,
    pub dir_sha256: String,
    pub sha256: String,
    /// Raw bytes of every section: the inflated form's payload.
    pub raw_bytes: u64,
    pub sections: Vec<SectionReport>,
    /// Dictionaries kept (name, bytes).
    pub dictionaries: Vec<(String, u64)>,
}

/// Why writing failed.
#[derive(Debug)]
pub struct WriteError(pub String);

impl core::fmt::Display for WriteError {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        f.write_str(&self.0)
    }
}

impl core::error::Error for WriteError {}

fn err(m: impl Into<String>) -> WriteError {
    WriteError(m.into())
}

struct Plan {
    input: Input,
    role: Role,
    /// manifest order of its layer (usize::MAX: not a layer's)
    layer: usize,
    frame_bytes: u32,
    codec: Codec,
    dict: Option<String>,
    frames: Vec<Vec<u8>>,
    tried: Vec<(u8, u64)>,
}

impl Plan {
    fn stored(&self) -> u64 {
        if self.codec == Codec::Raw {
            self.input.data.len() as u64
        } else {
            self.frames.iter().map(|f| f.len() as u64).sum()
        }
    }

    /// The dictionary kind it may use, if any.
    fn dict_kind(&self) -> Option<String> {
        match (self.role, self.input.ty) {
            (Role::Rows, SectionType::Array(d)) => Some(format!("rows-{}", dtype_name(d))),
            (Role::Text, SectionType::Utf8) => Some(if self.input.name.contains("/names/") {
                "names".into()
            } else {
                "strings".into()
            }),
            _ => None,
        }
    }
}

fn dtype_name(d: Dtype) -> &'static str {
    match d {
        Dtype::U1 => "u1",
        Dtype::I1 => "i1",
        Dtype::U2 => "u2",
        Dtype::I2 => "i2",
        Dtype::U4 => "u4",
        Dtype::I4 => "i4",
        Dtype::U8 => "u8",
        Dtype::I8 => "i8",
        Dtype::F4 => "f4",
        Dtype::F8 => "f8",
        Dtype::Bool => "b1",
    }
}

/// Integer width for delta coding (2, 4 or 8 bytes), None for anything else.
fn delta_width(ty: SectionType) -> Option<usize> {
    match ty {
        SectionType::Array(Dtype::U2 | Dtype::I2) => Some(2),
        SectionType::Array(Dtype::U4 | Dtype::I4) => Some(4),
        SectionType::Array(Dtype::U8 | Dtype::I8) => Some(8),
        _ => None,
    }
}

/// The role of section `name` of a pack whose layers are `layers` (name -> (order, kind)).
pub fn role_of(name: &str, layers: &BTreeMap<String, (usize, String)>) -> (Role, usize) {
    if name.starts_with("search/") {
        return (Role::Search, usize::MAX);
    }
    if name.starts_with("worldview/") {
        return (Role::Worldview, usize::MAX);
    }
    let Some((layer, rest)) = name.split_once('/') else {
        return (Role::Other, usize::MAX);
    };
    if placewise_pack::prebuilt::is_prebuilt(name) {
        return (Role::Prebuilt, layers.get(layer).map_or(usize::MAX, |l| l.0));
    }
    let Some((order, kind)) = layers.get(layer) else {
        // a names pack's tables name another pack's layer (manifest `targets`)
        return match rest {
            "names/fid.fence" => (Role::Index, usize::MAX),
            r if r.starts_with("names/") => (Role::Text, usize::MAX),
            _ => (Role::Other, usize::MAX),
        };
    };
    let role = match rest {
        "grid/cell" | "grid/items" | "grid/inside" | "pcell/start" | "geom/bbox" | "geom/feature"
        | "geom/part" | "geom/ring" | "fid.order" | "col/id.except_rows" | "col/id.except_ids"
        | "names/fid.fence" | "names/start" => Role::Index,
        "fid" | "priority" => Role::Rows,
        "geom/lat" | "geom/lon" if kind == "point" => Role::Rows,
        "geom/lat" | "geom/lon" => Role::Coords,
        "strings" => Role::Text,
        r if r.starts_with("col/") => Role::Rows,
        r if r.starts_with("names/") => Role::Text,
        r if r.starts_with("overview/") => {
            let band = r
                .split('/')
                .nth(1)
                .and_then(|b| b.parse().ok())
                .unwrap_or(u32::MAX);
            Role::Overview(band)
        }
        _ => Role::Other,
    };
    (role, *order)
}

/// Compress `data` cut into frames of `frame_bytes` with `codec` (and `dict` for codecs 3, 4).
fn frames_of(
    data: &[u8],
    frame_bytes: u32,
    codec: Codec,
    width: usize,
    dict: Option<&[u8]>,
    o: &Options,
) -> Result<Vec<Vec<u8>>, WriteError> {
    let pieces: Vec<&[u8]> = data.chunks(frame_bytes.max(1) as usize).collect();
    let one = |piece: &[u8]| -> Result<Vec<u8>, WriteError> {
        let input = if codec.delta() {
            Cow::Owned(delta_planes(piece, width))
        } else {
            Cow::Borrowed(piece)
        };
        let mut c = match dict {
            Some(d) => zstd::bulk::Compressor::with_dictionary(o.level, d),
            None => zstd::bulk::Compressor::new(o.level),
        }
        .map_err(|e| err(format!("zstd: {e}")))?;
        c.include_checksum(false).map_err(|e| err(format!("zstd: {e}")))?;
        c.include_contentsize(true)
            .map_err(|e| err(format!("zstd: {e}")))?;
        c.compress(&input).map_err(|e| err(format!("zstd: {e}")))
    };
    if o.threads <= 1 || pieces.len() < 2 {
        return pieces.into_iter().map(one).collect();
    }
    let per = pieces.len().div_ceil(o.threads);
    std::thread::scope(|scope| {
        let handles: Vec<_> = pieces
            .chunks(per)
            .map(|chunk| scope.spawn(move || chunk.iter().map(|p| one(p)).collect::<Result<Vec<_>, _>>()))
            .collect();
        let mut out = Vec::with_capacity(pieces.len());
        for h in handles {
            out.extend(h.join().map_err(|_| err("a compression thread panicked"))??);
        }
        Ok(out)
    })
}

use std::borrow::Cow;

fn total(frames: &[Vec<u8>]) -> u64 {
    frames.iter().map(|f| f.len() as u64).sum()
}

/// Choose the codec of one plan without dictionaries: raw unless zstd saves 10%; delta when it
/// is 5% smaller than plain zstd.
fn choose(p: &mut Plan, o: &Options) -> Result<(), WriteError> {
    let raw = p.input.data.len() as u64;
    if !o.compress || raw == 0 || p.frame_bytes == 0 || p.role == Role::Prebuilt {
        p.codec = Codec::Raw;
        return Ok(());
    }
    let plain = frames_of(&p.input.data, p.frame_bytes, Codec::Zstd, 1, None, o)?;
    p.tried.push((Codec::Zstd.code(), total(&plain)));
    let (mut codec, mut best) = (Codec::Zstd, plain);
    if let Some(w) = delta_width(p.input.ty) {
        let delta = frames_of(&p.input.data, p.frame_bytes, Codec::DeltaZstd, w, None, o)?;
        p.tried.push((Codec::DeltaZstd.code(), total(&delta)));
        if (total(&delta) as f64) < 0.95 * total(&best) as f64 {
            (codec, best) = (Codec::DeltaZstd, delta);
        }
    }
    if (total(&best) as f64) < 0.9 * raw as f64 {
        p.codec = codec;
        p.frames = best;
    } else {
        p.codec = Codec::Raw;
        p.frames = Vec::new();
    }
    Ok(())
}

/// Train one dictionary per kind and adopt it on the sections it shrinks by 5% over their plain
/// zstd frames. Returns the dictionaries kept, by kind.
fn dictionaries(plans: &mut [Plan], o: &Options) -> Result<BTreeMap<String, Vec<u8>>, WriteError> {
    let mut kinds: BTreeMap<String, Vec<usize>> = BTreeMap::new();
    for (i, p) in plans.iter().enumerate() {
        if p.codec != Codec::Raw {
            if let Some(k) = p.dict_kind() {
                kinds.entry(k).or_default().push(i);
            }
        }
    }
    let mut kept = BTreeMap::new();
    let mut ids = std::collections::BTreeSet::new();
    for (kind, members) in kinds {
        let raw: u64 = members.iter().map(|&i| plans[i].input.data.len() as u64).sum();
        if raw < 256 << 10 {
            continue; // too little to learn from, and too little to gain
        }
        let mut samples: Vec<Vec<u8>> = Vec::new();
        for &i in &members {
            let p = &plans[i];
            let width = delta_width(p.input.ty);
            for piece in p.input.data.chunks(p.frame_bytes as usize) {
                samples.push(match (p.codec.delta(), width) {
                    (true, Some(w)) => delta_planes(piece, w),
                    _ => piece.to_vec(),
                });
            }
        }
        let size = ((raw / 100) as usize).clamp(8 << 10, 64 << 10);
        let Ok(dict) = zstd::dict::from_samples(&samples, size) else {
            continue;
        };
        let id = dict_id(&dict);
        if id == 0 || !ids.insert(id) {
            continue;
        }
        let mut used = false;
        for &i in &members {
            let p = &mut plans[i];
            let plain = p
                .tried
                .iter()
                .find(|t| t.0 == Codec::Zstd.code())
                .map_or(u64::MAX, |t| t.1);
            let codec = if p.codec.delta() {
                Codec::DeltaZstdDict
            } else {
                Codec::ZstdDict
            };
            let width = delta_width(p.input.ty).unwrap_or(1);
            let frames = frames_of(&p.input.data, p.frame_bytes, codec, width, Some(&dict), o)?;
            let size = total(&frames);
            p.tried.push((codec.code(), size));
            if (size as f64) < 0.95 * plain as f64 && size < p.stored() {
                p.codec = codec;
                p.frames = frames;
                p.dict = Some(kind.clone());
                used = true;
            }
        }
        if used {
            kept.insert(kind, dict);
        }
    }
    Ok(kept)
}

/// A zstd dictionary's id (bytes 4..8 after its magic), 0 for a raw-content dictionary.
fn dict_id(dict: &[u8]) -> u32 {
    if dict.len() >= 8 && dict[..4] == [0x37, 0xA4, 0x30, 0xEC] {
        u32::from_le_bytes(dict[4..8].try_into().expect("4 bytes"))
    } else {
        0
    }
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

/// Write a pack: `manifest` (the JSON document; its `layers` object gives each layer's kind and
/// `rows_per_frame`) and `inputs` (every other section), to `out`.
pub fn write(
    manifest: &Value,
    inputs: Vec<Input>,
    o: &Options,
    out: &mut dyn Write,
) -> Result<Report, WriteError> {
    if !(1..=format::MAX_FRAME_HASH).contains(&o.frame_hash_bytes) {
        return Err(err("frame_hash_bytes must be 1 to 32"));
    }
    if manifest.get("schema").and_then(Value::as_u64) != Some(3) {
        return Err(err("manifest: schema must be 3"));
    }
    let layer_meta = manifest
        .get("layers")
        .and_then(Value::as_object)
        .ok_or_else(|| err("manifest: 'layers' must be an object"))?;
    let layers: BTreeMap<String, (usize, String)> = layer_meta
        .iter()
        .enumerate()
        .map(|(i, (name, m))| {
            let kind = m.get("kind").and_then(Value::as_str).unwrap_or("").to_string();
            (name.clone(), (i, kind))
        })
        .collect();
    let rows_of = |layer: usize| -> (u64, u64) {
        let (_, m) = layer_meta.iter().nth(layer).expect("a layer");
        let count = m.get("count").and_then(Value::as_u64).unwrap_or(0);
        let rpf = m
            .get("rows_per_frame")
            .and_then(Value::as_u64)
            .unwrap_or(o.rows_per_frame);
        (count, rpf.max(1))
    };
    names::check(manifest, &inputs)?;
    let mut seen = std::collections::BTreeSet::new();
    let mut plans = Vec::with_capacity(inputs.len());
    for input in inputs {
        if !format::valid_name(&input.name) || input.name == MANIFEST || input.name.starts_with("dict/") {
            return Err(err(format!(
                "{:?}: not a section name the writer takes",
                input.name
            )));
        }
        if !seen.insert(input.name.clone()) {
            return Err(err(format!("{}: given twice", input.name)));
        }
        let elements: u64 = input.shape.iter().product();
        if input.shape.is_empty()
            || input.shape.len() > 2
            || elements * input.ty.element_size() as u64 != input.data.len() as u64
        {
            return Err(err(format!(
                "{}: shape {:?} and {} bytes",
                input.name,
                input.shape,
                input.data.len()
            )));
        }
        let (mut role, layer) = role_of(&input.name, &layers);
        if role == Role::Rows && input.shape[0] != rows_of(layer).0 {
            role = Role::Other; // not row-aligned after all
        }
        let row_bytes = input.ty.element_size() as u64 * input.shape.get(1).copied().unwrap_or(1).max(1);
        let frame_bytes = match role {
            Role::Rows => (rows_of(layer).1 * row_bytes) as u32,
            Role::Overview(0) => input.data.len() as u32,
            Role::Overview(_) | Role::Coords | Role::Search => round_to(o.large_frame, row_bytes),
            _ => round_to(o.small_frame, row_bytes),
        };
        plans.push(Plan {
            input,
            role,
            layer,
            frame_bytes,
            codec: Codec::Raw,
            dict: None,
            frames: Vec::new(),
            tried: Vec::new(),
        });
    }
    for p in &mut plans {
        choose(p, o)?;
    }
    // index sections whole when they are few enough to prefetch in one request
    let index_stored: u64 = plans
        .iter()
        .filter(|p| p.role == Role::Index)
        .map(Plan::stored)
        .sum();
    if o.compress && index_stored <= o.prefetch_limit {
        for p in plans
            .iter_mut()
            .filter(|p| p.role == Role::Index && !p.input.data.is_empty())
        {
            p.frame_bytes = p.input.data.len() as u32;
            p.tried.clear();
            choose(p, o)?;
        }
    }
    let dicts = if o.compress && o.dictionaries {
        dictionaries(&mut plans, o)?
    } else {
        BTreeMap::new()
    };
    // file order: manifest, dictionaries, then by role, band, layer and name
    plans.sort_by(|a, b| (a.role, a.layer, &a.input.name).cmp(&(b.role, b.layer, &b.input.name)));
    let manifest_bytes = serde_json::to_vec(manifest).map_err(|e| err(format!("manifest: {e}")))?;
    let mut sections: Vec<Section> = Vec::new();
    let raw_section = |name: &str, ty: SectionType, data: &[u8]| Section {
        name: name.into(),
        ty,
        codec: Codec::Raw,
        shape: vec![data.len() as u64],
        dict: 0,
        offset: 0,
        stored_length: data.len() as u64,
        raw_length: data.len() as u64,
        frame_bytes: 0,
        frames: Vec::new(),
        sha256: Sha256::digest(data).into(),
    };
    sections.push(raw_section(MANIFEST, SectionType::Json, &manifest_bytes));
    let mut dict_index = BTreeMap::new();
    for (kind, d) in &dicts {
        dict_index.insert(kind.clone(), sections.len() as u16);
        sections.push(raw_section(&format!("dict/{kind}"), SectionType::Bytes, d));
    }
    for p in &plans {
        let i = &p.input;
        sections.push(Section {
            name: i.name.clone(),
            ty: i.ty,
            codec: p.codec,
            shape: i.shape.clone(),
            dict: p.dict.as_ref().map_or(0, |k| dict_index[k]),
            offset: 0,
            stored_length: p.stored(),
            raw_length: i.data.len() as u64,
            frame_bytes: if p.codec == Codec::Raw { 0 } else { p.frame_bytes },
            frames: p
                .frames
                .iter()
                .map(|f| Frame {
                    offset: 0,
                    length: f.len() as u32,
                    hash: Sha256::digest(f)[..o.frame_hash_bytes].into(),
                })
                .collect(),
            sha256: Sha256::digest(&i.data).into(),
        });
    }
    // layout: what goes where, as runs of (section, frame or None for raw bytes)
    let first_plan = 1 + dicts.len();
    let mut runs: Vec<Vec<(usize, Option<usize>)>> = Vec::new();
    for s in 0..first_plan {
        runs.push(vec![(s, None)]);
    }
    let mut k = 0;
    while k < plans.len() {
        let p = &plans[k];
        if p.role == Role::Rows && p.codec != Codec::Raw {
            // the layer's framed row sections, interleaved frame by frame
            let mut group = vec![k];
            let mut j = k + 1;
            while j < plans.len() && plans[j].role == Role::Rows && plans[j].layer == p.layer {
                if plans[j].codec != Codec::Raw {
                    group.push(j);
                }
                j += 1;
            }
            let most = group.iter().map(|&g| plans[g].frames.len()).max().unwrap_or(0);
            let mut run = Vec::new();
            for f in 0..most {
                for &g in &group {
                    if f < plans[g].frames.len() {
                        run.push((first_plan + g, Some(f)));
                    }
                }
            }
            runs.push(run);
            for (r, plan) in plans.iter().enumerate().take(j).skip(k + 1) {
                if plan.codec == Codec::Raw {
                    runs.push(vec![(first_plan + r, None)]);
                }
            }
            k = j;
            continue;
        }
        runs.push(if p.codec == Codec::Raw {
            vec![(first_plan + k, None)]
        } else {
            (0..p.frames.len()).map(|f| (first_plan + k, Some(f))).collect()
        });
        k += 1;
    }
    let dir_len = format::encode_directory(&sections, o.frame_hash_bytes).len() as u64;
    let mut at = format::align(HEADER_BYTES as u64 + dir_len);
    for run in &runs {
        at = format::align(at);
        for &(s, f) in run {
            match f {
                None => {
                    sections[s].offset = at;
                    at += sections[s].raw_length;
                }
                Some(f) => {
                    if f == 0 {
                        sections[s].offset = at;
                    }
                    sections[s].frames[f].offset = at;
                    at += u64::from(sections[s].frames[f].length);
                }
            }
        }
    }
    let file_bytes = format::align(at);
    let dir = format::encode_directory(&sections, o.frame_hash_bytes);
    let flags = if o.compress { 0 } else { FLAG_INFLATED };
    let header = format::encode_header(flags, &dir);
    let mut w = Hashing {
        w: out,
        n: 0,
        sha: Sha256::new(),
    };
    w.put(&header)?;
    w.put(&dir)?;
    for run in &runs {
        w.pad_to(format::align(w.n))?;
        for &(s, f) in run {
            let bytes: &[u8] = if s == 0 {
                &manifest_bytes
            } else if s < first_plan {
                let kind = sections[s].name.trim_start_matches("dict/");
                &dicts[kind]
            } else {
                let p = &plans[s - first_plan];
                match f {
                    None => &p.input.data,
                    Some(f) => &p.frames[f],
                }
            };
            w.put(bytes)?;
        }
    }
    w.pad_to(file_bytes)?;
    let mut report = Report {
        file_bytes,
        head_bytes: sections[0].offset + sections[0].raw_length,
        dir_bytes: dir.len() as u64,
        dir_sha256: hex(&header[32..64]),
        sha256: hex(&w.sha.finalize()),
        raw_bytes: sections.iter().map(|s| s.raw_length).sum(),
        sections: Vec::new(),
        dictionaries: dicts
            .iter()
            .map(|(k, d)| (format!("dict/{k}"), d.len() as u64))
            .collect(),
    };
    for p in &plans {
        report.sections.push(SectionReport {
            name: p.input.name.clone(),
            role: p.role.name(),
            raw_bytes: p.input.data.len() as u64,
            stored_bytes: p.stored(),
            codec: p.codec.code(),
            frames: p.frames.len(),
            tried: p.tried.clone(),
        });
    }
    Ok(report)
}

/// What writing pack `pw` again takes: its manifest and every section's raw bytes, less its
/// dictionaries and `inflated_from` (the writer makes its own form) and any prebuilt index
/// sections, with `prebuilt` (placewise_pack::prebuilt::sections of the same pack) added. Every
/// other section keeps its bytes, so the pack answers as before.
pub fn inputs_with_prebuilt<S: placewise_pack::ByteSource>(
    pw: &placewise_pack::pw::Pw<S>,
    prebuilt: Vec<placewise_pack::prebuilt::Section>,
) -> Result<(Value, Vec<Input>), WriteError> {
    let manifest = pw.manifest().clone();
    let mut inputs = Vec::new();
    for (i, s) in pw.sections().iter().enumerate() {
        if s.name == MANIFEST
            || s.name.starts_with("dict/")
            || s.name == placewise_pack::pw::INFLATED_FROM
            || placewise_pack::prebuilt::is_prebuilt(&s.name)
        {
            continue;
        }
        let data = pw
            .section_bytes(i)
            .map_err(|e| err(format!("{}: {e}", s.name)))?
            .into_owned();
        inputs.push(Input {
            name: s.name.clone(),
            ty: s.ty,
            shape: s.shape.clone(),
            data,
        });
    }
    inputs.extend(prebuilt.into_iter().map(|s| Input {
        name: s.name,
        ty: SectionType::Array(s.dtype),
        shape: s.shape,
        data: s.data,
    }));
    Ok((manifest, inputs))
}

/// `bytes` rounded down to a whole number of rows (at least one row).
fn round_to(bytes: u32, row: u64) -> u32 {
    let row = row.max(1);
    ((u64::from(bytes) / row).max(1) * row) as u32
}

struct Hashing<'w> {
    w: &'w mut dyn Write,
    n: u64,
    sha: Sha256,
}

impl Hashing<'_> {
    fn put(&mut self, b: &[u8]) -> Result<(), WriteError> {
        self.w.write_all(b).map_err(|e| err(format!("writing: {e}")))?;
        self.sha.update(b);
        self.n += b.len() as u64;
        Ok(())
    }

    fn pad_to(&mut self, at: u64) -> Result<(), WriteError> {
        let pad = at.checked_sub(self.n).ok_or_else(|| err("layout overlaps"))?;
        self.put(&vec![0u8; pad as usize])
    }
}

mod names;
#[cfg(test)]
mod tests;
