//! The wasm-bindgen bindings (wasm32-unknown-unknown): what the `placewise` npm package
//! (`web/core`) wraps. Answers cross as JSON text, which the wrapper parses.
//!
//! A schema-2 pack is added either as bytes (every file of its directory, by path) or as ranged
//! reads: its `pack.json` and a synchronous callback `read(path, offset, length) -> Uint8Array`
//! (in a browser, synchronous XMLHttpRequest Range requests; in Node, file reads). See [`Ranged`].
//!
//! A schema-3 pack (one `.pw` file, docs/pack-format.md) is added as its bytes, or as its size
//! and a callback `read(offset, length) -> Uint8Array`: opening it reads its head (one request
//! of `head_bytes`, which the index gives), and a lookup then fetches only the frames it needs,
//! each checked against the directory's hashes.

use std::borrow::Cow;
use std::collections::BTreeMap;
use std::sync::Arc;

use js_sys::{Function, Uint8Array};
use placewise_pack::pw::{Options as PwOptions, Pw};
use placewise_pack::{ByteSource, Error, PackFiles, RangeFetch, RangeSource, ReadError, safe_path};
use wasm_bindgen::prelude::*;

use placewise::{AnyPack, EntityOptions, FindOptions, LookupOptions, Session};

/// One file read through the JavaScript callback.
pub struct JsFetch {
    read: Function,
    path: String,
    size: u64,
}

impl RangeFetch for JsFetch {
    fn size(&self) -> u64 {
        self.size
    }

    fn fetch(&self, offset: u64, len: usize) -> Result<Vec<u8>, String> {
        let got = self
            .read
            .call3(
                &JsValue::NULL,
                &JsValue::from_str(&self.path),
                &JsValue::from_f64(offset as f64),
                &JsValue::from_f64(len as f64),
            )
            .map_err(|e| format!("{}: {}", self.path, describe(&e)))?;
        let bytes: Uint8Array = got
            .dyn_into()
            .map_err(|_| format!("{}: read() must return a Uint8Array", self.path))?;
        Ok(bytes.to_vec())
    }
}

fn describe(e: &JsValue) -> String {
    e.as_string()
        .or_else(|| e.dyn_ref::<js_sys::Error>().map(|x| String::from(x.message())))
        .unwrap_or_else(|| format!("{e:?}"))
}

/// A file read in ranges: small reads (an array's header) in 16 KiB blocks, and the whole file,
/// fetched once and kept, from the first read of 64 KiB or more. Schema 2's reader takes every
/// array whole and again on each use, which a block cache would copy each time; whole files are
/// borrowed instead.
pub struct Ranged {
    file: JsFetch,
    blocks: RangeSource<JsFetch>,
    whole: std::sync::OnceLock<Box<[u8]>>,
}

impl Ranged {
    /// Reads this long or longer fetch the whole file.
    const WHOLE: usize = 64 * 1024;

    fn new(fetch: JsFetch) -> Self {
        Self {
            file: JsFetch {
                read: fetch.read.clone(),
                path: fetch.path.clone(),
                size: fetch.size,
            },
            blocks: RangeSource::new(fetch),
            whole: std::sync::OnceLock::new(),
        }
    }

    fn whole(&self) -> Result<&[u8], ReadError> {
        if let Some(w) = self.whole.get() {
            return Ok(w);
        }
        let size =
            usize::try_from(self.blocks.size()).map_err(|_| ReadError::Fetch("file too large".into()))?;
        let all = self.file.fetch(0, size).map_err(ReadError::Fetch)?;
        if all.len() != size {
            return Err(ReadError::Fetch(format!("{}: short read", self.file.path)));
        }
        let all = all.into_boxed_slice();
        Ok(self.whole.get_or_init(|| all))
    }
}

/// A file of a pack: held in memory, or read in ranges.
pub enum JsFile {
    Mem(Arc<[u8]>),
    Range(Box<Ranged>),
}

