//! [`Pw`]: a schema-3 file read through a [`ByteSource`], as a [`Container`].
//!
//! Two ways in:
//!
//! - **whole sections**, as the layer code reads schema 2: a raw section is borrowed from the
//!   source (zero-copy from a memory map or a buffer); a framed one is decoded once, every frame,
//!   and kept for the pack's lifetime. String columns are presented as schema 2 has them (indexes
//!   into the layer's string table), translated from the stored byte offsets once per column.
//! - **byte ranges** ([`Pw::read`], [`Pw::prefetch`]), for range readers ([`crate::pw::lookup`]):
//!   only the frames a range touches are fetched and decoded, and decoded frames sit in a cache
//!   bounded in bytes (least recently used out first), so a long session stays inside its budget.
//!
//! Nothing here opens files or sockets: the bytes come from whoever opened the pack.

use std::borrow::Cow;
use std::collections::BTreeMap;
use std::sync::{Arc, Mutex, OnceLock};

use serde_json::Value;
use sha2::{Digest, Sha256};

use crate::array::{ArrayInfo, Dtype};
use crate::container::{Container, Frames, RawArray};
use crate::error::Error;
use crate::layer::StringTable;
use crate::ordered::Ordered;
use crate::pw::codec::{Decoders, undelta_planes};
use crate::pw::format::{self, Codec, Directory, FLAG_INFLATED, HEADER_BYTES, Section, SectionType};
use crate::pw::lazy::Lazy;
use crate::source::ByteSource;

/// The decoded frame cache's default bound: 32 MiB per pack, for range readers, whose frames
/// cost a request each.
pub const DEFAULT_FRAME_CACHE: usize = 32 << 20;
/// The bound for an installed pack read from a memory map: 8 MiB. Its frames are a page fault
/// and a decode away, and a layer keeps what it has decoded of each feature it tests, so frames
/// are only passed through (docs/pack-format.md, "Installed form").
pub const INSTALLED_FRAME_CACHE: usize = 8 << 20;
/// What a reader without the index's `head_bytes` reads first.
pub const DEFAULT_HEAD_GUESS: u64 = 64 << 10;
/// Index sections are prefetched in one request after opening when they total at most this.
pub const DEFAULT_PREFETCH_LIMIT: u64 = 512 << 10;
/// The section an inflated pack records the published file's SHA-256 in.
pub const INFLATED_FROM: &str = "inflated_from";

/// How to open a pack.
#[derive(Debug, Clone)]
pub struct Options {
    /// Check each frame's hash as it is read (a range reader trusting nothing but the index).
    /// Installed packs were checked whole at install, so it is off by default.
    pub verify_frames: bool,
    /// Bound on decoded frames kept for range reads, in bytes.
    pub frame_cache_bytes: usize,
    /// Bytes to read first (the index's `head_bytes`), so opening is one request.
    pub head_bytes: Option<u64>,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            verify_frames: false,
            frame_cache_bytes: DEFAULT_FRAME_CACHE,
            head_bytes: None,
        }
    }
}

type FrameKey = (u32, u32);

/// Decoded frames, bounded in bytes, least recently used out first.
#[derive(Default)]
struct FrameCache {
    cap: usize,
    used: usize,
    tick: u64,
    frames: BTreeMap<FrameKey, (Arc<[u8]>, u64)>,
    by_use: BTreeMap<u64, FrameKey>,
}

impl FrameCache {
    fn get(&mut self, key: FrameKey) -> Option<Arc<[u8]>> {
        let (data, used) = self.frames.get_mut(&key)?;
        self.by_use.remove(used);
        self.tick += 1;
        *used = self.tick;
        self.by_use.insert(self.tick, key);
        Some(Arc::clone(data))
    }

    fn put(&mut self, key: FrameKey, data: Arc<[u8]>) {
        if self.frames.contains_key(&key) {
            return;
        }
        self.tick += 1;
        self.used += data.len();
        self.frames.insert(key, (data, self.tick));
        self.by_use.insert(self.tick, key);
        while self.used > self.cap && self.by_use.len() > 1 {
            let (&oldest, &k) = self.by_use.iter().next().expect("not empty");
            self.by_use.remove(&oldest);
            if let Some((d, _)) = self.frames.remove(&k) {
                self.used -= d.len();
            }
        }
    }
}

/// Counters of what a pack has read from its source.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct ReadStats {
    /// Frames decoded (range reads and whole sections).
    pub frames_decoded: u64,
    /// Decoded bytes those frames gave.
    pub decoded_bytes: u64,
}

