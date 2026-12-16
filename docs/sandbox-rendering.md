# Sandbox: rendering spike and serving

The Sandbox (#26) is a MapLibre GL JS map of every installed pack, served on loopback by
`placewise sandbox`. This page records how it is built and served, and the spike that chose how
its geometry reaches the map.

## Recommendation

**Option 2: the engine emits vector tiles (MVT)**, generated in the page by the wasm engine (#17)
from a pre-simplified overview of each polygon layer stored in the pack, and handed to MapLibre
through `addProtocol`. On the spike's real data it was:

- the fastest to first paint;
- the lightest on the network: 0.76 MB at world zoom, under a tenth of the 10 MB UC4 budget;
- the lightest in memory: 113 MB renderer, under half the 250 MB budget;
- the smoothest to pan: about twice the frame rate of the other two.

It needs no build step outside the pack build. Worldview and language switches stay in the page.

What this asks of other issues:

- **#10 / #16, pack schema 3 and `world-admin`.** Polygon layers carry an overview geometry
  section: the geometry simplified for zoom ≤ 3, with sub-pixel features dropped. It is about
  1.2–2.6 MB compressed for countries + admin1 + disputed areas + marine + lakes. Without it,
  world zoom would read the full-resolution geometry: 43 MB gzip. Schema 3 specifies it
  ([pack-format.md, Overview geometry](pack-format.md#overview-geometry)). It has zoom
  bands z0–1, z2–3 and optionally z4–5, and shared borders are simplified once so neighbours
  still meet.
- **#17, wasm.** The tile encoder (clip, quantise, MVT encode) is part of the browser API, and it
  runs in a worker. MapLibre calls `addProtocol` handlers on the main thread, so the handler
  only posts to the worker. The UC4 per-tile cost still has to be measured in wasm. The Python
  stand-in took 44 ms per tile, but it is not representative.
- **Labels and languages.** Tiles carry stable feature ids and the per-view codes. Labels come
  from a small point source the engine makes in the chosen language. A language switch
  regenerates that source (a few hundred kB) locally. It never touches the geometry.

Prebuilt PMTiles (option 3) stay useful for one case: a hosted demo with no engine. That is out
of scope (#26, "Why not hosted").

## The options and the numbers

The spike's layers are:

- `world` pack: countries (258), admin1 (4,596) and worldviews (99 disputed areas);
- `world-water` pack: marine (294) and lakes (4,659).

They come from the 2026.11.1 packs, with every `adm0_a3_<view>` field carried along. The wasm
engine doesn't exist yet, so the Python engine stood in as the data producer for options 1 and 2
(`benchmarks/sandbox_render/produce.py`). The three options:

1. **GeoJSON per viewport → geojson-vt.** At world zoom the viewport is the world, so this is one
   FeatureCollection per layer. It is simplified to 5 km, and features under two tolerances
   across are dropped. MapLibre tiles it in its worker with geojson-vt.
2. **Engine-emitted MVT.** Tiles z0–z3, each simplified to about a pixel at its zoom, clipped to
   the tile plus a buffer, and encoded as MVT. They were made ahead of time, so the browser
   numbers exclude generation time.
3. **Prebuilt PMTiles.** tippecanoe 2.79.0, run with `-Z0 -z10 --detect-shared-borders
   --coalesce-densest-as-needed --extend-zooms-if-still-dropping` over full-resolution GeoJSON
   lines. The archive is read with HTTP Range requests through the `pmtiles` protocol. tippecanoe
   came from conda-forge via `pixi exec` (no root).

The browser side was `benchmarks/sandbox_render/measure.py`:

- the built Sandbox (`?render=geojson|mvt|pmtiles`), served by the real `SandboxServer` with
  the spike data mounted at `/spike/`;
- Playwright with Chrome Headless Shell 160, 1280×800, at zoom 1 (the whole world);
- five fresh browsers per option; medians are reported.

### Results

| | 1 GeoJSON → geojson-vt | 2 engine MVT | 3 PMTiles |
|---|---|---|---|
| Data before first idle (bytes on the wire, uncompressed transfer) | 7.59 MB, 5 requests | **0.76 MB**, 8 requests | 1.53 MB, 14 requests |
| Same data gzip-compressed | 2.57 MB | ~0.4 MB | 1.53 MB (tiles are already gzip) |
| First idle after navigation | 1,492 ms | **291 ms** | 492 ms |
| Renderer process PSS (page + MapLibre workers) | 310 MB | **113 MB** | 198 MB |
| GPU process PSS (SwiftShader) | 114 MB | 74 MB | 117 MB |
| All browser processes PSS | 526 MB | 276 MB | 404 MB |
| JS heap (main thread) | 37 MB | 13 MB | 42 MB |
| FPS panning at world zoom (5 s ease) | 14 | **26** | 15 |
| p95 frame time | 131 ms | 59 ms | 110 ms |
| Worldview switch: time to idle / requests | 473 ms / 0 | 236 ms / 0 | 486 ms / 0 |
| Build or preprocess | 84 s for all layers at one zoom (Python) | 275 s simplifying z0–z3 + 3.7 s encoding 85 tiles (44 ms/tile, Python + shapely) | 32 s export + 118 s tippecanoe → 135 MB archive (z0–10) |
| Language switch | Regenerate the viewport's GeoJSON from the engine (local), re-tile | Regenerate the label source (local); geometry unchanged | Rebuild the archive with that language's names baked in, or a separate label source anyway |
| Install-time cost | None beyond the packs | None beyond the packs (overview section ships in them) | A 135 MB second artefact per data release, built with a C++ tool outside the Rust/Python toolchain |

The spread across five runs:

| | First idle (ms) | FPS | Renderer (MB) |
|---|---|---|---|
| 1 | 837–1,773 | 11.7–16.7 | 305–325 |
| 2 | 264–339 | 24.4–29.4 | 112–115 |
| 3 | 426–728 | 12.1–15.6 | 193–199 |

The machine runs other jobs, so timings vary between runs. Memory doesn't.

### Reading the numbers

- **Bytes before first paint.** Every option is under the 10 MB UC4 budget once its data is
  shaped for the zoom. Option 1 sends whole layers whatever the viewport, and it is the largest
  even after culling.

  Schema 2 packs have no overview geometry. A wasm engine reading them would have to fetch every
  vertex of these five layers before it could draw the world: 50 MB raw, 43 MB gzip. So options
  1 and 2 depend on the overview section above. Option 3 sidesteps that by shipping a separate,
  much larger artefact.
- **Memory.** geojson-vt keeps the whole source and its tile index in the worker, which is why
  option 1's renderer is near 310 MB, over the 250 MB budget on its own. Vector tiles keep only
  the tiles in view.

  PMTiles z1 tiles from tippecanoe hold more detail than the spike's own MVT: tippecanoe's
  default detail is 12, a 4,096 extent, and it applies no culling equivalent to `visible()`. That
  extra detail is the gap between options 2 and 3 in bytes, memory and FPS. Tuning tippecanoe
  (lower `-D` at low zooms, `--drop-smallest-as-needed`) would narrow the gap. It would not
  remove option 3's other costs.
- **FPS.** The frame rates are software WebGL (SwiftShader) on an AMD Ryzen 7 7800X3D, so they
  are CPU-bound. Compare them with each other, not with a GPU browser, which runs all three far
  faster. The ranking follows vertex count.
- **Build time.** The Python stand-in is slow at simplification: Douglas-Peucker per ring in
  NumPy, retried for rings that collapse. That is a one-time pack-build cost once the overview is
  stored, not a per-view cost. tippecanoe's two minutes recur on every data release, and it adds
  a native tool to the release.
- **Worldview.** All three switched views with no request: tiles and GeoJSON both carry the
  `adm0_a3_<view>` fields, and the switch is a paint-property change. Worldview 2.0 (N1) will
  also reassign admin1/admin2 and maritime areas per view, and give names per view. That only
  stays a paint change if the data in the page carries every view's assignment. The engine can
  do that per tile (option 2). A prebuilt archive must bake it in for every view (option 3).
- **Language.** The packs are English-only today (#14 adds local names and names packs), so no
  language switch was measured. MapLibre can't take `text-field` from feature state, so labels
  must be feature properties.

  With option 3, every language shown must be inside the archive. Adding one means rebuilding
  it, and every language added grows every tile.

  With option 2, the engine answers labels in any language from the installed names packs.
  Nothing is rebuilt, and nothing is fetched except a names pack the user asked for.

## Known gaps in the spike

- The data producer is Python, not wasm. Generation costs in the page are unmeasured until #17.
  The browser numbers are for data already made.
- `placewise sandbox` serves files without compression. The "bytes on the wire" row is therefore
  uncompressed. The gzip row is what a compressing server would send. Packs in schema 3 are
  zstd-compressed per frame anyway.
- No glyphs are bundled yet. A local glyph range set is needed before labels render offline.
- Rivers, reservoirs, admin2 and points are not in the spike. Admin2 (N6) is the next stress
  test for the overview section's size.
- `outline_geometry` keeps the largest polygon at full detail when simplification would remove
  every ring. That is right for exports, but wrong for map overviews. The spike's
  `simplified_geometry` works around it, and the overview builder needs the same rule.

## Reproducing

```sh
# packs: a folder of <name>-<version> pack directories (the 2026.11.1 release)
uv run --with mapbox-vector-tile --with shapely python benchmarks/sandbox_render/produce.py \
    --packs PACKS --out SPIKE --tippecanoe "pixi exec --spec tippecanoe tippecanoe"
(cd web && pnpm install && pnpm build)
uv run --with playwright python benchmarks/sandbox_render/measure.py --packs PACKS --spike SPIKE --runs 5
```

`measure.py` needs Chrome Headless Shell (`uv run --with playwright playwright install
chromium-headless-shell`).

The spike ran before the Sandbox had its 480 px side panel (decision review,
[sandbox-decisions.md](sandbox-decisions.md)); at 1280×800 the map is now 800 px wide, so a rerun
draws less of the world than the numbers above.

## Building and serving the Sandbox

`web/` is a pnpm workspace:

- `web/core` is the npm package `placewise`, the wasm engine (docs/wasm.md, #17).
- `web/sandbox` is the Sandbox: Vite, TypeScript and MapLibre GL JS.

Node is pinned in `.node-version` at the repository root (fnm and mise read it). pnpm is pinned in
`web/package.json` (`packageManager`, for corepack).

```sh
cd web && pnpm install && pnpm build     # writes src/placewise/service/sandbox/web/
placewise sandbox [--port 8771] [--packs DIR ...] [--decisions DIR] [--open]
```

The Vite build is not committed (`.gitignore`). The wheel ships it when it is present
(`artifacts` in `pyproject.toml`), so build the web workspace before building a wheel. Without
the build, `placewise sandbox` stops and says how to make it. `pnpm dev` runs Vite on 127.0.0.1
and proxies `/v1`, `/packs`, `/decisions`, `/coverage` and `/spike` to a running `placewise sandbox`.

`placewise sandbox` listens only on a loopback address: 127.0.0.1 by default, or `::1`. It
refuses any other address, host names included. It answers only requests addressed to localhost,
the same DNS-rebinding guard as the API. It serves:

| Path | What |
|---|---|
| `/` | the built Sandbox |
| `/packs/index.json` | the served packs (name, version, URL, layers, each pack's and layer's source ids), the world pack's country names per row, which the wasm engine's labels use, and the source registry's entries for those ids (name, URL, licence, its family, credit), which the inspector shows |
| `/packs/<name>/<file>` | a pack's files, with `Accept-Ranges: bytes`, single-range `206`, `416`, `ETag` and `If-Range` |
| `/decisions/<file>` | the decision register, read-only: `index.json` and the markdown directly in the folder ([sandbox-decisions.md](sandbox-decisions.md)) |
| `/coverage/report.json` | placewise-data's coverage report (`--coverage FILE`; default `$PLACEWISE_COVERAGE`, else the newest `../placewise-data/coverage/computed/<version>.json`), read-only, for the coverage overlay |
| `/v1/...` | the HTTP JSON API (`docs/self-hosting.md`): the fallback engine |

**Engine.** The page answers lookups, search and names itself, and makes the map's tiles: the wasm
engine (`placewise`, #17) runs in a Web Worker (`web/sandbox/src/engine.worker.ts`) and reads the
served packs over `/packs/` with HTTP Range requests (synchronous XHR, which a worker may use). Its
jobs are queued by priority: the page's questions first, then label tiles, then geometry tiles,
newest first, and a tile MapLibre no longer needs is cancelled before it is made. If it can't start,
or with `?engine=http`, the Python engine behind `/v1` answers lookups instead and the map has no
tiles. The page's Content-Security-Policy allows `'wasm-unsafe-eval'`, which compiling WebAssembly
needs; it does not allow JavaScript `eval`.

**Tiles.** `Engine.tileLayers()` lists the drawn layers (`<pack>/<layer>`, kind, count, the
overview bands it has, the packs that hold the same layer, its first zoom), and
`Engine.tile(z, x, y, options)` makes one MVT: geometry of the layers asked for, or the `labels`
layer, named in `options.languages` under `options.worldview`. The page registers the `pw:`
protocol: `pw://geo/<key>/{z}/{x}/{y}` is one layer's geometry, `pw://labels/{z}/{x}/{y}?wv=&lang=&layers=`
the labels of the visible layers. `crates/placewise-wasm/src/tiles.rs` documents the choices
(overview bands at the zooms they cover, duplicates drawn once, `differ` per feature, first zooms
from density). `placewise-canon tiles PACKS_DIR [--zoom Z]` measures them natively.
