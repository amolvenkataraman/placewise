# Code structure

Every folder has one bounded purpose; code goes where its purpose is, never where it is convenient.
If a module doesn't fit any folder's purpose below, the map is wrong: change this page first.

## The map

| Package | Purpose | Never contains |
|---|---|---|
| `geo/` | Pure maths on coordinates: distances, bearings, shapes, projections, encodings, sun | data files, I/O, packs |
| `tracks/` | The `Track` model and everything computed from tracks | file parsing (that's `io/`) |
| `io/` | File formats in and out, one module per format: tracks (`gpx/`, `fit`, `tcx`, `kml`, `nmea`, `csv_tracks`, `geojson_tracks`), polygons (`geojson`, `shapefile`) | analysis |
| `privacy/` | Location-privacy transforms and the privacy audit | file formats |
| `model/` | Shared dataclasses: results, places, geometry, settings, rules; how results show to people (`model/display/`: the text card of `str(result)`, the notebook table) | behaviour beyond validation, dict round trips and display |
| `constants/` | Fixed values: standards and physical constants, file-format codes, thresholds and defaults, and all country and region reference tables (`constants/countries/`) | functions with logic |
| `world/` | Queries over countries, subdivisions and country groups: lookups by code or name, lists by group or continent, memberships over time, country profiles | the reference data itself (that's `constants/countries/` and `datasets/`) |
| `packs/` | The pack file format: write (`writer`) and read (`reader`, the layers), over private `_geometry/` (planar geometry and the grid index, for writing), `_point_index` (nearest points) and `_names/` (the name index: read through the compiled search, written with its trigram postings); containment and distances are the compiled reader's (`placewise-pack`) | downloading |
| `store/` | Downloading, verifying and installing packs: `Store` and what it shares, its operations in `operations/` (index, install, maintenance, on demand), over the `placewise-store` crate, whose network (urllib, `net.py`), settings, modes and messages stay in Python; the pack resolver's binding in `resolve/` (preferences to the ordered pack set, docs/pack-planning.md; the work is `placewise-store`'s) | reading pack contents |
| `engine/` | Reverse geocoding, point to place: the `Geocoder` and its rules (they run in the compiled engine; `naming/` holds the naming rules' constants and the name rules the builds share, `_results/` makes the Results from its answer) | file formats, HTTP |
| `text/` | Parsing location strings (`text/parse/`) and matching what they name | file formats, HTTP |
| `search/` | Forward search, name to place, over the compiled search (`placewise-search`): the caller's context arguments, the host it reads `text/`'s tables, reverse lookup and the override rules through, Entities; the `Gazetteer` location search uses | file formats, HTTP, the reverse-lookup rules (it asks the Geocoder), matching or ranking (the crate's) |
| `overrides/` | Repo, app and local override rules: loading their files and GeoJSON areas, over the compiled engine (`placewise-engine`'s `overrides`) | settings loading |
| `config/` | Loading settings: `placewise.toml`, environment, TOML/JSON parsing | override rules |
| `sources/`, `attribution.py` | The source registry (`sources/*.json`, one file per purpose listing sources per region) and the attribution made from it | build code |
| `service/` | Network access: `service/server/` (HTTP API), `service/local.py` (cached local service), `service/client.py` (over `transport.py`), `service/sandbox/` (the Sandbox map's loopback server: its web build, pack files with HTTP Range, the API) | lookup logic |
| `cli/` | The `placewise` command, one module per command group | logic the library lacks |
| `tools/` | Developer tools run with `python -m`: the golden corpus and its diff (`tools/golden/`), which every change to the engine is held to; the same for `geo`'s maths (`tools/geodiff/`); what still blocks a release, such as a difference nobody approved (`tools/release.py`); a public Sandbox's data files (`tools/sandbox_site.py`) | anything the library itself uses |

Outside the package: `web/` is the pnpm workspace of the browser side (`web/core`, the npm package
`placewise`, docs/wasm.md; `web/sandbox`, the Sandbox, whose Vite build lands in
`service/sandbox/web/`; `web/deploy/cloudflare`, the public Sandbox's Worker and deploy scripts,
docs/deploy-cloudflare.md); `packbuild/` turns public datasets into packs (`packbuild/planner/` decides
which data goes in which pack, docs/pack-planning.md; `packbuild/sources/<region>/` loaders, one
builder per pack beside them, `packbuild/pack3/` the schema-3 converter and `index-v3.json`, release
tooling); `tests/` mirrors `src/`; `scripts/` holds the checks CI runs; `docs/` holds specs and
guides; `golden/approved-deviations.json` lists the accepted differences from the golden corpus,
each with its reason.

## Rust crates

The Rust core is a Cargo workspace in `crates/`. The Python package builds with maturin; its
compiled module is `placewise._core`.

| Crate | Purpose | Never contains |
|---|---|---|
| `placewise-pack` | The pack format, read through the `ByteSource` trait (a memory map, `&'static [u8]`, ranged reads); layers read a `Container` by logical name, one per schema (`DirContainer` over `PackFiles` for schemas 1 and 2, `pw::Pw` over any `ByteSource` for schema 3, decoding zstd frames with `ruzstd` into a bounded frame cache, with range lookups in `pw::lookup`); exact integer point-in-polygon; the maths on the sphere (`sphere`: `geocoordinates`' haversine and geodesic, bearings, arcs), distances to borders and the point index, the same bits on every platform | filesystem access, network, threads |
| `placewise-engine` | Reverse geocoding, point to place; override rules (`overrides`: rules, areas, the rule index, handlers over answers in `Result.to_dict()` form); the reference tables every client reads (`reference`: countries, subdivisions, metros, city and country aliases, kinds; `data/reference.json`, written from `constants/` by `python -m placewise.tools.reference` and checked by `tests/tools/test_reference.py`), the repo layer of override rules (`overrides::repo`: `data/repo_overrides.json`, written from `overrides/repo/` by `python -m placewise.tools.repo_layer` and checked by `tests/tools/test_repo_layer.py`) and the key they compare names by (`text`) | filesystem access, network, threads |
| `placewise-search` | Forward search, name to place: query reading, keys (one form per pack), the name indexes' exact, prefix and trigram fuzzy lookups, ranking under context, merging across packs; what a text names and where a point is come through its `Host` trait | filesystem access, network, threads, reference tables (the engine's `reference`) |
| `placewise-packwrite` | The schema-3 writer (build side only): sections laid out, framed and compressed with C zstd (level 19, trained dictionaries), row groups interleaved, the directory hashed; reached from Python as `placewise._core.write_pw` (`packbuild.pack3`) | anything a reader needs (readers never link it, so the wasm path has no C) |
| `placewise-store` | The pack store: `index.json` and `index-v3.json` parsed and validated (`Index`, with each pack's `Coverage` and its candidate URLs: the caller's mirrors, then its own, then the index's `mirrors`; `FileFetcher` reads `file://` copies, `mirror_url` turns a local directory into one), coverage resolution with `requires` (`resolve`), what auto mode fetches and which regional packs a Geocoder opens (`ondemand`), the pack resolver (`resolver`: preferences to the ordered pack set of an `index-v3.json` release, docs/pack-planning.md; Python, the CLI and npm call it), installing from a byte stream (size and SHA-256; a tar.xz unpacked safely and every file checked against `pack.json`; a schema-3 `.pw` hashed section by section through `placewise-pack` and kept compressed or inflated as the `StoragePolicy` says; atomic rename), verifying, pruning and the data directory's lock (`Store`, `DirLock`). The application implements `Fetcher` with its own networking; the crate ships none | network code (no HTTP client in its dependencies) |
| `placewise-files` | Packs on disk: a schema-1/2 directory (`DirFiles`) and a schema-3 file (`map_file`), memory-mapped | network, threads, anything about a pack's contents |
| `placewise` | The one API every binding answers through: the `Geocoder` Rust applications use (docs/rust-api.md) over the `Session` the bindings read JSON from: the engine and search over a set of packs, the options and defaults of their calls, areas, and the override rules applied to every answer | filesystem access (its `files` feature opens packs through `placewise-files`), network, threads, rules about places (the engine's and search's) |
| `placewise-world-admin` | A data release's `world-admin` pack to compile in: `PACK`, `SHA256`, its version and its sources' credits. Outside the workspace, versioned as the data (2026.12.0), and built only after `python -m packbuild.world_admin_crate fetch`: the pack is not in git | code |
| `placewise-wasm` | The browser build (docs/wasm.md): the `placewise` crate's `Session` over packs given as bytes or ranged reads; vector tiles; the wasm-bindgen bindings (wasm32-unknown-unknown only); the canonical corpus and its hash (docs/determinism.md) and the `placewise-canon` binary that computes it natively and under wasmtime | filesystem access (its binary opens the files it hands the session), network, threads |
| `placewise-py` | The PyO3 bindings, `placewise._core`: NumPy arrays in and out, borrowed without copying where the dtype allows; packs opened through `placewise-files`, or by ranges a Python callable reads (`files.rs`); the store with a Python callable as its `Fetcher` (`store.rs`, under `placewise.store`, whose fetcher is urllib) | logic the core crates lack |

The Python `Geocoder` asks the engine for a batch's columns (`Engine::results`) instead of a facade
`Session` for JSON: its frozen dataclasses are made from the columns, and Python override hooks run
on them. The rules of a lookup are the engine's either way, and how a batch is cut is the facade's
(`points.rs`); `tests/test_rust_parity.py` and `tests/search/test_rust_fixture.py` hold the two to
the same surface and answers.

**Dependencies point one way:** `pack` ← `engine` ← `search`; `files`, `store` and `packwrite`
depend on `pack` alone; `py` sits on top and may use them all; `placewise` sits on `search`, and
`wasm` on `placewise`. `tests/test_rust_rules.py` checks the manifests.

**Platform rules.** The core crates (`pack`, `engine`, `search`) build for desktops, phones
(`aarch64-linux-android`, `aarch64-apple-ios`) and the browser (`wasm32-unknown-unknown`), and must
give the same answers on each. CI builds all three targets on every push, and checks that every
platform it can run (Linux, macOS, Windows, wasm32) gives one hash over the canonical corpus
(docs/determinism.md). Each rule and its reason:

- **Bytes come through `ByteSource`, never the filesystem.** A phone app may bundle a pack in its
  binary, and a browser reads packs by HTTP range. Clippy refuses `std::fs` reads and writes in the
  core crates.
- **No required threads.** wasm has none. Parallelism may arrive as an optional Cargo feature,
  which allows `std::thread` locally. Clippy refuses `std::thread::spawn` and `scope`.
- **No C dependencies on the wasm path**, for example a pure-Rust zstd decoder (ruzstd). A C
  toolchain for every target is a cost apps shouldn't carry, and wasm has no libc.
- **Transcendentals only through the `libm` crate.** `f64::sin`, `ln`, `powf` and the rest call the
  platform's maths library or an LLVM intrinsic, and the last bit differs between glibc, Apple,
  Android and wasm. `libm` is the same Rust code everywhere. `sqrt` and the basic arithmetic
  operators are correctly rounded by IEEE 754, so they stay. Clippy's `disallowed-methods`
  (`clippy.toml`) refuses the `f64` and `f32` transcendentals, and CI proves that a deliberate
  `f64::sin` fails. CI's `bits` job checks a digest of the maths' answers to fixed inputs on
  x86_64 and aarch64, and `tests/geo/test_same_bits.py` checks the compiled module's on Linux
  and macOS: one digest everywhere.
- **No `HashMap`/`HashSet` iteration order reaches an output.** Their order is random per process.
  Sort by id or use a `BTreeMap`; ties are always broken by id. Clippy refuses their
  `iter`/`keys`/`values`/`drain`. A plain `for x in &map` isn't caught, so reviews check for it.
- **No serde_json `preserve_order` in a library crate.** Cargo unifies features, so it would change
  the JSON maps of every crate of an application that depends on placewise. Only `placewise-py`,
  `placewise-wasm` and `placewise-packwrite` turn it on, for the order answers are written in. Where
  an answer depends on a document's order (a schema-3 manifest's layers, an overrides document's
  tables), read it as `placewise_pack::Ordered`. CI checks the feature tree and tests each library
  crate alone.
- **No network code and no app-specific logic** (see "No app names" below).

`clippy.toml` at the workspace root holds these rules. `placewise-files`, `placewise-store`,
`placewise-packwrite` and `placewise-py` open files (and the writer runs threads), so each has its
own `clippy.toml` with the same rules minus the filesystem and thread ones;
`tests/test_rust_rules.py` keeps them in step.

## Rules

- **Size:** a module stays around 300 lines, 400 at most; split by responsibility, not arbitrarily.
  A package holds at most 8 modules (`__init__.py` and `__main__.py` aside); past that, group by
  subject into subpackages. Generated data modules (headed "GENERATED ... do not edit") are exempt:
  their size is the data's. `tests/test_code_structure.py` checks both; the few packages it lets
  run wider (`constants/`, `geo/`, `io/`, `model/`: their modules are public import paths; the
  `packbuild` folder: one command per pack) are listed there with the reason.
- **Public API:** users import from packages (`from placewise.io import read_gpx`,
  `placewise.geo.distance`), which re-export; modules starting with `_` are private and may move.
- **Dependencies point one way:** `constants` and `model` import nothing above them; `geo` uses only
  those; `engine` may use `packs`, `store`, `config`, `overrides`; `search` may use those, `text`
  and the reverse-lookup engine (for each result's context); nothing imports `cli`, `service` or
  `tools`.
- **Tests mirror src:** `src/placewise/store/operations/install.py` is tested in
  `tests/store/operations/test_store_install.py`. Test file names stay unique across the suite
  (pytest's default import mode needs it); shared fixtures live in a `*_kit.py` beside the tests
  that use them.
- **Country naming:** anything named after a country (folders, files, registry region keys, pack
  names) uses the lower-case ISO 3166-1 alpha-3 code: `constants/countries/usa/`, placewise-data's
  `datasets/regions/can.json`, `ind`. Alpha-3 codes are never Python keywords (alpha-2 `in` is).
  Data values keep the standard alpha-2 (`iso2`, ids like `iso:IN-KA`). A pack or registry region
  for a group of countries uses a short name from `constants.packs.MULTI_COUNTRY_REGIONS` (`eur`:
  `eur-parks`), its pack.json listing the countries (`covers`).
- **No app names:** placewise is general-purpose; features are described by what they do
  ("location search"), never by an app that uses them.
- **Data lives with its purpose:** reference tables in `constants/countries/`, the source registry
  in `sources/`, override rules in `overrides/repo/`, curated datasets we maintain ourselves
  (country groups, regions, naming rules, aliases) in the **placewise-data** repository's
  `datasets/` folder (CC BY 4.0), read by `packbuild` from a checkout beside this one
  (`../placewise-data/datasets`, or `$PACKBUILD_DATASETS`; `packbuild/datasets.py`), with any copy
  the package needs offline generated from them and committed here; never inside logic packages.
  Tests that read the real datasets skip when no checkout is present.
