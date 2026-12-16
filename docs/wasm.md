# placewise in the browser: the wasm build and the `placewise` npm package

The Rust core runs in a browser or in Node (#17). Lookups and searches run on the page, against
packs handed over as bytes or read with HTTP Range requests. The same engine and search answer
for the Python package.

- `crates/placewise-wasm`: the engine (`placewise-engine`) and search (`placewise-search`) behind
  one `Session`, answering in JSON (`session.rs`). It also holds the wasm-bindgen bindings
  (`js.rs`, wasm32-unknown-unknown only) and the canonical corpus (`canon.rs`,
  docs/determinism.md).
- `web/core`: the npm package `placewise`, a TypeScript wrapper over the bindings
  (`src/index.ts`). `web/core` keeps its directory name; `package.json` is the only file that
  names the package.

## Use

```ts
import { connect, openPacks, rangeReader } from "placewise";

// the packs a `placewise sandbox` serves, read with HTTP Range requests
const engine = await connect({ baseUrl: "http://127.0.0.1:8771" });
const result = await engine.lookup(48.8566, 2.3522, { worldview: ["IN", "de_facto"] });
const places = await engine.find("Toronto", { limit: 5 });
const typed = await engine.suggest("San Fr");
const place = await engine.get("iso:FR");

// any other host: give each pack's files, or its pack.json and a reader
const other = await openPacks([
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

**Reading packs.** A pack comes in one of two ways:

- **Bytes.** Every file of the pack directory, keyed by path.
- **Ranged.** The pack's `pack.json` plus a synchronous `read(path, offset, length)` that returns
  exactly those bytes. `pack.json` lists every file's size. A ranged file serves small reads, such
  as an array's header, from 16 KiB blocks. On its first read of 64 KiB or more it fetches the
  whole file once and keeps it. The schema 2 reader takes every array whole, so that is what it
  needs. Schema 3 (#10) will read seekable frames instead.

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
  place `{id, name, layer, row, make?, point?, bbox?}`;
- `regions` and `within`;
- `near`, `airport` and `water`, each entry `{place, relation, distance_km, bearing_deg?,
  compass?}`;
- `disputed`: `{name, claimants, administered_by, applied_view, views, names, decision, locked}`;
- `sources` and `matches`.

The ids and names are the Python package's, including the places a naming rule makes: an India
Post office area's id is `indiapost:<PIN>:<office>`. Parks are answered too; their names are
folded as `placewise.engine._nearby.parks` folds them, ported in `crates/placewise-wasm/src/parks.rs`.

These differ from the Python package:

- **Places carry `layer` and `row`**, not the Python Place's `kind`, `codes`, `aliases` or `source`.
- **No override rules.** The Python package's shipped and local overrides are Python. A result
  they would change answers as the engine has it.
- **Country names.** The Python package names countries by their ISO short names ("United
  States"), from its own table. Pass them as `countryNames`, one per countries row; `placewise
  sandbox` serves them in `/packs/index.json` and `connect()` reads them from there. Without
  them, labels use the layer's own names ("United States of America").
- **Search** has no host tables. The Python package's country and region readings ("CA" as
  California), city aliases (Bombay) and curated regions (GTA) are Python, so wasm search
  ranks without them. Coordinates typed as text ("48.85, 2.35") are read. Entities are
  `{id, name, kind, layer, row, point, radius_km, score}`.

The `wasm-golden` CI job checks these differences stay the only ones. It asks the Python golden
corpus's lookups (at least 10,000; 41,912 on data 2026.11.1) through the wasm build under Node,
reading the packs through the range callback.

- **wasm against native.** The answers equal native `placewise-canon answer`, compared with
  `deepStrictEqual`. Doubles compare as bits.
- **wasm against Python.** The answers agree on every field compared: label, tz, every place
  field's id and name, sources, near (ids and distances), airport, water, matches, disputed and
  within. Records where an override rule applied are counted and left out; there were none on
  2026.11.1.

## Budgets (UC4, docs/use-cases.md)

Measured 2026-12-15 on data 2026.11.1, with the module as `pnpm build:wasm` makes it:

| Budget | Target | Measured |
|---|---|---|
| wasm module | ≤ 1.5 MB gzip | **418 KB gzip** (1.23 MB raw, 333 KB brotli) |
| first lookup after load | ≤ 300 ms | Node, world pack from local files: **~200 ms** (open 25 ms). Chromium over HTTP from `placewise sandbox`: **0.8–1.2 s**; later lookups 2–4 ms |
| tab memory | ≤ 250 MB | Chromium renderer **~226 MB PSS** with the Sandbox's map; Node **153 MB RSS** with the world pack |
| data before first paint | ≤ 10 MB | the first lookup reads **33 MB** of the world pack |

The module meets its budget, and the `wasm` CI job fails if it grows past it. The browser's first
lookup does not meet its budget yet. Schema 2 makes the first lookup read whole arrays: 33 MB of
the world pack's countries, admin1, cities and time zones, decoded byte by byte from synchronous
XHR text. Schema 3's range-readable frames (#10) and the bundled `world-admin` pack (#16) are what
bring it under 300 ms and 10 MB. With all 14 packs of 2026.11.1 open, the first lookup in Node takes
about 5 s, because it builds every index; the UC4 budgets count `world-admin` plus range reads
only.

Reproduce:

- the module: `pnpm build:wasm` in `web/core` prints `src/wasm/size.json`;
- Node: the `wasm-golden` test prints open and first-lookup times;
- the browser: `placewise sandbox --port 8779 --packs <world pack>`, then `pnpm uc4` in
  `web/sandbox` (Playwright, Chromium headless).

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

- **A `v*` tag** publishes, with provenance. `web/core/package.json`'s `version` must equal the
  tag; the workflow checks this and also refuses the `0.0.0` placeholder. Bump the version in the
  release commit.
- **Running the workflow by hand** does `npm publish --dry-run`, unless its `publish` input is
  true.
- **Staged publishing is on for `placewise`.** A publish from CI creates a *staged* release. It is
  not installable until a maintainer approves it on npmjs.com (the package's page, "Staged
  releases"). After the workflow succeeds, approve the release there, then check
  `npm view placewise version`. The workflow never waits for the registry.

## Open

- The browser's first lookup and first-paint data wait on schema 3 (#10) and `world-admin` (#16).
- Running the engine in a Worker, with asynchronous range reads, would keep the page responsive
  while packs load. The Sandbox's MVT renderer (docs/sandbox-rendering.md) needs a Worker anyway.
- Country names and search's host tables could move into the packs (#14), so that every client
  answers like the Python package without being given them.
