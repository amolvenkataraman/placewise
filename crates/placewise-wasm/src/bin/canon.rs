//! placewise-canon: the canonical corpus over a directory of packs, and its hash (#13,
//! docs/determinism.md). The same code runs natively (Linux, macOS, Windows) and as
//! wasm32-wasip1 under wasmtime; every platform must print the same hash.
//!
//! ```text
//! placewise-canon hash PACKS_DIR [--uniform N] [--out FILE] [--country-names FILE]
//! placewise-canon answer PACKS_DIR QUERIES.jsonl [--country-names FILE]   # a line per query
//! placewise-canon tiles PACKS_DIR [--zoom Z] [--write DIR]   # the Sandbox's vector tiles: sizes and times
//! ```
//!
//! PACKS_DIR holds `<name>-<version>` pack directories or `<name>-<version>.pw` files (schema 3,
//! read whole into memory); the newest of each name is read, the world pack first and the rest by
//! name (the order the Python golden corpus uses).
//! QUERIES.jsonl: `{"lat", "lon", "worldview"?: [..], "near"?: bool}` per line.

// this binary opens files: it is the caller that hands the core its bytes
#![allow(clippy::disallowed_methods)]

use std::borrow::Cow;
use std::collections::BTreeMap;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use placewise::{AnyPack, FindOptions, LookupOptions, Session};
use placewise_pack::pw::Pw;
use placewise_pack::{ByteSource, Error, PackFiles, ReadError, safe_path};
use placewise_wasm::canon;

/// A pack directory, each file read whole on first use (no memory map, so wasi runs it too).
struct FsFiles(PathBuf);

struct Bytes(Vec<u8>);

impl ByteSource for Bytes {
    fn size(&self) -> u64 {
        self.0.len() as u64
    }

    fn bytes(&self, offset: u64, len: usize) -> Result<Cow<'_, [u8]>, ReadError> {
        self.0.as_slice().bytes(offset, len)
    }
}

impl PackFiles for FsFiles {
    type File = Bytes;

    fn open(&self, path: &str) -> Result<Option<Bytes>, Error> {
        if !safe_path(path) {
            return Err(Error::Integrity(format!("{path}: path escapes the pack")));
        }
        let full = self.0.join(path);
        match std::fs::read(&full) {
            Ok(b) => Ok(Some(Bytes(b))),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(Error::Read(ReadError::Fetch(format!("{}: {e}", full.display())))),
        }
    }
}

/// `<name>-<version>` with a version starting with a digit.
fn parse(dir: &str) -> Option<(&str, &str)> {
    let at = dir
        .match_indices('-')
        .find(|(i, _)| dir[i + 1..].chars().next().is_some_and(|c| c.is_ascii_digit()))?;
    Some((&dir[..at.0], &dir[at.0 + 1..]))
}

fn pack_dirs(root: &Path) -> Result<Vec<PathBuf>, String> {
    let mut newest: BTreeMap<String, (String, PathBuf)> = BTreeMap::new();
    let entries = std::fs::read_dir(root).map_err(|e| format!("{}: {e}", root.display()))?;
    let mut names: Vec<PathBuf> = entries.filter_map(|e| e.ok().map(|e| e.path())).collect();
    names.sort();
    for path in names {
        let Some(file) = path.file_name().and_then(|n| n.to_str()).map(String::from) else {
            continue;
        };
        let dir = match file.strip_suffix(".pw") {
            Some(stem) if path.is_file() => stem.to_string(),
            _ if path.join("pack.json").is_file() => file,
            _ => continue,
        };
        if let Some((name, _)) = parse(&dir) {
            let replace = newest.get(name).is_none_or(|(d, _)| dir > *d);
            if replace {
                newest.insert(name.to_string(), (dir.clone(), path.clone()));
            }
        }
    }
    let world = newest
        .remove("world")
        .or_else(|| newest.remove("world-admin"))
        .ok_or_else(|| format!("no world pack in {}", root.display()))?;
    Ok(std::iter::once(world.1)
        .chain(newest.into_values().map(|(_, p)| p))
        .collect())
}