/// A schema-3 pack over a byte source.
pub struct Pw<S> {
    src: S,
    dir: Directory,
    by_name: BTreeMap<String, usize>,
    manifest: Value,
    pack_json: Value,
    options: Options,
    decoders: OnceLock<Result<Arc<Decoders>, Error>>,
    whole: Vec<OnceLock<Arc<[u8]>>>,
    /// sections read a frame at a time ([`Container::lazy`]), one per section
    lazy: Vec<OnceLock<Option<Lazy>>>,
    /// str columns (and id exceptions) as string-table indexes, i4
    translated: Vec<OnceLock<Box<[u8]>>>,
    /// section -> its layer, for str columns
    str_columns: BTreeMap<usize, String>,
    /// layer -> where each string starts in `<layer>/strings` (plus the end)
    starts: BTreeMap<String, OnceLock<Vec<i64>>>,
    cache: Mutex<FrameCache>,
    stats: Arc<Mutex<ReadStats>>,
}

fn json_err(what: &str, e: impl core::fmt::Display) -> Error {
    Error::Format(format!("{what}: {e}"))
}

impl<S: ByteSource> Pw<S> {
    /// Open with default [`Options`].
    pub fn open(src: S) -> Result<Self, Error> {
        Self::open_with(src, Options::default())
    }

    /// Read the header, the directory and the manifest, and check them; nothing else is read.
    /// On a ranged source that is one request of `options.head_bytes` (or 64 KiB, then more if
    /// the directory is longer).
    pub fn open_with(src: S, options: Options) -> Result<Self, Error> {
        let size = src.size();
        let guess = options.head_bytes.unwrap_or(DEFAULT_HEAD_GUESS).min(size);
        src.prefetch(&[(0, guess as usize)])?;
        if size < HEADER_BYTES as u64 {
            return Err(Error::Format("not a schema-3 pack (too short)".into()));
        }
        let (flags, dir_len, dir_sha) = format::parse_header(&src.bytes(0, HEADER_BYTES)?)?;
        let dir_end = HEADER_BYTES as u64 + dir_len;
        if dir_end > size {
            return Err(Error::Format(
                "pack directory runs past the end of the file".into(),
            ));
        }
        let dir_bytes = src.bytes(HEADER_BYTES as u64, dir_len as usize)?;
        let dir = format::parse_directory(flags, &dir_bytes, dir_sha, size)?;
        drop(dir_bytes);
        let m = &dir.sections[0];
        let raw = src.bytes(m.offset, m.raw_length as usize)?;
        if Sha256::digest(&raw)[..] != m.sha256[..] {
            return Err(Error::Integrity(
                "manifest: sha256 mismatch (corrupt or modified)".into(),
            ));
        }
        let ordered = Ordered::parse(&raw).map_err(|e| json_err("manifest", e))?;
        let manifest = ordered.to_value();
        drop(raw);
        if manifest.get("schema").and_then(Value::as_u64) != Some(3) {
            return Err(Error::Format("manifest: schema is not 3".into()));
        }
        let layers = manifest
            .get("layers")
            .and_then(Value::as_object)
            .ok_or_else(|| Error::Format("manifest: 'layers' must be an object".into()))?;
        // the pack's layers in the manifest's order, which answers depend on
        let in_order = ordered
            .get("layers")
            .and_then(Ordered::as_object)
            .unwrap_or_default();
        let mut names: Vec<&str> = Vec::with_capacity(in_order.len());
        for (k, _) in in_order {
            if !names.contains(&k.as_str()) {
                names.push(k);
            }
        }
        let mut pack_json = manifest.clone();
        if let Some(obj) = pack_json.as_object_mut() {
            obj.insert("layers".into(), Value::from(names));
            obj.remove("search");
        }
        let by_name: BTreeMap<String, usize> = dir
            .sections
            .iter()
            .enumerate()
            .map(|(i, s)| (s.name.clone(), i))
            .collect();
        let mut str_columns = BTreeMap::new();
        let mut starts = BTreeMap::new();
        for (layer, meta) in layers {
            starts.insert(layer.clone(), OnceLock::new());
            let fields = meta.get("fields").and_then(Value::as_object);
            for (field, spec) in fields.into_iter().flatten() {
                if spec.get("type").and_then(Value::as_str) == Some("str") {
                    if let Some(&i) = by_name.get(&format!("{layer}/col/{field}")) {
                        str_columns.insert(i, layer.clone());
                    }
                }
            }
            if let Some(&i) = by_name.get(&format!("{layer}/col/id.except_ids")) {
                str_columns.insert(i, layer.clone());
            }
        }
        let n = dir.sections.len();
        let cache = FrameCache {
            cap: options.frame_cache_bytes,
            ..FrameCache::default()
        };
        Ok(Self {
            src,
            dir,
            by_name,
            manifest,
            pack_json,
            options,
            decoders: OnceLock::new(),
            whole: (0..n).map(|_| OnceLock::new()).collect(),
            lazy: (0..n).map(|_| OnceLock::new()).collect(),
            translated: (0..n).map(|_| OnceLock::new()).collect(),
            str_columns,
            starts,
            cache: Mutex::new(cache),
            stats: Arc::new(Mutex::new(ReadStats::default())),
        })
    }

