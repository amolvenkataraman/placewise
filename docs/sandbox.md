# The Sandbox

The Sandbox is a local map of a whole placewise data release. Every place on it, and every
answer about it, comes from packs on your own machine. You can click down from a country to a
district, ask what placewise answers at any point under every worldview and in any language, compare
two worldviews side by side, and see what the data covers and what it lacks.

It runs on your machine only. `placewise sandbox` serves it on a loopback address (127.0.0.1 or
`::1`) and refuses any other. A public copy needs no server of placewise's at all: the page's
public build reads a release's packs as files, by range ([deploy-cloudflare.md](deploy-cloudflare.md)).
Nothing is hosted yet.

```sh
placewise sandbox [--port 8771] [--open] [--packs DIR ...] [--decisions DIR] [--coverage FILE]
```

Open the address it prints. When the port is taken, it uses the next free one; `--port 0` picks any.

![The world at zoom 2: countries, admin 1, water and rivers, disputed areas
hatched](images/sandbox-world.png)

## The first start

The page first says what it will fetch, how large it is and where it goes, and waits for **My
network is unmetered, start**. Nothing is downloaded before that, not even the release's index. Your
browser remembers the answer.

![The start screen: what will be fetched, its size and its folder](images/sandbox-start.png)

- **First** come `world-admin` (8 MB, enough to draw the world), then `world` and `world-water`,
  about 73 MB in all.
- **From zoom 5** the packs of the countries in view load by themselves, parks from zoom 7, and
  postcodes once their layer is on. Opening an answer loads its country's pack at any zoom. Chips at
  the bottom show what is loading; a failed one has a Retry button. At most 12 such packs are open
  at once, and one the map has left closes once more than 6 are.
- **Two zooms early** (from zoom 3 for the countries, from 5 for their parks) up to 4 of those packs
  are fetched ahead, after anything the map is waiting for: they are on disk by the time the map
  wants them, and only then opened. Nothing is fetched ahead when the browser asks to save data.
- **Share-alike packs** (`-sa`, OpenStreetMap under the ODbL) are skipped unless `data.share_alike`
  is set. The Data tab and the country cards say where only such a pack has more detail.

The packs are kept in one private folder in the system's temporary directory,
`placewise-sandbox-<your user id>`, which the system clears. Every pack is checked against its
SHA-256 in the index before its first use in each run; a bad copy is deleted and fetched again, and
another release's packs are dropped. The release is the one your settings name (`data.index_url`).
With `--offline`, or when the index can't be reached, what is there already is used.

`--packs DIR ...` serves your own packs instead, and `--data-dir DIR` the ones installed there.
Neither asks or fetches anything.