impl ByteSource for JsFile {
    fn size(&self) -> u64 {
        match self {
            Self::Mem(b) => b.size(),
            Self::Range(r) => r.blocks.size(),
        }
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        match self {
            Self::Mem(b) => (**b).bytes(offset, len),
            Self::Range(r) => {
                if r.whole.get().is_some() || len >= Ranged::WHOLE || r.blocks.size() <= Ranged::WHOLE as u64
                {
                    r.whole()?.bytes(offset, len)
                } else {
                    r.blocks.bytes(offset, len)
                }
            }
        }
    }
}

/// One pack's files.
pub enum JsFiles {
    Mem(BTreeMap<String, Arc<[u8]>>),
    Range {
        pack_json: Arc<[u8]>,
        sizes: BTreeMap<String, u64>,
        read: Function,
    },
}

impl PackFiles for JsFiles {
    type File = JsFile;

    fn open(&self, path: &str) -> Result<Option<JsFile>, Error> {
        if !safe_path(path) {
            return Err(Error::Integrity(format!("{path}: path escapes the pack")));
        }
        Ok(match self {
            Self::Mem(files) => files.get(path).cloned().map(JsFile::Mem),
            Self::Range {
                pack_json,
                sizes,
                read,
            } => {
                if path == "pack.json" {
                    return Ok(Some(JsFile::Mem(pack_json.clone())));
                }
                sizes.get(path).map(|&size| {
                    JsFile::Range(Box::new(Ranged::new(JsFetch {
                        read: read.clone(),
                        path: path.to_string(),
                        size,
                    })))
                })
            }
        })
    }
}

/// A schema-3 file's bytes read through the JavaScript callback `read(offset, length)`.
pub struct JsPwFetch {
    read: Function,
    size: u64,
}

impl RangeFetch for JsPwFetch {
    fn size(&self) -> u64 {
        self.size
    }

    fn fetch(&self, offset: u64, len: usize) -> Result<Vec<u8>, String> {
        let got = self
            .read
            .call2(
                &JsValue::NULL,
                &JsValue::from_f64(offset as f64),
                &JsValue::from_f64(len as f64),
            )
            .map_err(|e| describe(&e))?;
        let bytes: Uint8Array = got
            .dyn_into()
            .map_err(|_| "read() must return a Uint8Array".to_string())?;
        Ok(bytes.to_vec())
    }
}

/// A schema-3 file: held in memory, or read in ranges.
pub enum PwBytes {
    Mem(Vec<u8>),
    Range(RangeSource<JsPwFetch>),
}

impl ByteSource for PwBytes {
    fn size(&self) -> u64 {
        match self {
            Self::Mem(b) => b.size(),
            Self::Range(r) => r.size(),
        }
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        match self {
            Self::Mem(b) => b.bytes(offset, len),
            Self::Range(r) => r.bytes(offset, len),
        }
    }

    fn prefetch(&self, ranges: &[(u64, usize)]) -> Result<(), ReadError> {
        match self {
            Self::Mem(_) => Ok(()),
            Self::Range(r) => r.prefetch(ranges),
        }
    }
}

/// A pack as the browser hands it over.
pub type JsPack = AnyPack<JsFiles, PwBytes>;

/// The packs an engine will read, added in order (the world pack first).
#[wasm_bindgen]
#[derive(Default)]
pub struct PackSet {
    packs: Vec<JsPack>,
}

#[wasm_bindgen]
impl PackSet {
    #[wasm_bindgen(constructor)]
    pub fn new() -> Self {
        Self::default()
    }

    /// Add a pack held in memory: `paths[i]`'s bytes are `files[i]` (`pack.json` among them).
    #[wasm_bindgen(js_name = addBytes)]
    pub fn add_bytes(&mut self, paths: Vec<String>, files: Vec<Uint8Array>) -> Result<(), JsError> {
        if paths.len() != files.len() {
            return Err(JsError::new("one byte array per path"));
        }
        let map = paths
            .into_iter()
            .zip(files)
            .map(|(p, f)| (p, Arc::from(f.to_vec())))
            .collect();
        self.packs.push(JsPack::Dir(
            placewise_pack::DirContainer::open(JsFiles::Mem(map))
                .map_err(|e| JsError::new(&e.to_string()))?,
        ));
        Ok(())
    }