    /// The source.
    pub fn source(&self) -> &S {
        &self.src
    }

    /// The manifest section, as stored.
    pub fn manifest(&self) -> &Value {
        &self.manifest
    }

    /// Whether every section is raw (the inflated form).
    pub fn inflated(&self) -> bool {
        self.dir.flags & FLAG_INFLATED != 0
    }

    /// Every section, in directory (and file) order.
    pub fn sections(&self) -> &[Section] {
        &self.dir.sections
    }

    /// The section called `name`.
    pub fn section(&self, name: &str) -> Option<&Section> {
        self.by_name.get(name).map(|&i| &self.dir.sections[i])
    }

    /// The directory's SHA-256 (the header's).
    pub fn dir_sha256(&self) -> [u8; 32] {
        self.dir.dir_sha256
    }

    /// Bytes from the start of the file to the end of the manifest: what opening reads.
    pub fn head_bytes(&self) -> u64 {
        let m = &self.dir.sections[0];
        (m.offset + m.raw_length).max(self.dir.head_bytes)
    }

    /// What has been decoded so far.
    pub fn stats(&self) -> ReadStats {
        *self.stats.lock().unwrap_or_else(|e| e.into_inner())
    }

    /// Bytes of decoded frames held for range reads.
    pub fn frame_cache_bytes(&self) -> usize {
        self.cache.lock().unwrap_or_else(|e| e.into_inner()).used
    }

    /// Decoded bytes the reader holds: sections decoded whole, string columns translated, the
    /// frames of sections read a frame at a time, and the frame cache.
    pub fn held_bytes(&self) -> usize {
        let whole: usize = self.whole.iter().filter_map(OnceLock::get).map(|b| b.len()).sum();
        let translated: usize = self
            .translated
            .iter()
            .filter_map(OnceLock::get)
            .map(|b| b.len())
            .sum();
        let lazy: usize = self
            .lazy
            .iter()
            .filter_map(|l| l.get()?.as_ref())
            .map(Lazy::kept_bytes)
            .sum();
        whole + translated + lazy + self.frame_cache_bytes()
    }

    fn index(&self, name: &str) -> Result<usize, Error> {
        self.by_name
            .get(name)
            .copied()
            .ok_or_else(|| Error::Format(format!("{name}: missing")))
    }

    fn decoders(&self) -> Result<&Arc<Decoders>, Error> {
        let made = self.decoders.get_or_init(|| {
            let mut dicts = Vec::new();
            for s in &self.dir.sections {
                if s.name.starts_with("dict/") && s.ty == SectionType::Bytes && s.codec == Codec::Raw {
                    dicts.push(self.src.bytes(s.offset, s.raw_length as usize)?.into_owned());
                }
            }
            Decoders::new(dicts).map(Arc::new)
        });
        made.as_ref().map_err(Clone::clone)
    }

    /// Fetch, check and decode frame k of section i.
    fn decode_frame(&self, i: usize, k: usize) -> Result<Vec<u8>, Error> {
        let s = &self.dir.sections[i];
        let f = &s.frames[k];
        let stored = self.src.bytes(f.offset, f.length as usize)?;
        if self.options.verify_frames {
            let h = Sha256::digest(&stored);
            if h[..f.hash.len()] != f.hash[..] {
                return Err(Error::Integrity(format!(
                    "{}: frame {k}: sha256 mismatch (corrupt or modified)",
                    s.name
                )));
            }
        }
        let raw_len = s.frame_raw_len(k);
        let mut out = self.decoders()?.decode(&stored, raw_len)?;
        if s.codec.delta() {
            out = undelta_planes(&out, s.ty.element_size());
        }
        let mut st = self.stats.lock().unwrap_or_else(|e| e.into_inner());
        st.frames_decoded += 1;
        st.decoded_bytes += out.len() as u64;
        Ok(out)
    }