/// `country_names`: a JSON list of the countries layer's names per row (the Python package's).
fn open(root: &Path, country_names: Option<String>) -> Result<Session<AnyPack<FsFiles, Bytes>>, String> {
    let dirs = pack_dirs(root)?;
    let names = match country_names {
        Some(p) => {
            let text = std::fs::read_to_string(&p).map_err(|e| format!("{p}: {e}"))?;
            serde_json::from_str(&text).map_err(|e| format!("{p}: {e}"))?
        }
        None => Vec::new(),
    };
    let packs = dirs
        .into_iter()
        .map(|p| {
            if p.is_file() {
                let bytes = std::fs::read(&p).map_err(|e| format!("{}: {e}", p.display()))?;
                Pw::open(Bytes(bytes))
                    .map(AnyPack::Pw)
                    .map_err(|e| format!("{}: {e}", p.display()))
            } else {
                placewise_pack::DirContainer::open(FsFiles(p))
                    .map(AnyPack::Dir)
                    .map_err(|e| e.to_string())
            }
        })
        .collect::<Result<_, String>>()?;
    Session::open(packs, names).map_err(|e| e.to_string())
}

fn main() -> ExitCode {
    match run(std::env::args().skip(1).collect()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("placewise-canon: {e}");
            ExitCode::FAILURE
        }
    }
}