    /// Add a schema-3 pack held in memory: the `.pw` file's bytes.
    #[wasm_bindgen(js_name = addPwBytes)]
    pub fn add_pw_bytes(&mut self, bytes: Uint8Array) -> Result<(), JsError> {
        let pw = Pw::open(PwBytes::Mem(bytes.to_vec())).map_err(|e| JsError::new(&e.to_string()))?;
        self.packs.push(JsPack::Pw(pw));
        Ok(())
    }

    /// Add a schema-3 pack read in ranges: the file's `size`, `read(offset, length)`, which
    /// returns exactly those bytes as a Uint8Array, and `head_bytes` from the index (0: unknown,
    /// read 64 KiB first). Every frame read is checked against the pack's directory, and decoded
    /// frames are kept up to `frame_cache_bytes` (0: 32 MiB).
    #[wasm_bindgen(js_name = addPwRanged)]
    pub fn add_pw_ranged(
        &mut self,
        size: f64,
        read: Function,
        head_bytes: f64,
        frame_cache_bytes: f64,
    ) -> Result<(), JsError> {
        let src = RangeSource::new(JsPwFetch {
            read,
            size: size as u64,
        });
        let options = PwOptions {
            verify_frames: true,
            head_bytes: (head_bytes > 0.0).then_some(head_bytes as u64),
            frame_cache_bytes: if frame_cache_bytes > 0.0 {
                frame_cache_bytes as usize
            } else {
                placewise_pack::pw::DEFAULT_FRAME_CACHE
            },
        };
        let pw = Pw::open_with(PwBytes::Range(src), options).map_err(|e| JsError::new(&e.to_string()))?;
        self.packs.push(JsPack::Pw(pw));
        Ok(())
    }

    /// Add a pack read in ranges: its `pack.json` bytes, and `read(path, offset, length)`, which
    /// returns exactly those bytes of the file at `path` (relative to the pack) as a Uint8Array.
    #[wasm_bindgen(js_name = addRanged)]
    pub fn add_ranged(&mut self, pack_json: Uint8Array, read: Function) -> Result<(), JsError> {
        let bytes = pack_json.to_vec();
        let parsed: serde_json::Value =
            serde_json::from_slice(&bytes).map_err(|e| JsError::new(&format!("pack.json: {e}")))?;
        let sizes = parsed["files"]
            .as_object()
            .ok_or_else(|| JsError::new("pack.json: missing 'files'"))?
            .iter()
            .filter_map(|(k, v)| v["size"].as_u64().map(|s| (k.clone(), s)))
            .collect();
        let files = JsFiles::Range {
            pack_json: Arc::from(bytes),
            sizes,
            read,
        };
        self.packs.push(JsPack::Dir(
            placewise_pack::DirContainer::open(files).map_err(|e| JsError::new(&e.to_string()))?,
        ));
        Ok(())
    }

    /// Open the engine over the packs added; `country_names`: the countries layer's names per
    /// row (empty: the layer's own).
    pub fn open(self, country_names: Vec<String>) -> Result<Engine, JsError> {
        let session = Session::open(self.packs, country_names).map_err(|e| JsError::new(&e.to_string()))?;
        Ok(Engine {
            session,
            tiles: crate::tiles::TileState::default(),
        })
    }
}

/// Lookups and searches over a [`PackSet`].
#[wasm_bindgen]
pub struct Engine {
    session: Session<JsPack>,
    tiles: crate::tiles::TileState,
}

