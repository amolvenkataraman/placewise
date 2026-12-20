# The Sandbox

The Sandbox (#26) is a local map of a whole placewise data release. Every place on it, and every
answer about it, comes from packs on your own machine. You can click down from a country to a
district, ask what placewise answers at any point under every worldview and in any language, compare
two worldviews side by side, and see what the data covers and what it lacks.

It runs on your machine only. `placewise sandbox` serves it on a loopback address (127.0.0.1 or
`::1`) and refuses any other. It is never hosted: the data's licences and the register's review
are for the person running it.

```sh
placewise sandbox [--port 8771] [--open] [--packs DIR ...] [--decisions DIR] [--coverage FILE]
```

Open the address it prints. When the port is taken, it uses the next free one; `--port 0` picks any.

![The world at zoom 2: countries, admin 1, water, disputed areas hatched, labels in each place's language](images/sandbox-world.png)

## The first start

The page first says what it will fetch, how large it is and where it goes, and waits for **My network
is unmetered, start**. Nothing is downloaded before that, not even the release's index. Your browser
remembers the answer.

![The start screen: what will be fetched, its size and its folder](images/sandbox-start.png)

- **First** come `world-admin` (7 MB, enough to draw the world), then `world` and `world-water`,
  about 73 MB in all.
- **From zoom 5** the packs of the countries in view load by themselves, parks from zoom 7, and
  postcodes once their layer is on. Opening an answer loads its country's pack at any zoom. Chips at
  the bottom show what is loading; a failed one has a Retry button. At most 12 such packs are open
  at once, and one the map has left closes once more than 6 are.
- **Share-alike packs** (`-sa`, OpenStreetMap under the ODbL) are skipped unless `data.share_alike`
  is set. The Data tab and the country cards say where only such a pack has more detail.

The packs are kept in one private folder in the system's temporary directory,
`placewise-sandbox-<your user id>`, which the system clears. Every pack is checked against its
SHA-256 in the index before its first use in each run; a bad copy is deleted and fetched again, and
another release's packs are dropped. The release is the one your settings name (`data.index_url`).
With `--offline`, or when the index can't be reached, what is there already is used.

`--packs DIR ...` serves your own packs instead, and `--data-dir DIR` the ones installed there.
Neither asks or fetches anything.

`--decisions` defaults to placewise-data's `decisions/` beside a source checkout
([sandbox-decisions.md](sandbox-decisions.md)). `--coverage` replaces the release's own coverage
report. [sandbox-rendering.md](sandbox-rendering.md) is about building the page and what the server
serves.

## How it works

Everything runs in the page. The wasm engine (the npm package `placewise`, [wasm.md](wasm.md))
runs in a Web Worker and reads the served packs with HTTP Range requests. It answers the lookups,
the search and the names, and it makes the map's vector tiles (MVT) itself. Packs join and leave the
engine while you use it: the page never reloads, and an answer made before a change is dropped or
made again. The tiles come:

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

## Using the map

The map fills the window. The search box floats over it, the worldview control is at the bottom
right, and the tabs (Explore, Layers, Data, Places, Decisions) open a drawer that starts closed. On a
phone the tabs are at the bottom and the drawer comes up from there. The page follows your system's
light or dark colours; **Theme** switches them.

**Click an area** to zoom to it and open its card. Areas light up under the pointer. A click means
the smallest area that is large enough to aim at, so France from afar, then a region, then a
department, a district or a park. The card has the place's kind, id and codes, its source and
licence, the worldviews that see it otherwise, its names, the other areas at that spot, and a
breadcrumb whose steps lead back out. The map never zooms out on a click.

![Cher's card: its breadcrumb, id, source and licence](images/sandbox-card.png)

**Double-click** (or press Enter for the middle of the map) to resolve the exact point. The answer shows:

- its label, then every field (country, admin 1, admin 2, city, locality, postcode, time zone,
  regions, water, airport, nearby places, the disputed area, the worldview rule) with its place id,
  the pack layer that answered, and that layer's sources with their licences. A share-alike source
  (ODbL) is marked in purple. Hover a source for its name, licence and credit;
- **each view's answer side by side**: de facto, then every one of the 31 worldviews that gives a
  different country, admin 1, admin 2, disputed area, water or decision. The views that agree with
  de facto are listed under the table. A view's button switches the map to it;
- every decision id, linked to the Decisions tab, with its computed status (approved, expired,
  proposed);
- **names in every language**: for each place in the answer, every name the names tables hold,
  with its language tag, kind (official, short, alternate, ...) and source;
- the answer as JSON.

![Srinagar, in English: every field with the layer that answered and its sources' licences](images/sandbox-inspector.png)

![Aksai Chin: de facto, India's and Taiwan's answers side by side, the views that agree, and China's names in every language with their sources](images/sandbox-inspector-views.png)

**Worldview.** Pick one by its full name at the bottom right. The disputed areas and the borders a
view moves are drawn again and the map relabelled. A disputed area has thin grey hatching where the
view agrees with who administers the ground, and broad orange hatching leaning the other way where it
differs.

**Compare** shows a second worldview right of a divider. Drag the divider, or focus it and use the
arrow keys (Shift for larger steps). The two maps move together.

![Kashmir: de facto left of the divider, India's view right of it](images/sandbox-compare.png)

**Search.** Type a place's name: suggestions come as you type, near the map's middle first. Arrow
keys move through them, Enter picks one (or searches in full), and the map flies there and resolves
it. `/` focuses the search box.

![Suggestions for "Kyoto"](images/sandbox-search.png)

**Areas.** Under **Look up a whole area** in the Explore tab, Draw box, Draw polygon and Area of the
view answer an area as a whole ([area-lookup.md](area-lookup.md)): the fields that are the same at
every point of it, with their sources, and the fields that straddle it. Drag for a box; click a
polygon's vertices and double-click, press Enter or click the first vertex to close it (Backspace
takes one back, Escape stops).

**Links.** The address holds what you see, so it can be copied: the place
(`#lat=..&lon=..&z=..`), the worldview and the compared one (`&wv=IN&vs=CN`), the language
(`&lang=ja`), an area (`#area=south,west,north,east` or `#area=p:lon lat,lon lat,...`), a place from
the Places tab (`#ql=<name>`) or a decision (`#decision=<id>`).

## The tabs

**Explore** holds the open card or answer, the area tools and a six-step guided tour.

**Layers** has a switch per kind of layer and the language of the labels: `local` (each place in its
own, the default), English, or any language a names pack or the names tables cover. The last
section lists every layer of the open packs, with its feature count and the zoom it starts at.
The switches are remembered in the browser. Postcodes, towns, metro areas, time zones, airports and
notable places start switched off.

![New York with postcodes switched on in the Layers tab](images/sandbox-layers.png)

![Europe labelled in Japanese](images/sandbox-language-ja.png)

**Data** shows what the release covers, from its coverage report
([pack-format.md](pack-format.md)):

- **Coverage**: the map coloured by how deep each country's administrative levels go, or by the
  share of its people whose postcode is answered or whose city has a name in a local language or in
  English. Every map has a legend and a table. Click a country, or find it in the table, for its
  card: the share of its people each field answers, its names, and its known gaps. European park
  outlines are among those: their source was down when 2026.12 was built;
- **Packs**: every pack of the release, its size, and whether it is open, on your machine, or needs
  the share-alike setting;
- **Sources**: each source's licence, the day it was retrieved, and the packs that use it;
- **Trace**: how the last answer was found, step by step.

![How deep each country goes, and the country table](images/sandbox-coverage.png)

![Russia's card: what is answered, and what is known to be missing](images/sandbox-country.png)

**Places** lists the contested and odd places of the v0.3.0 plan's Track E: Kashmir, Aksai Chin and
the Himalayan borders, the SARs and Taiwan's islands, the South and East China Seas, Crimea and
occupied Ukraine, Kosovo, Cyprus, the Caucasus, Israel and Palestine, Western Sahara, the African
triangles, the Falklands, Essequibo, the enclaves and exclaves, the antimeridian and the poles, and
the waters around the mainland US. Each opens its region and resolves its point under every view.

![Kalapani under Nepal's view: the area Nepal and India both claim, and each view's answer](images/sandbox-quicklink-kalapani-np.png)

**Decisions** is the decision register's review panel ([sandbox-decisions.md](sandbox-decisions.md)):
every entry with its computed status, codes and ids with their full names on hover, and
`#decision=<id>` links that fly to the entry's region.

![Decision 0014, Crimea](images/sandbox-decision.png)

## Keyboard and accessibility

- Tab reaches the skip link, the map, the search box, the tabs, the open drawer and the worldview
  control. Escape closes the drawer.
- On the map: arrow keys pan, `+` and `-` zoom, Enter resolves the middle.
- The divider between two worldviews is a slider: arrow keys, Shift and an arrow, Home and End.
- The search box is an ARIA combobox; a tab's button says whether its panel is open; the answer, the
  downloads and the page's state are live regions; every table has a caption or label.
- Nothing is told by colour alone: hatching differs in direction and width as well, and every
  coverage map has its table. Motion is dropped when your system asks for less of it.
- `/` focuses search; on a decision entry, `p` and `n` step through the register.

## Performance (UC4)

UC4's budgets ([use-cases.md](use-cases.md)) for the Sandbox over `world-admin` of the 2026.12 dry
run, measured with `pnpm uc4` (`web/sandbox/scripts/uc4.mjs`, Playwright, headless Chromium,
1280×800, Linux) on 2026-12-20. The machine was busy (load 15 on 16 cores, three runs) and headless
Chromium draws in software; at a load of 40–46 the same lookups took 438–643 ms.

| Budget | Target | Measured |
|---|---|---|
| first lookup after page load | ≤ 300 ms | **119 and 245 ms** from the double-click to the answer, 1,317 ms in the first run; the engine's own share 9–49 ms |
| data before first paint | ≤ 10 MB | **8.2 MB** in all: 3.1 MB of pack, the rest the page, MapLibre and the wasm module |
| tab memory | ≤ 250 MB | renderer PSS **252–297 MB** after first paint, two lookups under all 32 views and a worldview switch |

Between the engine's answer and the one you see, the page waits for frames the map is drawing. The
page before this one, with a map of 800×800 pixels, measured 764–817 ms and 229–231 MB at a
load of 40–46, and 94–125 ms when the machine was quiet. The map now fills the window and draws twice the
tiles, which is where the extra memory goes. First paint takes 1.4–3.9 s here, a worldview switch
1.6–6.5 s until the map is idle again.

Over a whole release, a tour of ten cities around the world at zoom 7 with a lookup in each
(renderer PSS and swap, six seconds after each lookup, 1280×800, 2026-12-20, two runs of each):

| | before | now |
|---|---|---|
| after the tenth city | 885–891 MB | **297–344 MB** |
| the highest moment, New York while its tiles are made | 1,033–1,049 MB | 811–825 MB |
| the browser's GPU process after the tour | 453–492 MB | 155–181 MB |

At twice the pixel density the tour ends at 356 MB (979 before), in a 2560×1440 window at 397 MB.
Three things keep it there:

- **The engine's worker is replaced** (`engine.ts`) when it holds over 128 MB and has had nothing to
  do for three seconds. WebAssembly memory never shrinks, and the engine keeps what it has decoded:
  New York alone takes it to about 300 MB. The fresh worker opens the same packs and answers once it
  is ready; what the map or a lookup needs next is decoded again, which about doubled the engine's
  time on tiles over the tour (8 to 15 s in all).
- **MapLibre keeps 4 tiles per layer** that are out of view, not its five screens of them.
- **A country's pack closes** once more than 6 are open and the map has left it.

Reproduce:

```sh
placewise sandbox --port 8779 --packs world-admin-2026.12.pw
cd web/sandbox && pnpm uc4 http://127.0.0.1:8779
```

## Tests

- `web/sandbox/e2e/start.spec.ts` (CI's `web` job, a synthetic release served locally): nothing is
  fetched before the start button, a country's pack loads on zoom without a reload, a failed one is
  tried again, and a taken port moves the Sandbox to the next.
- `web/sandbox/e2e/map.spec.ts` (the same): click to a card and down to a district, double-click to
  an answer, the answer made again when its country's pack arrives, compare, and the tabs.
- `web/sandbox/e2e/decisions.spec.ts` (CI's `web` job, a synthetic pack): the map is drawn from the
  engine's tiles, Enter shows every field and each view's answer, a view button switches the map's
  worldview; the decision panel ([sandbox-decisions.md](sandbox-decisions.md)); with `SANDBOX_URL`,
  search over real packs.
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
- `web/sandbox/test/`: which packs the map asks for and keeps open, the boxes it zooms to, and the
  coverage steps and shares.
- `tests/service/sandbox/`: the port, the cache folder, the checksums, consent, and requests from
  other sites.
- `crates/placewise-wasm/src/tiles.rs`, `mvt.rs`: projection, clipping, the antimeridian, label
  points, the zoom choice; `placewise-canon tiles PACKS_DIR` measures tiles natively.