`--decisions` names the [decision register](#the-decision-register) to show, and `--coverage` a
coverage report in place of the release's own.

## Using the map

The map fills the window. The search box floats over it, the language and worldview controls are
at the bottom right, and the tabs (Explore, Layers, Data, Places, Decisions) open a drawer that
starts closed. On
a phone the tabs are at the bottom and the drawer comes up from there. The page follows your
system's light or dark colours; **Theme** switches them.

**Click an area** to zoom to it and open its card. Areas light up under the pointer. A click means
the smallest area that is large enough to aim at, so France from afar, then a region, then a
department, a district or a park. The card has the place's kind, id and codes, its source and
licence, the worldviews that see it otherwise, its names, the other areas at that spot, and a
breadcrumb whose steps lead back out. The map never zooms out on a click.

**Right-click** (or long-press on a touch screen) where areas lie on each other, a park on a county
in a state, to choose one: a menu lists every area under the pointer, smallest first, with what each
is, and marks the one a click opens. The tooltip says how many more are there. Arrow keys move
through the menu, Enter opens one, Escape closes it.

![Cher's card: its breadcrumb, id, source and licence](images/sandbox-card.png)

**Double-click** (or press Enter for the middle of the map) to resolve the exact point. The answer
shows:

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
  with its language tag, kind (official, short, alternate, ...) and source. A place the open packs
  have no other names for is listed greyed out, with nothing to open (the card's list likewise);
- the answer as JSON.

![Srinagar, in English: every field with the layer that answered and its sources'
licences](images/sandbox-inspector.png)

![Aksai Chin: de facto, India's and Taiwan's answers side by side, and the views that
agree](images/sandbox-inspector-views.png)

**Language.** "Names in" at the bottom right names the labels and the answers: local languages
(each place in its own, the default), your browser's locale, a common language, any a names pack
holds, or, under "Another locale or a list", any BCP 47 tag (`pt-BR`, `zh-Hant-HK`) or tags to fall
back along (`fr, en`), as the engine resolves them ([naming.md](naming.md#resolution-order)). The
names packs of each language in the list are fetched.

**Worldview.** Pick one by its full name at the bottom right. The disputed areas and the borders a
view moves are drawn again and the map relabelled. A disputed area has thin grey hatching where the
view agrees with who administers the ground, and broad orange hatching leaning the other way where
it differs.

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

**Links.** The address holds what you see, so it can be copied or reloaded: the place
(`#lat=..&lon=..&z=..`) and the point resolved there (`&pin=lat,lon`, with `&name=` for a search
result) or the card open (`&pin=lat,lon&card=<id>`, the point clicked and the area's id), an area
(`#area=south,west,north,east` or `#area=p:lon lat,lon lat,...`), a place from the Places tab
(`#ql=<name>`) or a decision (`#decision=<id>`); and with any of them the open tab (`&tab=layers`),
the Data tab's colours and country (`&color=depth&country=FR`), the projection (`&proj=globe`), the
worldview and the compared one (`&wv=IN&vs=CN`) and the language (`&lang=ja`, `&lang=pt-BR,en`).
Imagery, the layer switches and the theme stay in the browser, not the address: a link never
fetches imagery from a provider the reader didn't choose.

## The tabs

**Explore** holds the open card or answer, the area tools and a six-step guided tour.

**Layers** has the projection ([below](#projections)), imagery, a switch per kind of layer, and
a list of every layer of the open packs, with its feature count and the zoom it starts at. The
switches are remembered in the browser; **Reset** beside them puts every layer back as at first.
Postcodes, towns, metro areas, time zones, airports and notable places start switched off. **Reset
every setting**, at the end of the tab, does that and turns imagery off, the projection back to
Mercator, the language to local, the worldview to de facto, the comparison and the Data tab's
colours off, and the theme back to the system's. Imagery keys stay.

**Imagery** lays aerial or satellite imagery under the map, to check placewise's outlines against
the ground. There is none until you choose one. The fills then clear and the lines turn light, and
the provider's credit is shown at the bottom. Its tiles come from the provider over the internet, so
the provider sees the part of the map you look at; nothing else in the Sandbox leaves your machine.

| Imagery | Where, how sharp | Terms |
|---|---|---|
| Sentinel-2 cloudless 2016 (EOX) | the world, about 10 m | CC BY 4.0 |
| USGS National Map | the United States, 1 m (white outside it) | public domain |
| swisstopo SWISSIMAGE | Switzerland, 10 cm | free, no registration |
| IGN BD ORTHO | France, 20 cm | Licence Ouverte 2.0 |
| MapTiler Satellite | the world, 5 cm to 2 m | your MapTiler key; its free plan is for non-commercial use |
| Esri World Imagery | the world, 0.3 to 1 m in most places | your ArcGIS Location Platform key |

A key is typed in the Layers tab, kept in your browser, and sent only to its provider. EOX's later
Sentinel-2 years (CC BY-NC-SA) and Esri's tiles without a key are not offered: their terms don't
allow it. Apple's imagery can't be drawn by another map library.

![New York with postcodes switched on in the Layers tab](images/sandbox-layers.png)

![Europe labelled in Japanese](images/sandbox-language-ja.png)

**Data** shows what the release covers, from its coverage report
([pack-format.md](pack-format.md#index-v3json)):

- **Coverage**: the map coloured by how deep each country's administrative levels go, or by the
  share of its people whose postcode is answered or whose city has a name in a local language or in
  English. Every map has a legend and a table. Click a country, or find it in the table, for its
  card: the share of its people each field answers, its names, and its known gaps. European park
  outlines are among those: their source was down when 2026.12 was built;
- **Packs**: every pack of the release, its size, and whether it is open, on your machine, or needs
  the share-alike setting. **Fetch all** downloads every pack the release has (names packs aside)
  after what the map wants, without opening them, so nothing waits for a download; **Remove
  fetched** deletes them from the cache again (the base packs stay) and drops the tiles the page
  made, so a cold start can be measured as often as a warm one. Each says how much first. Both are
  for a Sandbox that fetches its packs; packs given with `--packs` or `--data-dir` are yours, and
  never deleted;
- **Sources**: each source's licence, the day its data is of, the day it is due for review, and the
  packs that use it. A downloaded source's day is the day it was retrieved, not the day its
  publisher last changed it; placewise's own datasets are not downloaded, and theirs is the day of
  their last change in placewise-data. The review day comes from how often the source publishes;
  one past it is marked overdue (placewise-data's
  [stale-data policy](https://github.com/amolvenkataraman/placewise-data/blob/main/docs/stale-data.md));
- **Trace**: how the last answer was found, step by step.

![How deep each country goes, and the country table](images/sandbox-coverage.png)

![Russia's card: what is answered, and what is known to be missing](images/sandbox-country.png)

**Places** lists 62 contested and odd places: Kashmir, Aksai Chin and the Himalayan borders, the
SARs and Taiwan's islands, the South and East China Seas, Crimea and occupied Ukraine, Kosovo,
Cyprus, the Caucasus, Israel and Palestine, Western Sahara, the African triangles, the Falklands,
Essequibo, the enclaves and exclaves, the antimeridian and the poles, and the waters around the
mainland US. Each opens its region and resolves its point under every view.

![Kalapani under Nepal's view: the area Nepal and India both claim, and each view's
answer](images/sandbox-quicklink-kalapani-np.png)

**Decisions** goes through the decision register: see [below](#the-decision-register).

## Projections

The map is drawn in **Mercator** by default, and can be drawn as a **globe** (Layers, Projection;
`&proj=globe`). MapLibre, which draws it, has these two (and a perspective view meant for 3D); the
engine's tiles are the same for both, so switching fetches nothing.

| Projection | Keeps | Distorts | For |
|---|---|---|---|
| Mercator | shapes and angles; north is up everywhere | sizes, more towards the poles: Greenland is drawn about as large as Africa, which is 14 times its size | a country, a city, a street: where it matters most, the distortion is nil |
| Globe | sizes and shapes as seen from space, truest in the middle of the view | towards the rim, as any view of a ball does | the world and the continents: comparing countries, disputes between them, the coverage map |
| Equal Earth (not offered) | areas exactly, on a flat map of the whole world | shapes, towards the edges | a static world map of shares and counts |

The globe turns into Mercator as it zooms in, so it costs nothing at city scale; it is the closest
the Sandbox can get to an equal-area view at world scale. **Equal Earth** (Šavrič, Patterson and
Jenny, 2018) is the defensible choice for a flat world choropleth, the Data tab's coverage map
above all, where Mercator makes northern countries look larger than they are. MapLibre can't draw
it: its tiles and its camera are Mercator's. Offering it would take a second renderer of the
world's outlines (the engine's low-zoom tiles, read and reprojected in the page), for the coverage
map and the documentation's pictures only. Until then, use the globe to compare sizes.

## The decision register

placewise-data's [decision
register](https://github.com/amolvenkataraman/placewise-data/tree/main/decisions) holds one record
per contested name or assignment. The Decisions tab goes through them on the map, so a record can be
judged by looking at the region it is about. The page only reads: approving a record is a git edit
in placewise-data, whose `decisions/README.md` says how.

![Decision 0014, Crimea](images/sandbox-decision.png)

The register served is the first of `--decisions DIR`, `$PLACEWISE_DECISIONS`, and
`../placewise-data/decisions` beside a source checkout. It needs the `index.json` that `python3
scripts/decisions.py build` writes there. Without a register the map still works.

- The list gives each record's id, title, default label and status. **Approved** holds only while
  every input is as it was approved; a record is **expired** (red) once an input changed, or a
  decision it applies is no longer approved. Hover the badge for why. A red mark means the record is
  listed under "Needs a closer look" in `INDEX.md`.
- `#decision=<id>` flies to the record's focus point and opens it: who approved it, the sources,
  datasets and decisions it depends on with what changed, its text, and a table of the views. Each
  row has the label the register expects and what the engine answers now from the packs you serve. A
  difference between the two is what the record changes.
- View codes and place ids show their full name on hover. `p` and `n` step through the records.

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

## Memory and speed

The tab takes about 250 to 375 MB with the base packs open, and about as much again at rest after
ten cities around the world. It rises to about 800 MB for a moment where a region has many parks and
counties, as around New York. That is over the 250 MB that [UC4](use-cases.md#uc4-browser-and-wasm)
allows: the map fills the window and draws many tiles ([benchmarks.md](benchmarks.md#browser)).

Three things keep it from growing. MapLibre keeps 4 tiles per layer that are out of view. The page
keeps the tiles the engine made, up to 24 MB of the world's (zoom 6 and below) and 12 MB of the
rest, so a trip into a city and back out draws the world again without the engine. And when the
engine's worker holds over 128 MB and has had nothing to do for three seconds, a fresh one with the
same packs replaces it: WebAssembly memory never shrinks, and the engine keeps what it has decoded.
What the map needs next is then decoded again.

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
beyond the loopback server, unless you choose imagery: its page policy allows those hosts only.

Each layer has its own source, so a hidden layer costs nothing. Its first zoom is chosen per layer
from its density: a tile at that zoom holds at most about 250,000 vertices or 600 points in 97% of
cases. Above zoom 14 the zoom-14 tiles are scaled up.

If the engine can't start, or with `?engine=http`, the Python engine behind `/v1` answers lookups
instead and the map has no tiles.

**The tiles.** `Engine.tileLayers()` lists the drawn layers, and `Engine.tile(z, x, y, options)`
makes one tile: the geometry of the layers asked for, or their labels. The page reads them through
the `pw:` protocol, `pw://geo/<key>/{z}/{x}/{y}` and `pw://labels/{z}/{x}/{y}?wv=&lang=&layers=`.
The worker takes the page's questions first, then label tiles, then geometry tiles, newest first,
and drops a tile the map no longer needs. The page keeps what the worker made in two tiers that
each drop the tile used longest ago: the world's tiles (zoom 6 and below) apart from the rest, so a
city's never push them out. Label tiles are dropped whenever the open packs change, since a pack
that joins can name a place anew. `crates/placewise-wasm/src/tiles.rs` documents the
choices, and `placewise-canon tiles PACKS_DIR` measures tiles natively.

**The server** answers only requests addressed to localhost, against DNS rebinding. Its two `POST`
paths also need the page's own `Origin` and a JSON body, which no other site can send.

| Path | What |
|---|---|
| `/` | the page |
| `/sandbox/state` | whether the user agreed to fetching, the folder, what starting fetches, and each pack's state (queued, checking, fetching, ready, failed, refused) |
| `/sandbox/catalog` | every pack of the release (kind, countries, what it needs, size, layers, sources) and the sources' registry entries |
| `POST /sandbox/start` | the user agreed: read the index, then fetch the base packs |
| `POST /sandbox/packs` | `{"names": [...], "retry": false, "ahead": [...]}`: the packs the map wants next, then those to fetch ahead of it, in place of those asked for before and not begun; a pack fetched ahead is marked `"ahead": true` until it is ready |
| `/packs/index.json` | the packs ready to read, with their layers and sources, and the world pack's country names |
| `/packs/<name>/<file>` | a pack's files, by HTTP Range |
| `/decisions/<file>` | the decision register, read-only |
| `/coverage/report.json` | the coverage report; 404 until the index is read |
| `/v1/...` | the HTTP API ([self-hosting.md](self-hosting.md#the-api)) |

## Building it

`web/` is a pnpm workspace: `web/core` is the npm package, `web/map` the map (`@placewise/map`, private:
the engine's worker, the MapLibre view of its tiles, their styles, colours and cache, which packs a
view needs, and area drawing, with no page UI), and `web/sandbox` the page (Vite, TypeScript, React and Tailwind, in the look of the placewise
map app). Node is pinned in `.node-version`, pnpm in `web/package.json`.

```sh
cd web && pnpm install && pnpm --filter placewise build:wasm && pnpm build
```

That needs the tools of [wasm.md](wasm.md#build), and writes `src/placewise/service/sandbox/web/`,
which is not in git. Build it before a wheel, which ships it. Without it `placewise sandbox` stops
and says how to make it. `mise run sandbox` does all of it
([CONTRIBUTING.md](../CONTRIBUTING.md#the-sandbox)). `pnpm dev` in `web/sandbox` runs Vite against a
running `placewise sandbox`.

`pnpm build:static` in `web/sandbox` makes the public build in `web/sandbox/dist/static/`: the same
page with no server behind it, which reads static files and fetches and deletes nothing.
`python -m placewise.tools.sandbox_site` writes the data files it reads, and `web/deploy/cloudflare`
puts both on Cloudflare ([deploy-cloudflare.md](deploy-cloudflare.md)).

## Tests

`pnpm smoke` in `web/sandbox` runs the browser tests over synthetic packs, and `pnpm test` the
page's unit tests (in `web/map`, the map's; in `web/deploy/cloudflare`, the public site's Worker);
CI's `web` job runs them all. The smoke tests include the public build (`e2e/static.spec.ts`), so
run `pnpm build:static` first. `pnpm requests [URL]` counts what a scripted visit reads. With `SANDBOX_URL=http://127.0.0.1:8771` the smoke test
runs against a Sandbox you started over real packs.

CI's `sandbox-quicklinks` job clicks all 62 places of the Places tab and checks the page's answer
under every view against the Python engine's
([worldviews.md](worldviews.md#per-view-expectations)):

```sh
placewise sandbox --port 8771 --packs <world pack> <world-water pack>
cd web/sandbox && SANDBOX_URL=http://127.0.0.1:8771 SANDBOX_QUICKLINKS=1 pnpm exec playwright test e2e/quicklinks.spec.ts
```

`tests/service/sandbox/` covers the server: the port, the cache folder, checksums, consent, and
requests from other sites.