/// [`Engine::lookup`]'s options JSON.
fn lookup_options(json: &str) -> Result<LookupOptions, JsError> {
    options(
        json,
        |v, o: &mut LookupOptions| {
            if let Some(wv) = v["worldview"].as_array() {
                o.worldview = wv.iter().filter_map(|x| x.as_str().map(String::from)).collect();
            }
            if let Some(a) = v["altitude_m"].as_f64() {
                o.altitude_m = Some(vec![a]);
            } else if let Some(a) = v["altitude_m"].as_array() {
                o.altitude_m = Some(a.iter().map(|x| x.as_f64().unwrap_or(f64::NAN)).collect());
            }
            if let Some(n) = v["near"].as_bool() {
                o.near = n;
            }
            if let Some(l) = v["languages"].as_array() {
                o.languages = l.iter().filter_map(|x| x.as_str().map(String::from)).collect();
            }
            if let Some(r) = v["regions"].as_object() {
                o.regions = r
                    .iter()
                    .map(|(k, l)| {
                        let tags = l.as_array().into_iter().flatten();
                        (
                            k.clone(),
                            tags.filter_map(|x| x.as_str().map(String::from)).collect(),
                        )
                    })
                    .collect();
            }
        },
        LookupOptions::default(),
    )
}

fn options<T>(json: &str, read: impl FnOnce(&serde_json::Value, &mut T), mut base: T) -> Result<T, JsError> {
    if json.is_empty() {
        return Ok(base);
    }
    let v: serde_json::Value =
        serde_json::from_str(json).map_err(|e| JsError::new(&format!("options: {e}")))?;
    read(&v, &mut base);
    Ok(base)
}

/// How a search's Entities are made, from its options' JSON: `{"worldview": [..], "languages":
/// [..], "regions": {region: [..]}, "geometry": bool}` (or "").
fn entity_options(json: &str) -> Result<EntityOptions, JsError> {
    self::options(
        json,
        |v, o: &mut EntityOptions| {
            if let Some(wv) = v["worldview"].as_array() {
                o.worldview = wv.iter().filter_map(|x| x.as_str().map(String::from)).collect();
            }
            if let Some(l) = v["languages"].as_array() {
                o.languages = l.iter().filter_map(|x| x.as_str().map(String::from)).collect();
            }
            if let Some(r) = v["regions"].as_object() {
                o.regions = r
                    .iter()
                    .map(|(k, l)| {
                        let tags = l.as_array().into_iter().flatten();
                        (
                            k.clone(),
                            tags.filter_map(|x| x.as_str().map(String::from)).collect(),
                        )
                    })
                    .collect();
            }
            if let Some(g) = v["geometry"].as_bool() {
                o.geometry = g;
            }
        },
        EntityOptions::default(),
    )
}

#[wasm_bindgen]
impl Engine {
    /// An engine over the packs named in `order`, kept from this one or given in `added`. Kept packs
    /// aren't opened or read again; the caller frees this engine.
    #[wasm_bindgen(js_name = withPacks)]
    pub fn with_packs(
        &self,
        added: PackSet,
        order: Vec<String>,
        country_names: Vec<String>,
    ) -> Result<Engine, JsError> {
        let session = self
            .session
            .with_packs(added.packs, &order, country_names)
            .map_err(|e| JsError::new(&e.to_string()))?;
        Ok(Engine {
            session,
            tiles: crate::tiles::TileState::default(),
        })
    }

    /// The packs, as JSON: `[{"name", "version", "layers"}]`.
    pub fn packs(&self) -> String {
        self.session.packs().to_string()
    }

    /// "world-2026.11.1+usa-2026.11.1".
    #[wasm_bindgen(js_name = dataVersion)]
    pub fn data_version(&self) -> String {
        self.session.data_version()
    }

    /// The Result of each point, as a JSON array. `options`: JSON `{"worldview": [..], "near":
    /// bool, "altitude_m": metres (one, or one per point, null: unknown), "languages": [..], "regions": {region: [..]}}` (or ""). `languages` and `regions`
    /// say how places are named (#14; default `local`); the engine resolves them.
    pub fn lookup(&self, lat: Vec<f64>, lon: Vec<f64>, options: &str) -> Result<String, JsError> {
        let opt = lookup_options(options)?;
        let found = self
            .session
            .lookup(&lat, &lon, &opt)
            .map_err(|e| JsError::new(&e.to_string()))?;
        Ok(serde_json::Value::Array(found).to_string())
    }

