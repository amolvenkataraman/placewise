# The Sandbox

The Sandbox (#26) is a local map of all the data placewise has installed. Every layer of every pack
is on it, and you can ask it what placewise answers at any point: under every worldview, in any
language, with each field's source and licence. It is the place to look at what the packs hold, at
contested borders, and at the decision register's choices.

It runs on your machine only. `placewise sandbox` serves it on a loopback address (127.0.0.1 or
`::1`) and refuses any other. It is never hosted: the data's licences and the register's review
are for the person running it.

```sh
placewise sandbox [--packs DIR ...] [--decisions DIR] [--coverage FILE] [--port 8771] [--open]
```

Without `--packs` it serves the installed packs. `--decisions` and `--coverage` default to
placewise-data's `decisions/` and newest `coverage/computed/<version>.json` beside a source
checkout ([sandbox-decisions.md](sandbox-decisions.md), [sandbox-rendering.md](sandbox-rendering.md)
for building the page and what the server serves).

![The world at zoom 2: countries, admin 1, water, disputed areas hatched, labels in each place's language](images/sandbox-world.png)

## How it works

Everything runs in the page. The wasm engine (the npm package `placewise`, [wasm.md](wasm.md))
runs in a Web Worker and reads the served packs with HTTP Range requests. It answers the lookups,
the search and the names, and it makes the map's vector tiles (MVT) itself:

- at low zoom, from `world-admin`'s overview bands (geometry simplified per zoom band, shared
  borders simplified once);
- above them, from each pack's full geometry, read a run of vertices at a time.

A layer that two packs hold (world-admin's countries and world's) is drawn once. MapLibre GL JS
draws the tiles. Labels come from a separate label tile that the engine names in the chosen
language under the chosen worldview. Glyphs are drawn locally, so the page needs no network
beyond the loopback server.

Each layer has its own source, so a hidden layer costs nothing. Its first zoom is chosen per layer
from its density: a tile at that zoom holds at most about 250,000 vertices or 600 points in 97% of
cases. Above zoom 14 the zoom-14 tiles are scaled up.

## What the page shows

The panel on the left has a search box, the worldview and language switchers, and five tabs.

**Inspect.** Click the map, or press Enter on it to inspect its centre. The inspector shows:

- the answer's label, then every field (country, admin 1, admin 2, city, locality, postcode, time
  zone, regions, water, airport, nearby places, the disputed area, the worldview rule) with its
  place id, the pack layer that answered, and that layer's sources with their licences. A
  share-alike source (ODbL) is marked in purple. Hover a source for its name, licence and credit;
- **each view's answer side by side**: de facto, then every one of the 31 worldviews that gives a
  different country, admin 1, admin 2, disputed area, water or decision. The views that agree with
  de facto are listed under the table. A view's button switches the map to it;
- every decision id links to the Decisions tab, with its computed status (approved, expired,
  proposed);
- **names in every language**: for each place in the answer, every name the names tables hold,
  with its language tag, kind (official, short, alternate, ...) and source;
- the answer as JSON.

**Areas.** Draw box, Draw polygon and Area of the view (on the Inspect tab) inspect an area as a
whole ([area-lookup.md](area-lookup.md)): the fields that are the same at every point of it, with
their sources, and the fields that straddle it. Drag for a box; click a polygon's vertices and
double-click, press Enter or click the first vertex to close it (Backspace takes one back, Escape
stops). The URL holds the area: `#area=south,west,north,east` or `#area=p:lon lat,lon lat,...`.