fn run(args: Vec<String>) -> Result<(), String> {
    let usage = "usage: placewise-canon hash PACKS_DIR [--uniform N] [--out FILE] | answer PACKS_DIR QUERIES (lookups, or finds and suggests); either with [--country-names FILE]";
    let (cmd, root) = match args.as_slice() {
        [c, r, ..] => (c.as_str(), PathBuf::from(r)),
        _ => return Err(usage.into()),
    };
    let flag = |name: &str| {
        args.iter()
            .position(|a| a == name)
            .and_then(|i| args.get(i + 1))
            .cloned()
    };
    let session = open(&root, flag("--country-names"))?;
    match cmd {
        "hash" => {
            let n = match flag("--uniform") {
                Some(v) => v.parse().map_err(|_| format!("--uniform {v}"))?,
                None => canon::UNIFORM,
            };
            let mut file = match flag("--out") {
                Some(p) => Some(std::io::BufWriter::new(
                    std::fs::File::create(&p).map_err(|e| format!("{p}: {e}"))?,
                )),
                None => None,
            };
            let queries = canon::queries(n, canon::SEED);
            let (lines, hash) = canon::run(&session, &queries, |line| {
                if let Some(f) = file.as_mut() {
                    let _ = writeln!(f, "{line}");
                }
            });
            if let Some(mut f) = file {
                f.flush().map_err(|e| e.to_string())?;
            }
            println!(
                "{}",
                serde_json::json!({
                    "canon": canon::FORMAT,
                    "data_version": session.data_version(),
                    "lines": lines,
                    "uniform": n,
                    "sha256": hash,
                    "target": target(),
                })
            );
            Ok(())
        }
        "answer" => {
            let path = args.get(2).ok_or(usage)?;
            let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
            let stdout = std::io::stdout();
            let mut out = std::io::BufWriter::new(stdout.lock());
            for line in text.lines().filter(|l| !l.trim().is_empty()) {
                let q: serde_json::Value = serde_json::from_str(line).map_err(|e| e.to_string())?;
                if let Some(op @ ("find" | "suggest")) = q["op"].as_str() {
                    // a search: {"op", "text", "options"} as the golden corpus asks it, limit 10
                    let mut opt = FindOptions::default().read(&q["options"]);
                    opt.prefix |= op == "suggest";
                    let text = q["text"].as_str().ok_or("a search needs text")?;
                    let r = session
                        .find(text, &opt)
                        .unwrap_or_else(|e| serde_json::json!({"error": e.to_string()}));
                    writeln!(out, "{}", serde_json::json!({"q": q, "r": r})).map_err(|e| e.to_string())?;
                    continue;
                }
                let lat = q["lat"].as_f64().ok_or("a query needs lat")?;
                let lon = q["lon"].as_f64().ok_or("a query needs lon")?;
                let mut opt = LookupOptions::default();
                if let Some(wv) = q["worldview"].as_array() {
                    opt.worldview = wv.iter().filter_map(|v| v.as_str().map(String::from)).collect();
                }
                if let Some(near) = q["near"].as_bool() {
                    opt.near = near;
                }
                let r = match session.lookup(&[lat], &[lon], &opt) {
                    Ok(mut v) => v.remove(0),
                    Err(e) => serde_json::json!({"error": e.to_string()}),
                };
                let line = canon::lookup_line(lat, lon, &opt.worldview, opt.near, r);
                writeln!(out, "{line}").map_err(|e| e.to_string())?;
            }
            out.flush().map_err(|e| e.to_string())
        }
        "tiles" => {
            // every tile of one zoom over the whole world (zoom 0 to 3), or 64 tiles around
            // central Europe above: bytes and milliseconds per tile, geometry and labels apart
            let z: u8 = flag("--zoom")
                .map_or(Ok(2), |v| v.parse())
                .map_err(|_| "--zoom")?;
            let state = placewise_wasm::tiles::TileState::default();
            let started = std::time::Instant::now();
            let layers = state.catalog(&session, true)?;
            let catalog_ms = started.elapsed().as_secs_f64() * 1e3;
            let n = 1u32 << z;
            let (xs, ys) = if z <= 3 {
                (0..n, 0..n)
            } else {
                let (cx, cy) = (n * 140 / 256, n * 88 / 256);
                (
                    cx.saturating_sub(4)..(cx + 4).min(n),
                    cy.saturating_sub(4)..(cy + 4).min(n),
                )
            };
            let mut rows = Vec::new();
            for (what, geometry, labels) in [("geometry", true, false), ("labels", false, true)] {
                let opt = placewise_wasm::tiles::TileOptions {
                    geometry,
                    labels,
                    ..Default::default()
                };
                let (mut bytes, mut ms, mut worst, mut count) = (0usize, 0.0f64, 0.0f64, 0);
                for x in xs.clone() {
                    for y in ys.clone() {
                        let t = std::time::Instant::now();
                        let tile = state.tile(&session, z, x, y, &opt)?;
                        bytes += tile.len();
                        if let Some(dir) = flag("--write") {
                            let p = format!("{dir}/{what}-{z}-{x}-{y}.pbf");
                            std::fs::write(&p, &tile).map_err(|e| format!("{p}: {e}"))?;
                        }
                        let took = t.elapsed().as_secs_f64() * 1e3;
                        ms += took;
                        worst = worst.max(took);
                        count += 1;
                    }
                }
                rows.push(serde_json::json!({"what": what, "tiles": count, "bytes": bytes,
                    "ms_total": ms.round(), "ms_mean": (ms / f64::from(count)).round(), "ms_max": worst.round()}));
            }
            println!(
                "{}",
                serde_json::json!({"zoom": z, "layers": layers.as_array().map(|l| l.iter().map(|d| format!("{} z{}/{}", d["key"].as_str().unwrap_or(""), d["minzoom"], d["label_minzoom"])).collect::<Vec<_>>()),
                    "catalog_ms": catalog_ms.round(), "runs": rows})
            );
            Ok(())
        }
        _ => Err(usage.into()),
    }
}

/// The platform answering: "x86_64-linux", "aarch64-macos", "wasm32-wasip1".
fn target() -> String {
    if cfg!(target_os = "wasi") {
        return format!("{}-wasip1", std::env::consts::ARCH);
    }
    format!("{}-{}", std::env::consts::ARCH, std::env::consts::OS)
}