    /// The answer of each area as a JSON array of `{"result", "straddles", "distances", "at"}`
    /// (docs/area-lookup.md). `areas`: a JSON array, each `[south, west, north, east]` or a GeoJSON
    /// Polygon or MultiPolygon (geometry or Feature); `options` as [`Engine::lookup`]'s.
    #[wasm_bindgen(js_name = lookupArea)]
    pub fn lookup_area(&self, areas: &str, options: &str) -> Result<String, JsError> {
        let opt = lookup_options(options)?;
        let list: serde_json::Value =
            serde_json::from_str(areas).map_err(|e| JsError::new(&format!("areas: {e}")))?;
        let areas = list
            .as_array()
            .ok_or_else(|| JsError::new("areas: a JSON array"))?
            .iter()
            .enumerate()
            .map(|(i, a)| placewise::area_of_json(a).map_err(|e| JsError::new(&format!("area {i}: {e}"))))
            .collect::<Result<Vec<_>, _>>()?;
        let found = self
            .session
            .lookup_area(&areas, &opt)
            .map_err(|e| JsError::new(&e.to_string()))?;
        Ok(serde_json::Value::Array(found).to_string())
    }

    /// Places `text` names, best first, as a JSON array of `Entity.to_dict()`. `options`: JSON `{"limit", "prefix",
    /// "countries": [..], "near": [lat, lon], "strict", "admin1" (or "state"): [..], "kinds":
    /// [..], "radius_km", "bbox": [s, w, n, e], "within", "languages": [..]}` (or ""); a lone
    /// string stands for a list of one; `languages` also rank the names (docs/search.md); and how
    /// the Entities are made: `{"worldview", "regions", "geometry"}`.
    pub fn find(&self, text: &str, options: &str) -> Result<String, JsError> {
        let opt = self::options(
            options,
            |v, o: &mut FindOptions| *o = std::mem::take(o).read(v),
            FindOptions::default(),
        )?;
        let how = entity_options(options)?;
        let found = self
            .session
            .find_entities(text, &opt, &how)
            .map_err(|e| JsError::new(&e.to_string()))?;
        Ok(found.to_string())
    }

    /// The canonical corpus (#13, docs/determinism.md) with `uniform` uniform points, answered
    /// here: JSON `{"canon", "data_version", "lines", "uniform", "sha256", "target"}`, as
    /// `placewise-canon hash` prints it on every other platform.
    pub fn canon(&self, uniform: usize) -> String {
        let queries = crate::canon::queries(uniform, crate::canon::SEED);
        let (lines, hash) = crate::canon::run(&self.session, &queries, |_| {});
        serde_json::json!({
            "canon": crate::canon::FORMAT,
            "data_version": self.session.data_version(),
            "lines": lines,
            "uniform": uniform,
            "sha256": hash,
            "target": "wasm32-unknown-unknown",
        })
        .to_string()
    }

    /// The layers the vector tiles draw, as JSON (`crate::tiles::TileState::catalog`);
    /// `zooms`: work out every layer's first zooms now (else only those tiles have needed).
    #[wasm_bindgen(js_name = tileLayers)]
    pub fn tile_layers(&self, zooms: bool) -> Result<String, JsError> {
        let found = self
            .tiles
            .catalog(&self.session, zooms)
            .map_err(|e| JsError::new(&e.to_string()))?;
        Ok(found.to_string())
    }

