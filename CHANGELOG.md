# Changelog

0.3.0 follows 0.1.0a2. There was no 0.2.0 release.

## 0.3.0 (unreleased)

Release candidates are on GitHub (wheels, sdist, npm package), on npm under the `next` tag, and on
crates.io. PyPI gets final versions only.

The engine is now compiled Rust, shared by Python, Rust and the browser. Names come in local
languages, contested places answer by a reviewed register, and data downloads by region. Lookups
with every pack are about ten times faster than in 0.1.0a2 and take a quarter of the memory
([docs/benchmarks.md](docs/benchmarks.md)).

Upgrading: read [Breaking changes](#breaking-changes) below, and
[docs/deviations.md](docs/deviations.md) for every answer that changes and why.

### Added

**Names and places**

- **Local names.** `Place.name` is the name people there use, `Place.name_en` the English one,
  `Place.names` every name known. `languages=` on every lookup and search, or `names.languages` in
  the settings, asks for others ([docs/naming.md](docs/naming.md#names-in-local-languages)).
- **Counties and districts worldwide.** `Result.admin2` answers for about 170 more countries, beside
  the US, Canada and India, from packs by region.
- **Towns by their borders.** Where a pack marks a country's municipalities, `locality` and `city`
  are the town whose borders hold the point, not the best-scoring town near it or an urban outline
  that crosses its limits. Towns and postcode areas drawn from open addresses, where no official
  borders exist, say so: rule `derived` in `sources`, and `Match.derived`, with `Match.accuracy`
  where they were measured. A smaller place inside the town is the `sublocality`, and leads the
  label where the point answered it before ("Göreme, Nevşehir, Türkiye"). A town that is only a part
  of its city is followed by it ("Sumur Bandung, Bandung, Jawa Barat, Indonesia"). Islands the world pack
  doesn't draw take their country from the unit that holds them. Data without such units answers as
  before ([docs/naming.md](docs/naming.md#municipal-units)).
- **States by their borders.** Where a pack holds a country's official states or provinces, they decide
  `admin1` in place of Natural Earth's line, which is off by a kilometre and more. The state keeps its
  id and names, `sources["admin1"]` names the layer, and data without such units answers as before
  ([docs/naming.md](docs/naming.md#official-states)).
- **`Result.label_parts`**: the names a label is made of, smallest place first, each with its field,
  for a layout of your own ([docs/naming.md](docs/naming.md#the-parts-of-a-label)).
- `Place.type`, such as "county" or "census division".
- `Result.admin3`, with OpenStreetMap's share-alike packs, which are off until you opt in
  ([docs/share-alike.md](docs/share-alike.md)).
- **Area lookup.** `lookup_area` gives what is the same all over a box or polygon, and names what is
  not ([docs/area-lookup.md](docs/area-lookup.md)).
- **Worldviews from data.** Every contested answer names the decision behind it in
  `sources["worldview"]`. `Disputed` gains `decision` and `names`
  ([docs/worldviews.md](docs/worldviews.md)).
- The nautical time zone at sea.
- `zh-Hant` and `zh-Hans` fall back to each other before a local language.

**Search**

- A place is found by any of its names, in any language of the installed packs.
- `Entity.disputed`: who disputes the ground at the result's point, as a lookup there says.
- `placewise.outline`, `Entity.geojson` and `placewise.io.to_geojson` give outlines as GeoJSON.
- `Geocoder.suggest` and `Geocoder.parse`.
- **Retired ids are redirected**, from the data release after 2026.12.1 (2026.12.1's packs carry
  no table, so nothing is redirected with them). `get()` of an id a release retired answers its
  successor and says so in `Entity.redirected_from`; an id with no successor is not found, with the
  reason. An override rule naming one applies to the successor, and `explain()` lists it under
  `redirected`. The first table maps India's `lgd:` ids of data 2026.11.1 to 2026.12's, until 2027.12
  ([docs/overrides.md](docs/overrides.md#retired-ids)).
- A number is a postal code first, and takes a context: "75007, France".
- From the data release after 2026.12.1, each name in a pack's search index says the languages it
  is a name in and the script it is written in (`NameIndex.languages`), which search will match by.
  Older packs read as before
  ([docs/pack-format.md](docs/pack-format.md#each-entrys-languages-and-script)).

**Data**

- **Packs by region.** Auto mode fetches the pack that covers the point: `western-europe` for a
  point in Germany, `jpn-postal` for one in Japan. `placewise data plan --regions … --languages …`
  shows what a set of regions and languages needs, and `placewise data install` takes the same
  options ([docs/data.md](docs/data.md)).
- **One file per pack.** Data 2026.12 on is published as `.pw` files, read in place or by HTTP range
  ([docs/pack-format.md](docs/pack-format.md)). `data.storage` keeps them compressed or inflated.
  Pack directories up to 2026.11.1 still open.
- **One address for a release.** `data.index_url` takes a release's URL, a local directory, or an
  `index-v3.json` alone
  ([docs/self-hosting.md](docs/self-hosting.md#one-address-for-a-whole-release)).
- **Coverage report.** Each release carries `coverage-<version>.json`: how deep each country goes,
  the names it has and what is known to be missing.
- **Credits in the index.** `index-v3.json` has the title, licence, credit line and notice of every
  source ([docs/pack-format.md](docs/pack-format.md#index-v3json)).
- **European park outlines return**, from the data release after 2026.12.1: 13,473 parks in 36
  countries, carried over from 2026.11.1 while the EEA's server is down
  ([docs/parks.md](docs/parks.md#europe-eur-parks)).
- **Mirrors.** `data.mirrors` and `--mirror` name copies to try first. Each copy is checked against
  the index's SHA-256.
- **Updates download only what changed.** A release lists every pack with the release it was
  published in and its `path` under a mirror's base (`2026.12.1/world-2026.12.1.pw`), so an update
  fetches the packs that changed and keeps the rest; packs of several releases that one index lists
  are read as one set, and `data.pin` names a release, holding each pack at the version its index
  lists, kept in the data directory's `sets/` so a newer cached index doesn't move it. A mirror holds `<base>/<version>/` for each release and `releases.json`, every
  release with its schema and index. A path can't leave the mirror: a scheme or host, `..`, a
  backslash, a query or an empty segment is refused
  ([docs/pack-format.md](docs/pack-format.md#sets-of-several-releases),
  [docs/self-hosting.md](docs/self-hosting.md#hosting-a-mirror)).
- **A mirror's base follows its newest release.** A base address in `data.index_url` or
  `data.mirrors` (the directory above its releases, or a URL naming `releases.json`) reads
  `releases.json` and takes the newest release whose schema the store reads; without one it reads
  `index-v3.json` beside the address, as before. An address naming one release stays on it. The
  default address stays data 2026.12.1's until a published release carries `releases.json`
  ([docs/pack-format.md](docs/pack-format.md#releasesjson)).
- **Provenance.** `placewise data verify --provenance` checks installed packs against their
  release's signed manifest ([docs/determinism.md](docs/determinism.md#attestations)).

**Clients**

- **npm.** `placewise` runs the same engine in the browser and Node ([docs/wasm.md](docs/wasm.md)).
  `engine.setPacks()` changes the packs of a running engine.
- **Rust.** The `placewise` crate, on crates.io, has a typed `Geocoder`.
  `placewise-world-admin` is an 8 MB pack of countries and states to compile into an application,
  and `placewise_store::Sources` gives the credits to show
  ([docs/rust-api.md](docs/rust-api.md)).
- **Sandbox.** `placewise sandbox` is a local map of a whole data release. Click down from a country
  to a district, double-click to see what placewise answers at a point, compare two worldviews side
  by side, and see what the data covers in each country. It asks before it downloads, and fetches a
  country's detail as you zoom in, two zooms before it needs it. Zooming back out redraws from the
  page's own tiles. Satellite or aerial imagery under the map, off until chosen, checks outlines
  against the ground. The address keeps the point or card open, the tab, the data view and the
  projection, so a link or a reload shows the same; a right-click chooses among the areas under the
  pointer; names can be in any locale or a list of languages; the map can be a globe; settings
  reset one by one or all at once; and every pack can be fetched, or removed to measure a cold start,
  at once. Each source shows the day its data is of (retrieved, or for placewise's own data last
  edited) and the day it is due for review, which a data release is held to
  ([docs/sandbox.md](docs/sandbox.md)). Its public build needs no server: a release's packs
  as files and ranges, ready for Cloudflare's Workers Paid plan, with the cost and threat model in
  [docs/deploy-cloudflare.md](docs/deploy-cloudflare.md).
- **HTTP.** `Client` has every method a `Geocoder` has; the server gains `/v1/lookup_area` and
  `/v1/parse`, and `near`, `altitude_m` and `languages` on lookups.
- The same answers, bit for bit, on every platform ([docs/determinism.md](docs/determinism.md)).
- **`llms.txt`** at the repository's root gives an LLM or coding agent the docs to read and the
  rules for using placewise correctly ([llmstxt.org](https://llmstxt.org)).

### Breaking changes

| What | Before | Now | What to do |
|---|---|---|---|
| Names | English or mixed | local, with packs that carry names | `languages=["en"]`, or `names.languages = ["en"]` |
| `Geocoder()`, `Store()` | the shipped defaults | your settings, as `placewise.lookup` reads them | `settings=Settings()` for the defaults |
| `near=False` | listed the water beside a point | doesn't | leave `near` on to have it |
| Worldviews `UN`, `WB` | accepted | refused: their data was empty | the default view |
| `constants.worldviews`: `DE_FACTO_UNITS`, `UNFLAGGED_HOLDERS`, `VIEW_UNITS`, `VIEW_ADMIN1`, `VIEW_AREA_NAMES` | tables | gone: the answers are data | `Result.disputed`, `sources["worldview"]` |
| `find(state=)` | a filter | gone | `admin1=`, the same filter |
| `Result`'s fields by position | | `admin3` after `admin2` | pass and read fields by name |
| `NearSettings` by position | | `airport_large` before `notable_urban`, `airport_scheduled` last | pass fields by keyword |
| `LabelSettings(template=)` | any `str.format` syntax | `{field}`, `{{` and `}}` only | format the label from the Result's fields |
| `Geocoder.cities`, `.timezones`, `.naming`, `.notable`, `.parks`, `.postal`, `.towns`, `.water` | steps of the old engine | gone | the Result's fields |
| `Search.indexes` | each pack's name index | gone | `Pack.names` |
| `PointIndex(cell_deg=)` | the grid's cell size | checked and ignored | drop it |
| Tuning constants of the old engine: `constants.packs.POINT_CELL_*`, `REFINE_*`, most of `constants.store` | numbers | gone; `constants.lookup.AIRPORT_AT_KM` is a dict by airport size | |
| `geo.along_track` | never negative | negative behind point 1 | `abs()` |
| `geo` grids and cells | computed past their limits | `ValueError`: UPS outside the polar caps, MGRS finer than 1 m, geohashes over 12 characters, zooms over 30 | |
| `geo.parse` | read the digits of any text | `ValueError` for text that is no coordinate | `placewise.find` or `parse_location` |
| `geo.haversine`'s relatives given a point that is nowhere | a number | NaN | |

**India's ids** change with data 2026.12. The Local Government Directory's terms don't allow its
use, so states and districts are now built from India Post's PIN areas
([packbuild/docs/packs.md](packbuild/docs/packs.md#india-pack)). Map the ids you stored:

| Feature | Up to 2026.11.1 | From 2026.12 |
|---|---|---|
| state | `lgd:state:29` | `iso:IN-KA` |
| district | `lgd:district:525` | `indiapost:district:IN-KA:bengaluru-urban` |
| city | `lgd:ulb:<code>` | the GeoNames city, `geonames:<id>` |
| neighbourhood | `indiapost:<pin>:<office>` | none |
| PIN area, post office | `pin:560001`, `indiapost:<pin>:<office>` | unchanged |

56 districts created since India Post's list answer as the district they came from. India has no
city outlines for now.

### Changed

- **Labels in Chinese and Japanese** are written as their addresses are, largest place first with
  nothing between: 日本東京都, not "東京都, 日本". On water, a name in another language than English
  stands alone ("北冰洋", not "On the 北冰洋"). Ground that only a disputed area names has its name as
  the label ("Scarborough Shoal").
- **Errors carry no coordinates.** A bad point is named by its position in the call, so a log of
  errors holds no one's location.
- A pack given twice is refused; it answered twice in `near` and in search.
- **Contested places** follow the register: every disputed area is flagged, Scarborough Shoal,
  Abyei, the Spratly Islands, Bir Tawil, Rockall, Bassas da India, Perejil and Hans Island answer
  no country, and disputed seas have both names by default. An area's record decides at sea too:
  the water around Bassas da India is no country's, and Matthew and Hunter Islands answer New
  Caledonia 70 km from its coast. The `TW` view answers as by default outside Taiwan
  ([docs/deviations.md](docs/deviations.md#worldview-20)).
- **English names** of 24,089 features changed, mostly from local spellings to English ones
  ([docs/deviations.md](docs/deviations.md#english-names-in-030)).
- **Hong Kong, Macao and Taiwan under `CN`** keep their own cities: Sheung Shui is "Fanling, Hong
  Kong, China", not Shenzhen's.
- **Search**: a city's former name comes before a state's, so "Mysore" is Mysuru, not Karnataka.
- **Country aliases**: "Taiwan, Province of China" and "Falkland Islands (Malvinas)" still find the
  place, and are no longer listed in `aliases`.
- **Labels** no longer name an admin 1 that is the whole country in English beside the country in
  another language: "南极洲", not "Antarctica, 南极洲".
- **Park and forest labels.** In a national forest or grassland and in no town, the label names the
  forest: "Eldorado National Forest, California, United States" 18 km east of Pollock Pines, where
  it named Pollock Pines. In a town, or within 5 km of one, the town keeps its label (South Lake
  Tahoe, Mammoth Lakes). A park's label names a town only where the point is in it or within 5 km
  of it: "Yosemite National Park" in the backcountry, not "Yosemite Valley, Yosemite National Park"
  24 km from the valley ([docs/deviations.md](docs/deviations.md#park-and-forest-labels)).
- **Airports**: "at" reaches 2.5, 1 or 0.5 km by the airport's size; it was 2 km for all.
- **Batches twice as fast on first use.** `lookup_many` looks up its points in map order, so a
  compressed pack decodes each part of its file once instead of again for later points that need it.
  10,000 points near US and Canada cities ran at 1,180 points/s cold instead of 605, with the same
  answers ([docs/naming.md](docs/naming.md#batches)).
- **Less memory for the names of cities and notable places.** A compressed pack decodes the parts
  of its names tables that lookups read instead of the whole tables: about 35 MB less per process
  (Rust heap after the first lookup 158 → 125 MB with every 2026.12.1 pack; peak 283 → 246 MB for
  lookups around Toronto), with the same answers
  ([docs/pack-format.md](docs/pack-format.md#opening)).
- **Mirrors** you choose are tried before the index's own address.
- **`placewise data update` and `install`** replace a pack built again under the same version.
- **Wheels** are one per platform for every CPython from 3.10, on Linux, macOS and Windows. Building
  from source needs a Rust toolchain. The wheel's licence is `(Apache-2.0 OR MIT) AND CC-BY-4.0 AND
  Unicode-3.0`, for the data tables in it.
- `placewise[geodesic]` is empty: exact geodesics are built in.
- 0.1.x stays on data 2026.11.1 and keeps working. Newer data needs 0.3.0.

### Fixed

- `get()` finds every place in the open packs by its id, in every client. It found only those
  search finds, and missed 399,001 ids of data 2026.12.1: postcodes' second points, India's
  pieces only its view puts in India (`pin:194401#india-view`, the postal id a lookup in Gilgit
  gives in India's view), world-towns' outlines and the disputed areas. Time zones and country
  facts are no places, and Natural Earth's unnamed admin-1 slivers no admin1: `get()` finds none
  (#61).
- Every disputed area is found by its name, from the data release after 2026.12.1: "Rockall" found
  Rockwall, Texas, "Golan Heights" Rowland Heights and "Bassas da India" nothing. With data
  2026.12.1, 55 of the 99 areas are found only through a place inside them, or not at all
  ([docs/worldviews.md](docs/worldviews.md#known-gaps)).
- Longitude 180 answers as -180. It was outside every country.
- Natural Earth's unnamed admin-1 slivers are no admin1; they were named by their id
  ("ne:VEN+99?, Venezuela" on Bird Island).
- A point near a border gets its own country's nearest postcode (#40).
- Points in Western Sahara have their city (#35).
- French Guiana, Guadeloupe, Martinique, Réunion, Mayotte, Svalbard, Christmas Island and the Cocos
  Islands have their postcodes (#45).
- Small islands beyond every state's waters (the Aleutians, Maine, Nunavut) raised `KeyError` (#29).
- `Geocoder(packs=[...])` takes the packs in any order.
- "75007, France" finds the postcode. It found nothing.
- A point exactly on a shared border belongs to one side, the same on every platform.
- In auto mode without a network, a lookup that needs a missing pack answers with what is installed.
  It raised `DownloadError`.
- `load_settings` no longer shows the process's environment in `help()`.