    fn decode_section(&self, i: usize) -> Result<Vec<u8>, Error> {
        let s = &self.dir.sections[i];
        let ranges: Vec<(u64, usize)> = s.frames.iter().map(|f| (f.offset, f.length as usize)).collect();
        self.src.prefetch(&ranges)?;
        let mut out = Vec::with_capacity(s.raw_length as usize);
        for k in 0..s.frames.len() {
            out.extend_from_slice(&self.decode_frame(i, k)?);
        }
        // kept decoded from now on: the stored frames needn't stay resident
        self.src.release(&ranges);
        Ok(out)
    }

    /// Section i's raw bytes, whole: borrowed when stored raw, else decoded once and kept.
    pub fn section_bytes(&self, i: usize) -> Result<Cow<'_, [u8]>, Error> {
        let s = &self.dir.sections[i];
        if s.codec == Codec::Raw {
            return Ok(self.src.bytes(s.offset, s.raw_length as usize)?);
        }
        if let Some(b) = self.whole[i].get() {
            return Ok(Cow::Borrowed(b));
        }
        let decoded: Arc<[u8]> = self.decode_section(i)?.into();
        let _ = self.whole[i].set(decoded);
        Ok(Cow::Borrowed(self.whole[i].get().expect("just set")))
    }

    /// Section i whole, held by a shared owner ([`Container::shared`]): a raw section where the
    /// source maps it, else the section decoded once and kept (None for a raw section the source
    /// can only borrow or copy).
    pub fn section_shared(&self, i: usize) -> Result<Option<crate::source::Shared>, Error> {
        let s = &self.dir.sections[i];
        if s.codec == Codec::Raw {
            return Ok(self.src.shared(s.offset, s.raw_length as usize));
        }
        self.section_bytes(i)?;
        let whole = Arc::clone(self.whole[i].get().expect("decoded just now"));
        let end = whole.len();
        let owner: Arc<dyn AsRef<[u8]> + Send + Sync> = Arc::new(whole);
        Ok(crate::source::Shared::new(owner, 0, end))
    }

    /// Section i read a frame at a time ([`Container::lazy`]): a framed section of a source that
    /// holds it in place, not decoded whole already; one per section, so every reader of it
    /// shares the frames decoded.
    fn section_lazy(&self, i: usize) -> Result<Option<Lazy>, Error> {
        let s = &self.dir.sections[i];
        if s.codec == Codec::Raw || !self.src.in_place() || self.whole[i].get().is_some() {
            return Ok(None);
        }
        if let Some(made) = self.lazy[i].get() {
            return Ok(made.clone());
        }
        let decoders = Arc::clone(self.decoders()?);
        let start = s.frames.iter().map(|f| f.offset).min().unwrap_or(0);
        let end = s
            .frames
            .iter()
            .map(|f| f.offset + u64::from(f.length))
            .max()
            .unwrap_or(0);
        let made = self.src.shared(start, (end - start) as usize).and_then(|stored| {
            Lazy::new(
                s,
                stored,
                start,
                self.options.verify_frames,
                decoders,
                Arc::clone(&self.stats),
            )
        });
        Ok(self.lazy[i].get_or_init(|| made).clone())
    }

    /// The section called `name`, whole, as [`Pw::section_bytes`].
    pub fn bytes_of(&self, name: &str) -> Result<Cow<'_, [u8]>, Error> {
        self.section_bytes(self.index(name)?)
    }

    fn frame(&self, i: usize, k: usize) -> Result<Arc<[u8]>, Error> {
        let key = (i as u32, k as u32);
        if let Some(hit) = self.cache.lock().unwrap_or_else(|e| e.into_inner()).get(key) {
            return Ok(hit);
        }
        let data: Arc<[u8]> = self.decode_frame(i, k)?.into();
        let f = &self.dir.sections[i].frames[k];
        self.src.release(&[(f.offset, f.length as usize)]);
        self.cache
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .put(key, Arc::clone(&data));
        Ok(data)
    }

    /// The source byte ranges that reading raw bytes `start..end` of section i needs and that
    /// are not held yet.
    fn missing(&self, i: usize, start: u64, end: u64, out: &mut Vec<(u64, usize)>) {
        let s = &self.dir.sections[i];
        if end <= start {
            return;
        }
        if s.codec == Codec::Raw {
            out.push((s.offset + start, (end - start) as usize));
            return;
        }
        if self.whole[i].get().is_some() {
            return;
        }
        let cache = self.cache.lock().unwrap_or_else(|e| e.into_inner());
        for k in s.frames_for(start, end) {
            if !cache.frames.contains_key(&(i as u32, k as u32)) {
                let f = &s.frames[k];
                out.push((f.offset, f.length as usize));
            }
        }
    }

    /// Fetch together what reading these `(section, start, end)` raw byte ranges needs: one
    /// request per contiguous run of the file on a ranged source.
    pub fn prefetch(&self, wants: &[(&str, u64, u64)]) -> Result<(), Error> {
        let mut ranges = Vec::new();
        for &(name, start, end) in wants {
            self.missing(self.index(name)?, start, end, &mut ranges);
        }
        ranges.sort_unstable();
        self.src.prefetch(&ranges)?;
        Ok(())
    }

    /// Raw bytes `start..end` of section `name`, fetching and decoding only the frames they lie
    /// in (kept in the frame cache).
    pub fn read(&self, name: &str, start: u64, end: u64) -> Result<Cow<'_, [u8]>, Error> {
        let i = self.index(name)?;
        let s = &self.dir.sections[i];
        if end < start || end > s.raw_length {
            return Err(Error::Format(format!(
                "{name}: bytes {start}..{end} of {}",
                s.raw_length
            )));
        }
        if s.codec == Codec::Raw {
            return Ok(self.src.bytes(s.offset + start, (end - start) as usize)?);
        }
        if let Some(b) = self.whole[i].get() {
            return Ok(Cow::Borrowed(&b[start as usize..end as usize]));
        }
        let frames = s.frames_for(start, end);
        let fb = u64::from(s.frame_bytes);
        let mut out = Vec::with_capacity((end - start) as usize);
        for k in frames {
            let data = self.frame(i, k)?;
            let base = k as u64 * fb;
            let a = start.max(base) - base;
            let b = end.min(base + data.len() as u64) - base;
            out.extend_from_slice(&data[a as usize..b as usize]);
        }
        Ok(Cow::Owned(out))
    }

    /// Elements `start..end` (rows, for 2-D sections) of an array section.
    pub fn read_rows<T: crate::array::Element>(
        &self,
        name: &str,
        start: u64,
        end: u64,
    ) -> Result<Vec<T>, Error> {
        let s = self
            .section(name)
            .ok_or_else(|| Error::Format(format!("{name}: missing")))?;
        if s.ty != SectionType::Array(T::DTYPE) {
            return Err(Error::Format(format!(
                "{name}: {:?}, expected {:?}",
                s.ty,
                T::DTYPE
            )));
        }
        let row = s.row_bytes();
        let bytes = self.read(name, start * row, end * row)?;
        Ok(bytes.chunks_exact(T::DTYPE.size()).map(T::from_le).collect())
    }

    /// Where each of `layer`'s strings starts in its `strings` section, then the section's end.
    fn starts(&self, layer: &str) -> Result<&[i64], Error> {
        let cell = self
            .starts
            .get(layer)
            .ok_or_else(|| Error::NotFound(format!("no layer {layer:?}")))?;
        if let Some(s) = cell.get() {
            return Ok(s);
        }
        let blob = self.bytes_of(&format!("{layer}/strings"))?;
        if blob.first() != Some(&0) || blob.last() != Some(&0) {
            return Err(Error::Format(format!(
                "{layer}/strings: must start and end with a NUL byte"
            )));
        }
        let mut starts = Vec::with_capacity(blob.len() / 8);
        starts.push(0i64);
        for (at, &b) in blob.iter().enumerate() {
            if b == 0 {
                starts.push(at as i64 + 1);
            }
        }
        let _ = cell.set(starts);
        Ok(cell.get().expect("just set"))
    }

    /// A str column as string-table indexes (i4), from its stored byte offsets.
    fn translated(&self, i: usize, layer: &str) -> Result<Cow<'_, [u8]>, Error> {
        if let Some(t) = self.translated[i].get() {
            return Ok(Cow::Borrowed(t));
        }
        let s = &self.dir.sections[i];
        if s.ty != SectionType::Array(Dtype::U4) {
            return Err(Error::Format(format!("{}: a string column must be u4", s.name)));
        }
        let starts = self.starts(layer)?;
        let strings = &starts[..starts.len() - 1];
        let raw = self.section_bytes(i)?;
        let mut out = Vec::with_capacity(raw.len());
        for c in raw.chunks_exact(4) {
            let offset = i64::from(u32::from_le_bytes(c.try_into().expect("4 bytes")));
            let k = strings
                .binary_search(&offset)
                .map_err(|_| Error::Format(format!("{}: offset {offset} is not a string's start", s.name)))?;
            out.extend_from_slice(&(k as i32).to_le_bytes());
        }
        let _ = self.translated[i].set(out.into_boxed_slice());
        Ok(Cow::Borrowed(self.translated[i].get().expect("just set")))
    }

    /// The string at byte `offset` of `layer`'s strings, read by range (up to its NUL).
    pub fn string_at(&self, layer: &str, offset: u64) -> Result<String, Error> {
        let name = format!("{layer}/strings");
        let len = self
            .section(&name)
            .ok_or_else(|| Error::Format(format!("{name}: missing")))?
            .raw_length;
        let mut out = Vec::new();
        let mut at = offset;
        let mut step = 64u64;
        while at < len {
            let end = (at + step).min(len);
            let chunk = self.read(&name, at, end)?;
            if let Some(nul) = chunk.iter().position(|&b| b == 0) {
                out.extend_from_slice(&chunk[..nul]);
                return String::from_utf8(out)
                    .map_err(|_| Error::Format(format!("{name}: string at {offset} is not UTF-8")));
            }
            out.extend_from_slice(&chunk);
            at = end;
            step *= 4;
        }
        Err(Error::Format(format!("{name}: string at {offset} has no NUL")))
    }

    /// Hash every section's raw bytes (and every frame's stored bytes) against the directory;
    /// the error names the first that fails.
    pub fn verify_sections(&self) -> Result<(), Error> {
        for (i, s) in self.dir.sections.iter().enumerate() {
            let mut digest = Sha256::new();
            if s.codec == Codec::Raw {
                let mut at = 0u64;
                while at < s.raw_length {
                    let n = (s.raw_length - at).min(1 << 20) as usize;
                    digest.update(&*self.src.bytes(s.offset + at, n)?);
                    at += n as u64;
                }
            } else {
                for (k, f) in s.frames.iter().enumerate() {
                    let stored = self.src.bytes(f.offset, f.length as usize)?;
                    if Sha256::digest(&stored)[..f.hash.len()] != f.hash[..] {
                        return Err(Error::Integrity(format!(
                            "{}: frame {k}: sha256 mismatch (corrupt or modified)",
                            s.name
                        )));
                    }
                    drop(stored);
                    digest.update(&self.decode_frame(i, k)?);
                }
            }
            if digest.finalize()[..] != s.sha256[..] {
                return Err(Error::Integrity(format!(
                    "{}: sha256 mismatch (corrupt or modified)",
                    s.name
                )));
            }
        }
        Ok(())
    }

    /// Write the pack's **inflated** form to `out`: every section raw and 64-byte aligned, in
    /// the same order with the same hashes, the header's inflated flag set, and, when given, the
    /// published file's SHA-256 (hex) in a section [`INFLATED_FROM`]. Returns the bytes written.
    pub fn inflate(
        &self,
        published_sha256: Option<&str>,
        out: &mut dyn std::io::Write,
    ) -> Result<u64, Error> {
        self.inflate_with(published_sha256, Vec::new(), out)
    }

    /// [`Pw::inflate`], adding `extra` sections after the pack's own (raw, each hashed): the
    /// prebuilt indexes an installer computes for a pack that lacks them
    /// ([`crate::prebuilt::Which::MISSING`]). A name the pack has already is an error.
    pub fn inflate_with(
        &self,
        published_sha256: Option<&str>,
        extra: Vec<crate::prebuilt::Section>,
        out: &mut dyn std::io::Write,
    ) -> Result<u64, Error> {
        if let Some(e) = extra
            .iter()
            .find(|e| self.by_name.contains_key(&e.name) || e.name == INFLATED_FROM)
        {
            return Err(Error::Format(format!(
                "inflate: the pack has a section {:?} already",
                e.name
            )));
        }
        let mut sections: Vec<Section> = self
            .dir
            .sections
            .iter()
            .filter(|s| s.name != INFLATED_FROM)
            .map(|s| Section {
                codec: Codec::Raw,
                dict: 0,
                stored_length: s.raw_length,
                frame_bytes: 0,
                frames: Vec::new(),
                ..s.clone()
            })
            .collect();
        let mut added: BTreeMap<String, Vec<u8>> = BTreeMap::new();
        for e in extra {
            sections.push(Section {
                name: e.name.clone(),
                ty: SectionType::Array(e.dtype),
                codec: Codec::Raw,
                shape: e.shape,
                dict: 0,
                offset: 0,
                stored_length: e.data.len() as u64,
                raw_length: e.data.len() as u64,
                frame_bytes: 0,
                frames: Vec::new(),
                sha256: Sha256::digest(&e.data).into(),
            });
            added.insert(e.name, e.data);
        }
        let from = published_sha256.map(|h| h.as_bytes().to_vec());
        if let Some(h) = &from {
            sections.push(Section {
                name: INFLATED_FROM.into(),
                ty: SectionType::Utf8,
                codec: Codec::Raw,
                shape: vec![h.len() as u64],
                dict: 0,
                offset: 0,
                stored_length: h.len() as u64,
                raw_length: h.len() as u64,
                frame_bytes: 0,
                frames: Vec::new(),
                sha256: Sha256::digest(h).into(),
            });
        }
        let dir_len = format::encode_directory(&sections, self.dir.frame_hash_bytes).len() as u64;
        let mut at = format::align(HEADER_BYTES as u64 + dir_len);
        for s in &mut sections {
            s.offset = at;
            at = format::align(at + s.raw_length);
        }
        let dir = format::encode_directory(&sections, self.dir.frame_hash_bytes);
        let mut w = Counting { w: out, n: 0 };
        w.put(&format::encode_header(FLAG_INFLATED, &dir))?;
        w.put(&dir)?;
        for s in &sections {
            w.pad_to(s.offset)?;
            if s.name == INFLATED_FROM {
                w.put(from.as_deref().unwrap_or_default())?;
                continue;
            }
            if let Some(data) = added.get(&s.name) {
                w.put(data)?;
                continue;
            }
            let i = self.index(&s.name)?;
            let orig = &self.dir.sections[i];
            if orig.codec == Codec::Raw {
                let mut a = 0u64;
                while a < orig.raw_length {
                    let n = (orig.raw_length - a).min(1 << 20) as usize;
                    w.put(&self.src.bytes(orig.offset + a, n)?)?;
                    a += n as u64;
                }
            } else if let Some(b) = self.whole[i].get() {
                w.put(b)?;
            } else {
                for k in 0..orig.frames.len() {
                    w.put(&self.decode_frame(i, k)?)?;
                }
            }
        }
        let end = format::align(w.n);
        w.pad_to(end)?;
        Ok(w.n)
    }
}