    /// Vector tile z/x/y (Mapbox Vector Tile bytes) of the packs' layers. `options`: JSON
    /// `{"geometry": bool, "labels": bool, "pack": name, "layers": [key..], "worldview": [..],
    /// "languages": [..], "regions": {..}}` (or "": geometry of every layer).
    pub fn tile(&self, z: u8, x: u32, y: u32, options: &str) -> Result<Vec<u8>, JsError> {
        let opt = self::options(
            options,
            |v, o: &mut crate::tiles::TileOptions| {
                let strings = |v: &serde_json::Value| -> Vec<String> {
                    v.as_array()
                        .into_iter()
                        .flatten()
                        .filter_map(|x| x.as_str().map(String::from))
                        .collect()
                };
                if let Some(g) = v["geometry"].as_bool() {
                    o.geometry = g;
                }
                if let Some(l) = v["labels"].as_bool() {
                    o.labels = l;
                }
                if let Some(p) = v["pack"].as_str() {
                    o.pack = Some(p.to_string());
                }
                if v["layers"].is_array() {
                    o.layers = Some(strings(&v["layers"]).into_iter().collect());
                }
                o.worldview = strings(&v["worldview"]);
                o.languages = strings(&v["languages"]);
                if let Some(r) = v["regions"].as_object() {
                    o.regions = r.iter().map(|(k, l)| (k.clone(), strings(l))).collect();
                }
            },
            crate::tiles::TileOptions {
                geometry: true,
                ..Default::default()
            },
        )?;
        self.tiles
            .tile(&self.session, z, x, y, &opt)
            .map_err(|e| JsError::new(&e.to_string()))
    }

    /// Every name of row `row` of layer `key` with its language, kind and source, as JSON
    /// (`crate::tiles::place_names`); `languages`: JSON array (or "").
    pub fn names(&self, key: &str, row: usize, languages: &str) -> Result<String, JsError> {
        let langs: Vec<String> = if languages.is_empty() {
            Vec::new()
        } else {
            serde_json::from_str(languages).map_err(|e| JsError::new(&format!("languages: {e}")))?
        };
        crate::tiles::place_names(&self.session, key, row, &langs)
            .map(|v| v.to_string())
            .map_err(|e| JsError::new(&e.to_string()))
    }

    /// The place with placewise id `ident`, as a JSON array of none or one `Entity.to_dict()`.
    /// `options`: `{"worldview", "languages", "regions", "geometry"}` (or "").
    pub fn get(&self, ident: &str, options: Option<String>) -> Result<String, JsError> {
        let how = entity_options(options.as_deref().unwrap_or(""))?;
        let found = self
            .session
            .get_entity(ident, &how)
            .map_err(|e| JsError::new(&e.to_string()))?;
        Ok(found.to_string())
    }

    /// Apply override rules (docs/overrides.md) from now on, after the repo layer's while it's
    /// on: `documents` JSON, one overrides document or a list of `{layer, rules, origin?}`; `geojson` JSON, {path: GeoJSON} for the
    /// GeoJSON areas the rules name ("" for none).
    #[wasm_bindgen(js_name = setOverrides)]
    pub fn set_overrides(&mut self, documents: &str, geojson: &str) -> Result<(), JsError> {
        let parse = |t: &str, what: &str| -> Result<serde_json::Value, JsError> {
            if t.is_empty() {
                return Ok(serde_json::Value::Null);
            }
            serde_json::from_str(t).map_err(|e| JsError::new(&format!("{what}: {e}")))
        };
        let docs = parse(documents, "overrides")?;
        let shapes = parse(geojson, "geojson")?;
        self.session
            .set_overrides(&docs, &shapes)
            .map_err(|e| JsError::new(&e.to_string()))
    }

    /// Start the rules with the repo layer the core embeds (the rules the Python package ships),
    /// or not; on when the engine opens.
    #[wasm_bindgen(js_name = setRepoLayer)]
    pub fn set_repo_layer(&mut self, on: bool) -> Result<(), JsError> {
        self.session
            .set_repo_layer(on)
            .map_err(|e| JsError::new(&e.to_string()))
    }

    /// Every override rule in the order it applies, as JSON `[{layer, type, origin, rule}]`.
    #[wasm_bindgen(js_name = explainOverrides)]
    pub fn explain_overrides(&self) -> String {
        self.session.explain_overrides().to_string()
    }
}

/// The pack resolver (#21, docs/pack-planning.md): the ordered packs of an index-v3.json release
/// for a caller's preferences, as JSON (a refusal as `{"error", "mixed_version"}`).
#[wasm_bindgen(js_name = resolvePacks)]
pub fn resolve_packs(index: &str, preferences: &str, installed: &str, allow_replace: bool) -> String {
    crate::resolver::resolve_packs(index, preferences, installed, allow_replace)
}