![The inspector at Srinagar, in English: every field with the layer that answered and its sources' licences](images/sandbox-inspector.png)

![Aksai Chin: de facto, India's and Taiwan's answers side by side, the 28 views that agree, and China's names in every language with their sources](images/sandbox-inspector-views.png)

**Layers.** Every layer of every served pack, grouped by pack, with a toggle, its feature count,
its kind, and the zoom it starts at. Packs built from share-alike data (`-sa` packs, ODbL) carry an
ODbL badge. The toggles are remembered in the browser. By default the map shows countries, admin 1,
admin 2, water, parks, disputed areas and cities; postcodes, time zones, statistical regions,
towns, airports and notable places are a toggle away.

![Shanghai at zoom 8.5 with the Layers tab: admin 2 and 3 from a share-alike pack, badged ODbL](images/sandbox-layers.png)

**Worldview and language.** The worldview switcher repaints the disputed areas and the borders a
view moves (red where the view differs from de facto, green where it agrees) and relabels the map.
The language switcher relabels it: `local` (each place in its own language, the default), English,
or any language a names pack or the names tables cover. Neither reloads the page or fetches any
geometry again: only the label tiles are made again. Both are kept in the URL (`&wv=IN&lang=ja`).

| `wv=CN` | `wv=IN` |
|---|---|
| ![Kashmir and Aksai Chin under China's view](images/sandbox-worldview-cn.png) | ![The same under India's view](images/sandbox-worldview-in.png) |

![Europe labelled in Japanese](images/sandbox-language-ja.png)

**Search.** Type a place's name: suggestions come as you type (the engine's `suggest`, near the
map's centre first). Arrow keys move through them, Enter picks one (or searches in full), and the
map flies to the place and inspects it. `/` focuses the search box.

![Suggestions for "Kyoto"](images/sandbox-search.png)

**Quick links.** The contested and odd places of the v0.3.0 plan's Track E: Kashmir, Aksai Chin and
the Himalayan borders, the SARs and Taiwan's islands, the South and East China Seas, Crimea and
occupied Ukraine, Kosovo, Cyprus, the Caucasus, Israel and Palestine, Western Sahara, the African
triangles, the Falklands, Essequibo, the enclaves and exclaves, the antimeridian and the poles, and
the waters around the mainland US. Each opens its region and inspects its point under every view.
The URL is `#ql=<name>`.

![Kalapani under Nepal's view: the area Nepal and India both claim, and each view's answer](images/sandbox-quicklink-kalapani-np.png)

**Decisions.** The decision register's review panel ([sandbox-decisions.md](sandbox-decisions.md)):
every entry with its computed status, codes and ids with their full names on hover, and
`#decision=<id>` deep links that fly to the entry's region.

![Decision 0014, Crimea](images/sandbox-decision.png)

**Coverage.** A choropleth of placewise-data's coverage report: each country coloured by its
quality grade (the seven levels of placewise-data's README map, with stripes for extras below the
greens; the grades are `packbuild/coverage/grade.py`'s, ported in `web/sandbox/src/coverage.ts` and
tested against it), or by the share of its people a metric answers for (`admin1:local`,
`locality:en`, ...) under the map's worldview.

![Coverage grades](images/sandbox-coverage.png)

## Keyboard and accessibility

- Tab reaches the skip link, the search box, the switchers, the tabs and the map. Arrow keys move
  between tabs.
- On the map: arrow keys pan, `+` and `-` zoom, Enter inspects the centre.
- The search box is an ARIA combobox; the tabs are an ARIA tab list; the inspector's status is a
  live region; every table has a caption or label.
- `/` focuses search; on a decision entry, `p` and `n` step through the register.

## Performance (UC4)

UC4's budgets ([use-cases.md](use-cases.md)) for the Sandbox over `world-admin`, measured with
`pnpm uc4` (`web/sandbox/scripts/uc4.mjs`, Playwright, headless Chromium, 1280×800, Linux) on
2026-12-16, data 2026.11.1:

| Budget | Target | Measured |
|---|---|---|
| first lookup after page load | ≤ 300 ms | **94–125 ms** from the click to the answer, once the map is up; the engine's own share 13–22 ms |
| data before first paint | ≤ 10 MB | **5.9 MB** in all: 1.8 MB of pack, the rest the page, MapLibre and the wasm module |
| tab memory | ≤ 250 MB | renderer PSS **207–209 MB** after first paint, two lookups under all 32 views and a worldview switch |

The rest of a lookup's time is the page: the message to and from the worker, and the frame the
map draws for the marker. Headless Chromium draws in software, so on a busy machine (load 30–44
on 16 cores) the same run measured 150–330 ms end to end, the engine still 1–22 ms.

First paint (the map idle with every tile of the default layers drawn, 18 geometry and 12 label
tiles) takes 1.1–2.6 s; the first lookup under all 32 views together 218–496 ms; a worldview switch
until the map is idle again 0.9–1.6 s.

With every pack of 2026.11.1 (157 packs, names packs included) and four 2026.12 admin 2 and
share-alike packs, 161 in all, the same run is far over the budgets: 116 MB fetched before first
paint (186 tiles of 54 layers at zoom 4; 9.7–12 s), a first lookup of 18–21 s and 0.4–0.5 s after,
and a renderer of 1.7 GB. The lookups pay for the engine building every layer's indexes in the
page (the prebuilt index sections will remove that), and the tiles read full geometry for every
layer above world-admin's bands. The UC4 budgets count `world-admin` only.

Reproduce:

```sh
placewise sandbox --port 8779 --packs world-admin-2026.11.1.pw
cd web/sandbox && pnpm uc4 http://127.0.0.1:8779
```

## Tests

- `web/sandbox/e2e/decisions.spec.ts` (CI's `web` job, a synthetic pack): the map is drawn from the
  engine's tiles, a keyboard inspect shows every field and each view's answer, a view button
  switches the map's worldview; the decision panel ([sandbox-decisions.md](sandbox-decisions.md));
  with `SANDBOX_URL`, search over real packs.
- `web/sandbox/e2e/quicklinks.spec.ts` (CI's `sandbox-quicklinks` job, the latest release's world
  and world-water): clicks every quick-link (62 points) and checks the page's answer under every
  view, label included, against `tests/e2e/worldview_quicklinks.json`'s `answers`, the Python
  engine's expectations ([worldviews.md](worldviews.md#per-view-expectations)).

```sh
placewise sandbox --port 8771 --packs <world pack> <world-water pack>
cd web/sandbox && SANDBOX_URL=http://127.0.0.1:8771 SANDBOX_QUICKLINKS=1 pnpm exec playwright test e2e/quicklinks.spec.ts
```

- `web/sandbox/e2e/area.spec.ts` (CI's `web` job): `#area=` boxes inside and across a border, and
  drawing a box and a polygon.
- `web/sandbox/test/coverage.test.mjs`: the coverage grades against grade.py's.
- `crates/placewise-wasm/src/tiles.rs`, `mvt.rs`: projection, clipping, the antimeridian, label
  points, the zoom choice; `placewise-canon tiles PACKS_DIR` measures tiles natively.
