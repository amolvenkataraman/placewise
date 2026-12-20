# Changelog

0.3.0 follows 0.1.0a2. There was no 0.2.0 release.

## 0.3.0 (unreleased)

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
- `Place.type`, such as "county" or "census division".
- `Result.admin3`, with OpenStreetMap's share-alike packs, which are off until you opt in
  ([docs/share-alike.md](docs/share-alike.md)).
- **Area lookup.** `lookup_area` gives what is the same all over a box or polygon, and names what is
  not ([docs/area-lookup.md](docs/area-lookup.md)).
- **Worldviews from data.** Every contested answer names the decision behind it in
  `sources["worldview"]`. `Disputed` gains `decision` and `names`
  ([docs/worldviews.md](docs/worldviews.md)).
- The nautical time zone at sea.

**Search**

- A place is found by any of its names, in any language of the installed packs.
- `placewise.outline`, `Entity.geojson` and `placewise.io.to_geojson` give outlines as GeoJSON.
- `Geocoder.suggest` and `Geocoder.parse`.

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
- **Mirrors.** `data.mirrors` and `--mirror` name copies to try first. Each copy is checked against
  the index's SHA-256.
- **Provenance.** `placewise data verify --provenance` checks installed packs against their
  release's signed manifest ([docs/determinism.md](docs/determinism.md#attestations)).

**Clients**

- **npm.** `placewise` runs the same engine in the browser and Node ([docs/wasm.md](docs/wasm.md)).
- **Rust.** The `placewise` crate has a typed `Geocoder` ([docs/rust-api.md](docs/rust-api.md)).
- **Sandbox.** `placewise sandbox` shows the installed packs on a local map
  ([docs/sandbox.md](docs/sandbox.md)).
- **HTTP.** `Client` has every method a `Geocoder` has; the server gains `/v1/lookup_area` and
  `/v1/parse`, and `near`, `altitude_m` and `languages` on lookups.
- The same answers, bit for bit, on every platform ([docs/determinism.md](docs/determinism.md)).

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

- **Contested places** follow the register: every disputed area is flagged, Scarborough Shoal,
  Abyei, the Spratly Islands and Bir Tawil answer no country, and disputed seas have both names by
  default. The `TW` view answers as by default outside Taiwan
  ([docs/deviations.md](docs/deviations.md#worldview-20)).
- **English names** of 24,089 features changed, mostly from local spellings to English ones
  ([docs/deviations.md](docs/deviations.md#english-names-in-030)).
- **Airports**: "at" reaches 2.5, 1 or 0.5 km by the airport's size; it was 2 km for all.
- **Mirrors** you choose are tried before the index's own address.
- **`placewise data update` and `install`** replace a pack built again under the same version.
- **Wheels** are one per platform for every CPython from 3.10, on Linux, macOS and Windows. Building
  from source needs a Rust toolchain. The wheel's licence is `(Apache-2.0 OR MIT) AND CC-BY-4.0 AND
  Unicode-3.0`, for the data tables in it.
- `placewise[geodesic]` is empty: exact geodesics are built in.
- 0.1.x stays on data 2026.11.1 and keeps working. Newer data needs 0.3.0.

### Fixed

- Longitude 180 answers as -180. It was outside every country.
- A point near a border gets its own country's nearest postcode (#40).
- Points in Western Sahara have their city (#35).
- French Guiana, Guadeloupe, Martinique, Réunion, Mayotte, Svalbard, Christmas Island and the Cocos
  Islands have their postcodes (#45).
- Small islands beyond every state's waters (the Aleutians, Maine, Nunavut) raised `KeyError` (#29).
- A point exactly on a shared border belongs to one side, the same on every platform.
- In auto mode without a network, a lookup that needs a missing pack answers with what is installed.
  It raised `DownloadError`.
- `load_settings` no longer shows the process's environment in `help()`.
