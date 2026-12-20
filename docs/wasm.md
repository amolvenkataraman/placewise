# placewise in the browser: the wasm build and the `placewise` npm package

The Rust core runs in a browser or in Node (#17). Lookups and searches run on the page, against
packs handed over as bytes or read with HTTP Range requests. The same engine and search answer
for the Python package.

- `crates/placewise`: the engine (`placewise-engine`) and search (`placewise-search`) behind one
  `Session`, answering in JSON: the API every binding answers through.
- `crates/placewise-wasm`: its wasm-bindgen bindings (`js.rs`, wasm32-unknown-unknown only) and the canonical corpus (`canon.rs`,
  docs/determinism.md).
- `web/core`: the npm package `placewise`, a TypeScript wrapper over the bindings
  (`src/index.ts`). `web/core` keeps its directory name; `package.json` is the only file that
  names the package.

## Use

```ts
import { connect, fileRangeReader, openPacks, rangeReader } from "placewise";

// the packs a `placewise sandbox` serves, read with HTTP Range requests
const engine = await connect({ baseUrl: "http://127.0.0.1:8771" });
const result = await engine.lookup(48.8566, 2.3522, { worldview: ["IN", "de_facto"] });
const places = await engine.find("Toronto", { limit: 5 }); // Entity.to_dict() each
const typed = await engine.suggest("San Fr");
const place = await engine.get("iso:FR");
const area = await engine.lookupArea([45.0, -76.0, 45.1, -75.9]); // a box or polygon: area-lookup.md

// any other host: a schema-3 .pw by range (or its bytes), or a schema-2 pack's files
const url = "https://example.org/packs/world-admin-2026.11.1.pw";
const other = await openPacks([
  { pwSize, readPw: fileRangeReader(url), headBytes /* index-v3.json's head_bytes */ },
  { pw: pwBytes },
  { files: { "pack.json": bytes, "countries/col/name.npy": moreBytes /* ... */ } },
  { packJson, read: rangeReader("https://example.org/packs/world-2026.11.1/") },
]);
```

In Node, pass the module's bytes to `init` first. The package exports the module as
`placewise/placewise_wasm_bg.wasm`:

```js
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { init, openPacks } from "placewise";
await init(readFileSync(createRequire(import.meta.url).resolve("placewise/placewise_wasm_bg.wasm")));
```

**Share-alike packs are opt-in.** A `-sa` pack holds OpenStreetMap data under the ODbL 1.0
([share-alike.md](share-alike.md)). `openPacks(packs, { shareAlike: true })` and
`connect({ shareAlike: true })` opt in; without it `openPacks` refuses a `-sa` pack (an `Error`
naming the option) and `connect()` skips the ones the server lists, as the Python package's
`data.share_alike` does. `isShareAlike(name)` tells them apart.

**Changing packs.** `engine.setPacks(order, added)` answers from the packs named in `order` from then
on: those already open, with what they have read, and the `added` ones (the shapes `openPacks` takes;
`servedPack` gives them for a Sandbox's list). Packs left out are closed.

**Reading packs.** A schema-3 pack (one `.pw` file) comes in one of two ways:

- **Ranged** (`{pwSize, readPw, headBytes?, frameCacheBytes?}`): opening reads `headBytes` from
  offset 0 in one request (the header, directory and manifest), and each lookup then fetches only
  the frames it needs, coalesced into few requests. Every frame is checked against the directory's
  hash. Decoded frames are kept in a cache bounded at `frameCacheBytes` (32 MiB by default).
  `connect()` does this for every `.pw` the Sandbox serves.
- **Bytes** (`{pw}`): the whole file in memory, frames decoded as touched.

A schema-2 pack also comes in one of two ways:

- **Bytes.** Every file of the pack directory, keyed by path.
- **Ranged.** The pack's `pack.json` plus a synchronous `read(path, offset, length)` that returns
  exactly those bytes. `pack.json` lists every file's size. A ranged file serves small reads, such
  as an array's header, from 16 KiB blocks. On its first read of 64 KiB or more it fetches the
  whole file once and keeps it. The schema 2 reader takes every array whole, so that is what it
  needs.

`rangeReader` makes its requests with synchronous XMLHttpRequest, because the engine is
synchronous. A page's synchronous request can't ask for an ArrayBuffer, so the bytes arrive as
`x-user-defined` text. That works on the main thread but blocks it while it fetches. Running the
engine in a Worker would avoid that; it is open (see below).

**Platform rules.** The wasm path keeps the core's rules (`docs/code-structure.md`, "Rust
crates"): no threads, no filesystem, no network, maths through `libm`, and no C dependency. The
`wasm` CI job fails if any `-sys` crate reaches the wasm32 dependency tree. Schema 2 needs no
decompression. Schema 3's zstd frames are read with ruzstd, a pure-Rust decoder.

## Answers

A lookup answers in the JSON of `placewise.model.Result.to_dict()`, for everything the core
computes:

- `label` and `tz`;
- `country`, `admin1`, `admin2`, `city`, `locality`, `sublocality`, `borough` and `postal`, each a
  place as `placewise.model.Place.to_dict()` has it (`id`, `name`, `kind`, `point`, `bbox`, `tier`,
  `codes`, `aliases`, `source`, `type`, `name_en`, `names`, the empty ones left out), plus the
  layer row it is made from: `layer`, `row` and `make` (how a naming rule made it, when not the
  layer's own);
- `regions` and `within`;
- `near`, `airport` and `water`, each entry `{place, relation, distance_km, bearing_deg?,
  compass?}`;
- `disputed`: `{name, claimants, administered_by, applied_view, views, names, decision, locked}`;
- `sources` and `matches`.

Every Place is made by the engine's makers (`placewise-engine`, `results/makers.rs`), which the
Python package reads too, so its kind, codes, aliases, source and type are the Python package's,
including the places a naming rule makes: an India Post office area's id is
`indiapost:<PIN>:<office>`. Countries carry their ISO short names ("United States", Natural
Earth's "United States of America" kept as an alias) from the engine's reference tables. Parks are answered too,
by the engine's rules.

These differ from the Python package:

- **Search** reads text as the Python package does: country and region readings ("CA" as
  California), city aliases (Bombay), curated regions (GTA) and coordinates (text and map URLs)
  come from the core's reference tables, and `find`'s `countries`, `admin1` / `state`, `kinds`,
  `near`, `radius_km`, `bbox` and `within` are the Python keywords, read by the same code. Override
  rules apply to search as to lookups. Entities are `Entity.to_dict()`, built by the core as the
  Python package builds them (`placewise_search::entities`; see "Search's Entities" below).

The `wasm-golden` CI job checks these differences stay the only ones. It asks the Python golden
corpus's lookups (at least 10,000; 41,912 on data 2026.11.1) and its 2,930 searches (every
search-quality case, and every prefix as a suggest) through the wasm build under Node, reading
the packs through the range callback.

- **wasm against native.** The answers equal native `placewise-canon answer`, compared with
  `deepStrictEqual`. Doubles compare as bits.
- **Searches.** The wasm answers equal native `placewise-canon answer`'s, and name the same places
  in the same order as the Python package's Entities.
- **wasm against Python.** The answers agree on every field compared: label, tz, every place
  (each field's, `regions`, `within`, `near`, `airport` and `water`) as `to_dict()` has it,
  sources, near distances, matches and disputed. Records where an override rule applied are counted and left out; there were none on
  2026.11.1.
- **Searches against Python.** The corpus's searches (the e2e search cases, `find` and `suggest`)
  equal native `placewise-canon answer` and Python's whole Entities, with no documents given
  (both apply the repo layer, `aliases.toml`). On 2026.11.1 all 2,930 do.

## Search's Entities

`find`, `suggest` and `get` answer `Entity.to_dict()`, built by the core as the Python package
builds them (`placewise_search::entities`): the place made from its layer row, its point, box,
radius and (`geometry: true`) outline, its city, region and country with `context_matches` and
`context_certain`, the alternates merged into it and its score. The context is looked up under the
options' `worldview` and named in their `languages` / `regions`, with the session's override rules
applied, as in Python.

Migrating from the answers before 0.3.0 (`{id, name, kind, layer, row, point, radius_km, score}`):

| Before | Now |
|---|---|
| `id`, `name`, `kind` | `place.id`, `place.name`, `place.kind` (with the place's `codes`, `aliases`, `source`, `tier`, `names`) |
| `point`, `radius_km` | `point`, `radius_km` |
| `score` | `score`, rounded to 6 decimals |
| `layer`, `row` | gone; `place.source` names the dataset |
| coordinates: `{id: "geo:<lat>,<lon>", kind: "point", point}` | `place: {id: "geo:<lat>,<lon>"` (6 decimals), `name`: the point's label, `kind: "custom"}` |
| (none) | `bbox`, `city`, `region`, `country`, `context_matches`, `context_certain`, `alternates`; `outline` with `geometry: true` |

```ts
const [top] = await engine.find("Paris", { limit: 5, worldview: ["IN"], languages: ["fr"] });
console.log(top.place.id, top.place.name, top.country, top.context_certain);
const one = await engine.get("iso:FR", { geometry: true }); // its outline too
```

## Choosing packs

`resolvePacks(index, preferences, installed, { allowReplace })` is the pack resolver (#21,
[pack-planning.md](pack-planning.md#resolver)), the Rust code `placewise data plan` runs: from an
`index-v3.json` document and a caller's `languages`, `regions` (codes or `[s, w, n, e]` boxes),
`worldviews`, `kinds`, `region_languages` and `share_alike`, the packs to fetch in order, with
sizes, actions and reasons, optional fallbacks and gaps. It needs `init()` first and fetches
nothing. A refusal throws `ResolveError` (`mixedVersion` when releases would mix).

```ts
const index = await (await fetch(`${release}/index-v3.json`)).json();
const plan = resolvePacks(index, { regions: ["HK"], languages: ["local", "zh-Hans"] });
for (const pack of plan.packs) console.log(pack.name, pack.size_bytes, pack.reasons);
```

## Override rules

The rules of [overrides.md](overrides.md) run in the Rust core (`placewise_engine::overrides`), the
engine the Python package runs too. Give them as documents of the same shape as an overrides file,
parsed to JSON:

```ts
const engine = await openPacks(packs, {
  overrides: { rename: [{ id: "iso:CA-ON", name: "Ontario (ON)" }], hide: [{ id: "ourairports:CYTZ" }] },
  geojson: { "east_bay.geojson": eastBay },  // the GeoJSON of each `geojson` area the rules name
});
engine.setOverrides([{ layer: "local", rules: mine, origin: "local:mine.toml" }]);  // replaces them
engine.explainOverrides();  // every rule, its layer and origin
```

One document is the app layer, cited as `app` (`override:app#2`), as the Python package cites
`app_rules`; a list gives each document's layer and origin. `connect()` takes `overrides` and
`geojson` too. The rules apply to every lookup, and a label is recomposed after a rename; a tune
rule for a whole kind sets the engine's reach (localities' `near`, every airport's) as the
Geocoder does. Search reads them as Python's does: alias, rename, region and add rules name
places, hidden places are left out, renamed places carry their new name, and added places come
first.

The rules start with the repo layer, the rules the Python package ships (`aliases.toml`: "GTA",
"Bay Area" ...), embedded in the engine and cited as Python cites them
(`override:repo:aliases.toml#1`); the documents given apply after it. `repoLayer: false` (to
`openPacks` or `connect`) or `engine.setRepoLayer(false)` leaves it out, as the Python package
with an empty `repo_dir` does.

```js
const engine = await openPacks(packs);   // the repo layer: "GTA" finds the Greater Toronto Area
engine.setRepoLayer(false);              // only the documents given (none here)
```

Measured on 1,504 points in Ontario and Quebec (2026.11.1, five packs) with one document of every
rule type (547 answers changed): every answer equals the Python package's in its label, places,
regions, nearby entries, sources and matches, and searches for added, renamed and hidden places
give its ids.

## Budgets (UC4, docs/use-cases.md)

Measured 2026-12-16 on data 2026.11.1, with the module as `pnpm build:wasm` makes it, against
`placewise sandbox --packs world-admin-2026.11.1.pw` (schema 3, read by range), in the Sandbox
(the map drawn from the engine's own vector tiles, [sandbox.md](sandbox.md)):

| Budget | Target | Measured |
|---|---|---|
| wasm module | ≤ 1.5 MB gzip | **780 KB gzip** (2.39 MB raw; the tile encoder, names, the reference tables, overrides and area lookup with its score-margin proofs included; 2026-12-17) |
| first lookup after load | ≤ 300 ms | Chromium over HTTP, once the map is up: **94–125 ms** |
| data before first paint | ≤ 10 MB | **5.9 MB** in all: 1.8 MB of the pack, the rest the page, MapLibre and the module |
| tab memory | ≤ 250 MB | renderer PSS **207–209 MB**: page, map, engine worker, two lookups under all 32 views and a worldview switch |

The Sandbox met every UC4 budget then. Its full-window map since (#48) draws twice the tiles and
goes over the tab's memory, 265–297 MB; its lookups have only been timed on a busy machine
([sandbox.md](sandbox.md#performance-uc4)). With all 14 packs of 2026.11.1 read by range in Node, every
lookup still matches native and Python (the `wasm-golden` test over `.pw` files). The first
lookup there takes about 14 s, because it builds every layer's indexes. The UC4 budgets count
`world-admin` only; [sandbox.md](sandbox.md#performance-uc4) has the numbers over a whole release.

Reproduce:

- the module: `pnpm build:wasm` in `web/core` prints `src/wasm/size.json`;
- Node: the `wasm-golden` test prints open and first-lookup times;
- the browser: `placewise sandbox --port 8779 --packs world-admin-<version>.pw`, then `pnpm uc4`
  in `web/sandbox` (Playwright, Chromium headless).

## Build

```sh
rustup target add wasm32-unknown-unknown
# wasm-bindgen-cli at the crate's pinned version (0.2.130) and binaryen's wasm-opt on PATH, or:
export WASM_BINDGEN="mise x cargo:wasm-bindgen-cli@0.2.130 -- wasm-bindgen"
export WASM_OPT="mise x aqua:WebAssembly/binaryen@134.a -- wasm-opt"
cd web && pnpm install
pnpm --filter placewise build:wasm   # cargo --profile wasm, wasm-bindgen, wasm-opt -> core/src/wasm/
pnpm build                           # the package (core/dist/) and the Sandbox
```

The `wasm` profile (root `Cargo.toml`) builds with `opt-level = "z"`, fat LTO, one codegen unit
and `panic = "abort"`. wasm-opt then runs `-Oz` without inlining: binaryen's inlining makes the
module smaller raw but larger gzipped. The test needs packs, and optionally a golden corpus and
the native binary:

```sh
PLACEWISE_PACKS=… PLACEWISE_GOLDEN=…/golden.jsonl.gz \
PLACEWISE_CANON_BIN=target/release/placewise-canon PLACEWISE_COUNTRY_NAMES=…/names.json \
  pnpm --filter placewise test
```

## Releasing

`.github/workflows/npm.yml` publishes the package by npm trusted publishing: OIDC from the `npm`
environment, with no token. It builds the module and the package, packs the tarball, installs it
into an empty project, and loads it in Node.

- **A `v*` tag** stages a release (`npm stage publish`), with provenance, under the dist-tag `latest`,
  or `next` for a prerelease. `web/core/package.json`'s `version` must equal the
  tag; the workflow checks this and also refuses the `0.0.0` placeholder. Bump the version in the
  release commit.
- **Running the workflow by hand** is a dry run, unless its `publish` input is true.
- **A staged release is not installable** until a maintainer approves it: `npm stage list placewise`,
  then `npm stage approve <stage-id>` (it asks for 2FA), or on npmjs.com (the package's page, "Staged
  releases"). Then check `npm view placewise dist-tags`. The workflow never waits for the registry.
  The package's trusted publisher must allow `npm stage publish`.

## Open

- The browser's first lookup and first-paint data wait on schema 3 (#10) and `world-admin` (#16).
- Running the engine in a Worker, with asynchronous range reads, would keep the page responsive
  while packs load. The Sandbox's MVT renderer (docs/sandbox-rendering.md) needs a Worker anyway.