/// A writer that counts what it writes.
struct Counting<'w> {
    w: &'w mut dyn std::io::Write,
    n: u64,
}

impl Counting<'_> {
    fn put(&mut self, b: &[u8]) -> Result<(), Error> {
        self.w
            .write_all(b)
            .map_err(|e| Error::Read(crate::ReadError::Fetch(format!("writing: {e}"))))?;
        self.n += b.len() as u64;
        Ok(())
    }

    fn pad_to(&mut self, at: u64) -> Result<(), Error> {
        let pad = at
            .checked_sub(self.n)
            .ok_or_else(|| Error::Format("inflate: layout overlaps".into()))?;
        self.put(&vec![0u8; pad as usize])
    }
}

/// Schema 2's logical name of the search index (`names/...`) is `search/...` in schema 3.
pub fn section_name(name: &str) -> Cow<'_, str> {
    match name.strip_prefix("names/") {
        Some(rest) => Cow::Owned(format!("search/{rest}")),
        None => Cow::Borrowed(name),
    }
}

impl<S: ByteSource> Container for Pw<S> {
    fn schema(&self) -> u32 {
        3
    }

    fn json(&self, name: &str) -> Result<Option<Value>, Error> {
        if name == "pack.json" {
            return Ok(Some(self.pack_json.clone()));
        }
        if name == "names/names.json" {
            return Ok(self.manifest.get("search").cloned());
        }
        let layers = &self.manifest["layers"];
        if let Some(layer) = name.strip_suffix("/layer.json") {
            return Ok(layers.get(layer).map(|meta| {
                let mut meta = meta.clone();
                if let Some(obj) = meta.as_object_mut() {
                    obj.insert("name".into(), Value::String(layer.into()));
                }
                meta
            }));
        }
        if let Some(layer) = name.strip_suffix("/grid/meta.json") {
            return Ok(layers.get(layer).and_then(|m| m.get("grid")).cloned());
        }
        Ok(None)
    }

    fn array(&self, name: &str) -> Result<Option<RawArray<'_>>, Error> {
        let Some(&i) = self.by_name.get(&*section_name(name)) else {
            return Ok(None);
        };
        let s = &self.dir.sections[i];
        let SectionType::Array(dtype) = s.ty else {
            return Err(Error::Format(format!("{name}: not an array")));
        };
        if let Some(layer) = self.str_columns.get(&i) {
            let info = ArrayInfo {
                dtype: Dtype::I4,
                shape: s.shape.clone(),
                offset: 0,
            };
            return Ok(Some((info, self.translated(i, layer)?)));
        }
        let info = ArrayInfo {
            dtype,
            shape: s.shape.clone(),
            offset: 0,
        };
        Ok(Some((info, self.section_bytes(i)?)))
    }

    fn blob(&self, name: &str) -> Result<Option<Cow<'_, [u8]>>, Error> {
        let Some(&i) = self.by_name.get(&*section_name(name)) else {
            return Ok(None);
        };
        Ok(Some(self.section_bytes(i)?))
    }

    fn framed(&self, name: &str) -> Result<bool, Error> {
        let Some(&i) = self.by_name.get(&*section_name(name)) else {
            return Ok(false);
        };
        let s = &self.dir.sections[i];
        Ok(s.codec != Codec::Raw
            && matches!(s.ty, SectionType::Array(_))
            && !self.str_columns.contains_key(&i)
            && self.whole[i].get().is_none())
    }

    fn array_frames(&self, name: &str, start: u64, end: u64) -> Result<Option<Frames>, Error> {
        if !self.framed(name)? {
            return Ok(None);
        }
        let i = self.by_name[&*section_name(name)];
        let s = &self.dir.sections[i];
        let size = s.row_bytes();
        if s.shape.len() != 1
            || end < start
            || end * size > s.raw_length
            || u64::from(s.frame_bytes) % size != 0
        {
            return Err(Error::Format(format!(
                "{name}: elements {start}..{end} of shape {:?}",
                s.shape
            )));
        }
        let ks = s.frames_for(start * size, end * size);
        let first = ks.start;
        let mut wanted = Vec::new();
        self.missing(i, start * size, end * size, &mut wanted);
        self.src.prefetch(&wanted)?;
        let frames = ks.map(|k| self.frame(i, k)).collect::<Result<_, _>>()?;
        Ok(Some(Frames {
            per: (u64::from(s.frame_bytes) / size) as usize,
            first,
            frames,
        }))
    }

    fn array_info(&self, name: &str) -> Result<Option<ArrayInfo>, Error> {
        let Some(&i) = self.by_name.get(&*section_name(name)) else {
            return Ok(None);
        };
        let s = &self.dir.sections[i];
        let SectionType::Array(dtype) = s.ty else {
            return Err(Error::Format(format!("{name}: not an array")));
        };
        let dtype = if self.str_columns.contains_key(&i) {
            Dtype::I4
        } else {
            dtype
        };
        Ok(Some(ArrayInfo {
            dtype,
            shape: s.shape.clone(),
            offset: 0,
        }))
    }

    fn section_sha256(&self, name: &str) -> Option<[u8; 32]> {
        let &i = self.by_name.get(&*section_name(name))?;
        Some(self.dir.sections[i].sha256)
    }

    fn strings(&self, layer: &str) -> Result<Option<StringTable<'_>>, Error> {
        if !self.by_name.contains_key(&format!("{layer}/strings")) {
            return Ok(None);
        }
        let blob = self.bytes_of(&format!("{layer}/strings"))?;
        let starts = self.starts(layer)?;
        Ok(Some(StringTable::terminated(blob, Cow::Borrowed(starts))))
    }

    fn in_place(&self, name: &str) -> Result<bool, Error> {
        Ok(self.by_name.get(&*section_name(name)).is_some_and(|&i| {
            let s = &self.dir.sections[i];
            s.codec == Codec::Raw && !self.str_columns.contains_key(&i) && self.src.in_place()
        }))
    }

    fn shared(&self, name: &str) -> Result<Option<crate::source::Shared>, Error> {
        match self.by_name.get(name) {
            Some(&i) => self.section_shared(i),
            None => Ok(None),
        }
    }

    fn lazy(&self, name: &str) -> Result<Option<Lazy>, Error> {
        match self.by_name.get(name) {
            Some(&i) => self.section_lazy(i),
            None => Ok(None),
        }
    }

    fn take_read_error(&self) -> Option<Error> {
        self.lazy
            .iter()
            .filter_map(|l| l.get()?.as_ref())
            .find_map(Lazy::take_error)
    }

    fn verify(&self) -> Result<(), Error> {
        self.verify_sections()
    }
}
