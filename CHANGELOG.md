# Changelog

## Unreleased (0.3.0)

### Ready to try before it is out (#48)

- **A new Sandbox.** A full-window map that works on a phone and in dark colours. Click an area to
  zoom to it and open its card, double-click to resolve the exact point, compare two worldviews
  side by side, and see what the data covers and lacks for every country. The detail of the
  countries in view loads by itself. docs/sandbox.md.
- **`placewise sandbox` asks before it downloads** (behaviour change). Without `--packs` it served
  the installed packs; now it fetches the configured release into a private temporary folder, once
  you agree in the page. `--data-dir DIR` serves the packs installed there. A taken port moves it to
  the next free one.
- **Data releases carry `coverage-<version>.json`**, how deep each country goes, the names it has and
  what is known to be missing, listed under `files` in index-v3.json. docs/pack-format.md.
- **npm: `engine.setPacks()`** changes an engine's packs without opening the kept ones again.
  docs/wasm.md, "Changing packs".
- **One address for a release.** `data.index_url` (`PLACEWISE_INDEX_URL`, `--index-url`) takes a
  release's URL, a local directory, or an `index-v3.json` alone, whose `mirrors` (GitHub's page for
  that release first) say where the packs are. docs/self-hosting.md, "One address for a whole release".
- **`Geocoder()` and `Store()` read your settings** (behaviour change): placewise.toml and
  `PLACEWISE_*`, as `placewise.lookup` and the CLI do. They used the shipped defaults, so a
  `Geocoder()` in locked mode still downloaded. `settings=Settings()` is the old behaviour.
- **A pack built again under the same version is replaced** by `placewise data update` and
  `install`, which compare its SHA-256 with the index's. It was taken as up to date.
- **Longitude 180 answers as -180.** They gave different countries, time zones or seas. The result
  keeps the longitude asked for.
- **Fixed:** mirrors, yours and the index's, were forgotten once the index was cached, so auto mode
  tried one host only.
- **Fixed:** after changing `data.index_url`, auto mode planned from the old address's cached index
  for up to a week.
- **Fixed:** `placewise sandbox` without its web files downloaded the world pack before saying so;
  wheels now have the web files.
- **Fixed:** an area on a lake was labelled with the land around it ("Hamlin, New York" for a tile of
  Lake Ontario). It reads "On Lake Ontario", as its points do, also after an override renames
  something there.
- **Fixed:** with world-water installed, an area at sea had every field straddle and no label.
- **Rust:** library crates no longer turn on serde_json's `preserve_order`. `Geocoder::set_overrides`
  takes JSON text, since rules apply in the order they are written in. `LookupOptions::label` sets
  how labels are composed.
- **Packs come in any order.** `Geocoder(packs=[...])` with India's pack before `world` failed
  ("layer "cities" is not a point layer"): the world pack is now read first wherever it is given, in
  Python, Rust and the browser.
- **The credits travel with the index.** `index-v3.json` has a `sources` object: title, licence,
  credit line and notice of every source its packs use. `placewise_store::Sources` gives those of
  the packs an application installed. docs/rust-api.md, "Credits".
- **Rust crates on crates.io**: `placewise` and the crates below it, and `placewise-world-admin`,
  the 8 MB pack of countries and admin-1 units to compile into an application. `placewise::VERSION`.
- **Release candidates** are on GitHub (wheels, sdist, npm package), npm's `next` tag and crates.io;
  PyPI gets final versions only. They read data release 2026.12's own address.
- Unreleased builds call themselves 0.3.0.dev0.

### Names and search (#48)

- **A number is a postal code first.** "75007" answers the codes before the arrondissement GeoNames
  also calls that, and "75007, France" finds the code (it found none).
- **A city's former name comes before a state's**: "Mysore" is Mysuru, not Karnataka.
- **A view that merges a territory keeps its cities** (decision 0055): under `worldview="CN"` Sheung
  Shui is "Fanling, Hong Kong, China", not Shenzhen's.
- **ISO's "Taiwan, Province of China" and "Falkland Islands (Malvinas)" find the place and are never
  given**: no longer among a country's `aliases` (decision 0066). "Korea, Republic of" and the other
  names with a comma are read as one name, not as a place in another.
- **A label no longer names a whole-country admin 1 in English** beside the country in another
  language: "南极洲", not "Antarctica, 南极洲".
- `zh-Hant` and `zh-Hans` fall back to each other before a local language: Delhi was in Hindi.

### Area lookup proves named points and parks (#42)

- **Small areas in Canada, India and the US keep their city.** Canadian populated places, Indian
  neighbourhoods and the GeoNames places inside a unit are now proven over an area, not given up on
  when one is in reach. Of 50 boxes of about 100 m in Toronto, 49 have their city (it was 1); in
  Delhi 36 (15), in New York 33 (27).
- **Parks near an area are proven** too, so `near` is uniform more often: 13 of 25 boxes of 1 km
  in India (it was 5), 11 in the US (8).
- **A field straddles only for what it reads.** A sublocality, an FSA or a ZIP Code that changes
  within the area no longer takes the city (Canada) or admin2 (Canada, US) with it.
- **Override hooks can say what they change.** An `overrides` object with only `apply` may have
  `area_effects`, pairs of field names and an extent: only those fields straddle, and only where the
  extent meets the area. Without it every field straddles, as before. docs/area-lookup.md,
  "Override hooks".
- **Fixed:** on or beside a lake or sea, where `near` is sorted by distance, an area could call it
  uniform though a city and a notable place swapped order within it.
- Point lookups answer exactly as before.
- Still not proven: water near a point. Rates before and after, for the world, the US, Canada, India
  and three cities: docs/area-lookup.md.

### Auto mode fetches regional packs (#38)

- **Packs by region.** Over an `index-v3.json`, what a lookup or a search fetches is the pack
  resolver's choice, by kind, country and language, not a fixed list of names. With `postal` in
  `data.auto_packs`, a point in Japan gets `jpn-postal` and one in Nauru the `world-postal` pool;
  a point in Germany gets `western-europe`. docs/pack-planning.md, "Auto mode".
- **Names packs** come with the languages asked for (`languages=`, `names.languages`,
  `names.regions`); by default there are none.
- **Installed regional and names packs are opened** by a Geocoder made from the store, when they
  are of its world pack's release.
- **One release at a time.** When the index offers another release than the packs in use,
  auto mode fetches nothing and says once to run `placewise data update`.
- A release with only an `index.json` (2026.11.1) is planned exactly as before. Manual and locked
  modes still never download.
- **Fixed:** in auto mode with a cached index and no network, a lookup that needed a missing pack
  raised `DownloadError`. It now answers with what is installed.
- The choice of packs is kept until the packs folder, the index or the settings change, so a lookup
  with nothing to fetch no longer lists the packs folder.

### `placewise.geo`'s maths is geocoordinates' (#44)

- **`along_track` is signed** (breaking): negative when the closest point of the path is behind
  point 1. It was never negative; `abs()` gives the old number.
- **Invalid points answer NaN** from `initial_bearing`, `final_bearing`, `destination`, `along`,
  `midpoint`, `cross_track` and `along_track`, as from `haversine`: a latitude beyond 90, a NaN. So
  do the last two when points 1 and 2 are one place or exactly opposite.
- **Grids refuse what they don't hold** (breaking): UPS outside the polar caps, MGRS finer than 1 m,
  a forced UTM zone over 30 degrees away, and a NaN are a ValueError. `constants.utm` keeps the
  grids' parameters; the series' coefficients and MGRS letter tables are gone.
- **Cells stop where they mean something** (breaking): geohashes at 12 characters, tiles at zoom 30.
  A tile that doesn't exist, or a point that is nowhere, is a ValueError.
- `constants.plus_codes` keeps what the package uses; the place values are gone.
- Every difference, with its bound and whether it is approved yet: docs/deviations.md,
  "Coordinate maths in geocoordinates".

### One Python surface, in process or over HTTP (#44)

- **`find(state=...)` is gone** (breaking), from the package, the server, the `Client` and the npm
  package: `admin1=` is the same filter. `placewise find --state` stays.
- `Geocoder.suggest` and `Geocoder.parse`, and `placewise.lookup_area`.
- A `Client` takes what a `Geocoder` does: `suggest`, `lookup_area`, `lookup_area_many`, and `near`
  and `altitude_m` on lookups. The server answers `POST /v1/lookup_area` (100 areas a request) and
  takes `near` and `altitude_m` on `/v1/lookup`.

### Fixed

- A point near a border gets its own country's nearest postcode in reach, however many of the
  neighbour's are nearer (#40).
- Points in Western Sahara have their city where the view answers Morocco (#35).
- French Guiana, Guadeloupe, Martinique, Réunion, Mayotte, Svalbard, Christmas Island and the Cocos
  Islands have their postcodes (#45).
- `geo.parse` raises `ValueError` for text with words a coordinate doesn't have: "SW1A 1AA", an
  address, a Plus Code (#46). It read their digits as a point.
- In auto mode a search with `languages=` alone fetches those languages' names packs, and
  `placewise data status` lists the ones `names.languages` would fetch (#47).
- The coverage and names reports count an official name in Canada as the name in the place's local
  languages and in English: Montréal is a French name there (#33). No answer changes.

### A Rust API (#44)

- The `placewise` crate has a typed `Geocoder` with the Python package's answers (docs/rust-api.md).


### One rule for areas and settings' signatures (#44)

- An area is read by one rule in the Rust core, so `lookupArea` of the npm package takes a polygon's
  bare rings too, and `Geocoder.lookup_area` takes NumPy numbers and rings.
- `load_settings` and `explain_settings` take `env=None` (the process's environment) instead of
  `env=os.environ`, whose values `help()` and generated documentation printed.

### The release is its plan: postcodes by region, plan.json, settled names pools

- **Postcodes by region.** The planner splits `world-postal` (69 MB, over the 32 MiB location
  pool) by whole countries. `python -m packbuild.postal --plan plan-<version>.json` now builds
  those packs (`jpn-postal`, `asia-postal`, `western-europe-postal` ... and a `world-postal` pool of
  the rest), with every point's id as before. The engine answers a country from whichever postal
  pack holds it, and `sources["postal"]` names that pack. A plan that leaves out a country with
  postcodes, or pools postcodes with other data, is refused.
- **plan.json.** `packbuild.release --plan` releases the plan as `plan.json`. It refuses packs or
  an asset count that aren't the plan's, and a real publish refuses a release without it. The
  plan no longer counts a `build-manifest.sigstore.json` asset: the attestations live in GitHub's
  attestations API (`assets.attestations`), and the attest workflow refuses unlisted files.
- **The names pools settle.** Names and worldview pools are binned in key order, each new bin
  filled to 98% of the pool. `planner plan --previous PLAN` keeps the last plan's pools while they
  measure at most 110% of the pool and cost no extra pack, and keeps a language it split split. Over the 2026.12 dry run's measurements, the names packs are
  the same from the second round on (before: `world-names-misc-1`, `-2` and `-3` traded languages
  on every round), at the same 281 assets.

### Names packs give their target's rows (`search/row`)

- **Format.** A names pack built against its published target carries `search/row`, each search
  entry's row in that target (u2 when every target layer it uses has fewer than 65,536 rows, else
  u4), and its manifest's `search.rows` names the target (`"world-2026.11.1"`). The field is
  additive: readers that don't know it join on fid as before (docs/pack-format.md, "The target's
  row in the names pack").
- **Reading.** When `search.rows` names the open target, attaching reads nothing up front: an
  entry is read when a query reaches it, a frame at a time, and a candidate's fid is checked
  against its row's. Any other target, or a failed check, joins on fid as before.
- **Size.** The 217 names packs of 2026.11.1 grow from 220.9 MB to 237.0 MB (+7.3%): 43 packs u2,
  163 u4.
- **Range reads before the first answer** (wasm, every pack open, one `find`): 270.4 MB to
  213.2 MB; with one language's names packs, 55.6 MB to 54.0 MB.
- **Time** (Python, every pack open, one thread): the first query 2.66 s to 2.24 s, no attach
  built (224 before); a warm query 10.2 to 11.8 ms on average. The golden search set (2,930
  queries) is identical: 0 differences, with rows, and with the old names packs.

### The pack resolver in Rust; `placewise data plan` (#21)

- **One resolver for every client.** The pack resolver (docs/pack-planning.md, "Resolver") is now
  `placewise-store`'s `resolver` module, ported from the Python reference. `placewise.store.resolve`
  is a binding of it (same API, same tests), and npm gains `resolvePacks(index, preferences,
  installed, { allowReplace })` and `ResolveError`. A 261-case matrix
  (`tests/store/resolve/resolve-matrix.json`) is checked by Python, Rust and npm alike.
- **Checked against the reference** over 46,341 cases, three real indexes included: every resolution
  and refusal is the same. Inputs the reference crashed on (a non-object index entry, a `requires`
  of a share-alike pack left out) or took loosely (numeric strings as bbox values) are now refused
  with a `ResolveError`; see "Differences from the Python reference".
- **`placewise data plan --regions … --languages … --worldviews … --kinds … [--bbox S,W,N,E]`**
  prints the packs a set of preferences needs from the release, in install order, with action,
  size and reasons, then totals, optional fallbacks, gaps and stale packs. **`placewise data
  install`** takes the same options instead of pack names and installs that set.
  `Store.resolve(preferences)` is the same from Python.
- The store's offline index cache keeps each pack's `bbox`, `languages` and `worldviews`, so a
  locked store resolves as an online one does.
- `placewise.store.resolve.index` is removed; `placewise.cli.data` is a package (`commands`,
  `plan`).

### The China family's boundaries end to end (#24)

- `tests/e2e/test_e2e_china_family.py`: Shenzhen-Hong Kong, Zhuhai-Macao, Kinmen, Matsu, Taipei
  and Beijing under the default view, CN and TW. TW answers de facto outside Taiwan with China
  named "People's Republic of China" (中華人民共和國 in Traditional Chinese); Aksai Chin and
  Shaksgam answer China under TW, no longer a PRC unit labelled Taiwan. The city of a Hong Kong
  point under CN (Shenzhen near the boundary today) goes to the maintainer as placewise-data 0055.
- Under TW the ROC's claims are kept (0051, endorsed by the maintainer on 2026-12-17) and tested:
  the Paracels and Spratlys (Taiping Island included) answer Taiwan / Kaohsiung, the Diaoyutai
  Islands Taiwan / Yilan.
- **Fixed:** under CN (and the other views giving Taiwan to China), the admin-1 unit Taiwan, Hong
  Kong or Macao was named in English whatever the languages asked ("臺北市, Taiwan, 中國"); it now
  has the place's own names ("臺北市, 台灣, 中國"; "香港, 中國").

### OpenStreetMap share-alike packs, opt-in (placewise-data#10)

- **`data.share_alike`** (default off; `[data] share_alike = true`, `PLACEWISE_DATA_SHARE_ALIKE=1`,
  `placewise data share-alike on|off`, `placewise data install --share-alike`; npm
  `openPacks(packs, { shareAlike: true })` and `connect({ shareAlike: true })`). Off, no `-sa` pack
  is installed, fetched, planned or answered from, and a `-sa` pack handed to a Geocoder is
  refused: answers are unchanged (golden corpus with `-sa` packs present: 0 of 1,326,979 differ).
- **Five `-sa` packs** (37.9 MB; 202 release assets of 800 with them, 197 without): OpenStreetMap's
  admin levels where no attribution-only source has them, by the maintainer's rule of 2026-12-16.
  `chn-sa` (China's 2,820 counties), `ind-sa` (India's 782 current districts and 6,434 tehsils),
  `rus-sa` (2,326 municipal districts and urban okrugs), `dza-sa`, and `world-country-sa`
  (Albania, Hong Kong, Iran, Israel, Jordan, Macao, Morocco, Nicaragua, Kosovo). Opted in, the
  world's people with an admin 2 answer go from 94.5% to 98.5%, with an admin 3 from 0.8% to 37.9%.
- **`Result.admin3`** (and `PlaceKind.ADMIN3`, search `kinds="admin3"`): from the `-sa` packs only.
  In India `ind-sa`'s district replaces `ind`'s where it holds the point.
- **The licence travels with the answer**: `sources["licence"] = "ODbL-1.0"` on any Result a `-sa`
  pack answered; `placewise.attribution.credits(results)`; `placewise attribution` adds the
  OpenStreetMap credit while `-sa` packs are installed and opted in. Each `-sa` pack holds
  OpenStreetMap data only and carries the ODbL, the credit and the notices in its manifest and
  index entry. docs/share-alike.md: what using, publishing or bundling them asks of you.
- **Opted in, answers change** (golden corpus, 129,141 queries): `sources.licence` added; 58,488
  gain an admin 2 (82% in Russia); 38,352 in India take `ind-sa`'s district (about 37% named
  differently, the newer districts among them; no LGD or state code); 79,369 gain an admin 3;
  `-sa` units enter about 1,100 search results. No country, admin 1, label or disputed answer
  changes.

### UC1 throughput and memory (#11)

- **Breaking (small): `near=False` no longer lists the water beside a point** in `Result.near`
  (lakes, seas and rivers within reach of a point on land); the maintainer decided this on
  2026-12-16. With `near`, answers are unchanged. 120 of 1,326,079 golden queries differ, all
  with `near=False` (docs/deviations.md).
- **Faster lookups**, the same answers: border distances bound their search with the chord
  instead of an arctangent and stop at the nearest border in sight, shore tests stop at their
  reach, and a point at sea searches for its nearest coast once instead of three times. Once warm,
  over all 14 packs: 34,000 points/s per core with every field (was 19,400) and 48,200 with
  `near=False` (was 22,500).
- **Less memory per process**: string tables are read in place from the pack (shared through the
  page cache when inflated), and the point-in-polygon bands take 4 bytes an edge. After 20,000
  points: 842 MB (was 991) inflated, 1,245 MB (was 1,387) compressed.
- `golden diff` approvals may narrow by `"near": true|false`.
- **UC1's budgets set** (maintainer, 2026-12-17): ≥ 25,000 points per CPU-second per core with
  every field and ≥ 35,000 with `near=False`, warm; scaling ≥ 0.8; ≤ 1 GB own memory per process
  and ≤ 2 GB summed PSS for four processes, inflated. `benchmarks/budgets.py uc1` measures them
  with the processes started together and sampled while all are alive.
- **Budgets checked in development, not CI** (maintainer, 2026-12-17): the `budgets` CI job
  (UC1 and UC3 on a GitHub runner, whose speed varied 1.6× on one commit) is gone; world-admin's
  size and golden check stay, in the `uc2-packs` job. `benchmarks/budgets.py` warms each process
  with two passes, takes the best of five timed passes (median reported), pins each process to a
  CPU of its own and names the CPU; `--baseline release` (or a version, wheel, `git:REF` or
  Python) runs the latest release alternately on the same machine and reports both, with ratios.
  docs/use-cases.md, "Checking the budgets", has the procedure and the reference machine's results.
- **CI keeps deterministic checks only** (maintainer, 2026-12-17): `uc2-arm64` checks the answers
  and sizes on arm64, no longer the 100 MB cgroup cap or the 150 ms first lookup
  (`budgets.py uc2 --cap 100M` measures those); the unit tests' timing and memory asserts
  (`validate` per call; remote nearest-point queries' 2 s and 200 MB) moved to `budgets.py micro`,
  the tests keeping their answers.
- **Per-feature indexes shared** (schema 3, docs/pack-format.md, "Per-feature indexes"): every
  feature's border tree and point-in-polygon bands as raw sections (`<layer>/ftree/*`,
  `<layer>/pip/*`), read in place from the map, each feature's checked on first use and built as
  before where missing, invalid or read by range. The store adds them when it installs a pack
  inflated (847 MB to 1,480 MB over the 14 packs); published packs leave them out
  (`pack3 prebuilt --per-feature` writes them). String columns, names tables and derived ids are
  read in place too. Four processes over all 14 packs, inflated: 1.70 GB summed PSS (was 3.87),
  230 MB own each (was 846). UC3's cold start 0.64–0.76 s inflated (was 1.48). Answers unchanged:
  golden corpus 0 differences.

### Prebuilt indexes (#32)

- **Schema-3 packs may carry their k-d trees and border trees** (`<layer>/kd/*`, `<layer>/edges/*`:
  docs/pack-format.md, "Prebuilt indexes"), always raw, so a mapped pack is read in place and
  processes share one copy. The reader checks each once and uses it; a pack without them, or with
  one that fails the check, is read as before (trees built on first use). Answers are the same
  (golden corpus: 0 of 1,326,079 differ). Over the 14 2026.11.1 packs they add 43.7 MB (12.9%) and
  halve the cold start (0.50x compressed, 0.42x inflated). `python -m packbuild.pack3 convert
  --prebuilt`, `python -m packbuild.pack3 prebuilt PACK.pw... --out DIR`.
- **`benchmarks/budgets.py --against DIR`** measures the same packs without them (ratios), and
  `--enforce KEY,...` enforces the chosen budgets; the `budgets` CI job enforces UC3's latency and
  memory and the ratios (docs/use-cases.md, "Where the budgets stand").

### The TW view revised (placewise-data 0051)

- **TW is de facto outside Taiwan**, at the maintainer's direction (2026-12-16; 0051, proposed):
  mainland China, Aksai Chin and Shaksgam, Arunachal Pradesh and the valleys, Bhutan's northwest
  and the third-party disputes (Crimea, Golan, Shebaa, Western Sahara, Northern Cyprus, Ilemi, the
  Kurils) answer as who holds them. Taiwan keeps Kinmen, Matsu, the Spratlys, the Paracels and the
  Diaoyutai Islands. docs/worldviews.md, "The TW view".
- **China under TW is "People's Republic of China"**, in English and in the 14 tags with a cited
  official form (中華人民共和國 in `zh-Hant`; UN terms, Wikidata P1448). Worldview tables carry
  names per language (manifest `worldview_tags`, `worldview/names/tag`); the engine resolves them
  ahead of the countries layer's names. Older readers take the English.
- **Breaking: no `UN` or `WB` worldview.** Natural Earth's columns for them are empty; settings
  and the server refuse them (HTTP 400). Use `de_facto`.
- The golden corpus: 509 records differ, all under TW (docs/deviations.md).

### One engine for override rules

- **Override rules run in the Rust core** (`placewise_engine::overrides`): rules, areas (circles,
  boxes, GeoJSON polygons, places, countries), the rule index, every handler, tune knobs, search's
  names and `explain`. `placewise.overrides` keeps its API (the rule dataclasses, `load_overrides`,
  `OverrideEngine.apply/tuning/resolve_name/explain`) and reads the files; answers are unchanged
  (the same answers as the Python engine on 3,200 random rule sets and answers, and the overrides
  benchmark's digest; about 1.7x faster). `placewise.overrides.rules` and the Python index are
  gone (they were private).
- **The npm package applies override rules**: `openPacks(packs, {overrides, geojson})`,
  `connect({overrides})`, `engine.setOverrides()` and `engine.explainOverrides()` (docs/wasm.md,
  "Override rules"), to lookups and search alike.

### Names in local languages (#14)

- **`Place.name` is resolved**, by default to the name people there use (docs/naming.md, "Names in
  local languages"). `Place.name_en` is the English name or None (a Latin-script local name is
  not English). `Place.names` lists every name the open packs have as `Name(text, tag, kind,
  source)`, display names first. Packs without names tables (every schema-2 pack, and schema-3
  packs converted without `--names`) give the stored name, None and `()`: answers from them are
  unchanged (the golden corpus over the 2026.11.1 packs: 0 of 1,326,079 differ).
- **Languages**: `languages=` on `lookup`, `lookup_many`, `find`, `get`, the server's `/v1`
  routes and the CLI's `--languages` (`local` and BCP-47 tags, in order). The settings
  `names.languages` (default `["local"]`) and `names.regions` (operator overrides such as
  `{"IN-TN": ["ta", "en"]}`; `PLACEWISE_NAMES_LANGUAGES`, `PLACEWISE_NAMES_REGIONS`). The Rust
  engine resolves (`placewise_engine::names`); Python and the server pass the settings; the
  npm package's lookups take `languages` too, over `.pw` packs.
- **Breaking, with packs built with names**: `name` and the label are local by default ("北京市,
  中国", "Москва, Россия"). Pass `languages=["en"]`, or set `names.languages = ["en"]`, for
  English. docs/deviations.md, "Names in local languages (#14)", counts the changes.
- **Search finds a place by any of its names**: the key form `nfkc1` (NFKC, full case folding, and
  Han variant folding for matching only, from CLDR's Simplified-Traditional transform). Names
  packs carry search indexes over their names, mapped to their location pack's rows. A tag's
  first local or official name is searched at its place's rank, its other names at half of it; a
  match by a names pack's name only (neither local nor English) is worth x0.7 and names no place
  for namesakes. Over the 364 search-quality cases with every names pack open: top-1 0.992,
  top-3 0.995 (0.997 and 1.000 over packs built without names).
- **Search ranking**: a unit of the admin 2 packs' flat rank (0.45, its size unknown) no longer
  puts what is named like it after it. Ber in Mali left BER, Berlin's airport code, below Bermuda
  for "Ber" (docs/search.md, "namesake"; 13 of the 18 suggest answers the admin 2 packs changed
  come back).
- **Format**: names tables in schema 3 (docs/pack-format.md, "Names tables"): `<layer>/names/*` in
  location packs, and names packs (`kind: "names"`, `targets`, `requires`) with every other
  language. The manifest's `names` object records the tags, kinds, sources, regions, the
  language policy and the cited decisions.
- **Building**: `python -m packbuild.localnames` gathers candidate names from archived, locked
  inputs only (GeoNames, Wikidata, Natural Earth, CLDR, the national gazetteers and each pack's own
  names). It ranks them (the proposed ranking), applies placewise-data's curated names, writes the
  tables (`tables`), measures names units (`units`), writes names packs (`packs`) and reports
  coverage (`report --names`). `packbuild.pack3 convert --names` puts the local and English names
  into the location packs. Over 2026.11.1 the planner gives 142 names packs (123.8 MB of names
  sections; 194.6 MB written with their search indexes) and 220 of 800 release assets. Curated
  rows cite decisions that are all still proposed, so such packs are local builds.
- **Names packs attach once per session** (docs/pack-format.md, "Names tables"): search resolves
  each names pack's entries to its target's rows on the first query and keeps them, with one fid
  -> row map per target layer that every names pack on it shares. With all 217 names packs of
  2026.11.1 open, a search took 1.4–3.0 s (every query rebuilt them all); it now takes 4–51 ms,
  measured side by side on the same machine. Answers are unchanged.
- **The planner measures names packs' search indexes** (#21, docs/pack-planning.md, "Names,
  measured"): `localnames units --search-from` writes each language's names pack with its index
  and shares the bytes out among its units (thin languages in their target's pool, `--plan` again
  in the packs a plan makes), and the planner adds a names pack's own bytes once. Planned sizes
  now match written ones: 217 names packs over 2026.11.1 with the national places' names linked,
  220.5 MB planned and 220.9 MB written, every pack within 1.6% (they were 57% larger than
  planned). `python -m packbuild.planner compare` checks a
  plan against the packs written from it.
- **Names reach the national packs' places** (data gaps found by #14). A municipality or
  locality of a national pack that stores no GeoNames id or Wikidata item (StatCan's
  subdivisions, CGNDB's places, India's cities, Census places) takes the links of the one world
  city or town of its name within 25 km. Montréal gains its English name, and Lucknow and
  Bengaluru their Hindi and Kannada names. Over 2026.11.1 this links 18,511 features: 2,191
  Canadian places gain English, 2,011 gain French, and 460 other places gain a local name. No
  existing display name changes (docs/naming.md, "Where names come from").
- **A feature's region where its point finds none**: the province or state its national pack
  states stands in, so Montréal's local name is French again ("Montréal"; `name_en` "Montreal").
  755 features change region.
- **Natural Earth's Wikidata link over GeoNames'** when Natural Earth's place is the feature (in
  its country, within 10 km, named alike) and so is its item (a GeoNames place naming it lies in
  the feature's country within 10 km, or else a label in a local language is the feature's
  name): Delhi is दिल्ली, not Old Delhi's पुरानी दिल्ली; Manchester and Arlon are themselves, not
  their city centre or a Roman town; Busia, Uganda keeps its item, not Busia, Kenya's. 14 world
  features change. docs/deviations.md, "Names reach the national packs' places",
  counts the answers that change.

### Every client answers alike: Places made in the Rust core

- **Places are made by the Rust engine** (`placewise_engine::results::makers`, the model in
  `results::place`: `Place`, `Nearby`, `Disputed` and a point's `Record`, with
  `Record::map_places` for rules that rewrite answers). Every layer's maker moved from Python
  (`engine/_layers.py`, `naming/`, `_nearby/`, `Admin.view_place`), so Python, the server, the CLI
  and the npm package give the same kind, codes, aliases, source, type and names. The golden
  corpus: 0 of 1,329,643 records differ. `Layers.place` now asks `_core.Engine.places`;
  `Layers.add`'s `maker` is ignored, and `Naming.place`, `Admin.view_place` and the Python makers
  are gone (internal).
- **Countries' ISO short names come from the core's reference tables** ("United States", Natural
  Earth's "United States of America" an alias). `country_names` (`_core.Engine`, the npm
  package's `countryNames`, `/packs/index.json`) is still accepted but no longer needed: without it
  the wasm build's labels now say "United States" as Python's do.
- **npm**: a lookup's places are `Place.to_dict()` (`kind`, `codes`, `aliases`, `source`, `tier`,
  `type`, `name_en`, `names`), with `layer`, `row` and `make` beside them.
- **Search's Entities are built by the core** (`placewise_search::entities`): the place from its
  layer row (codes, aliases, tier, source, names, an override rule's rename), its point, box,
  radius and outline (`geometry`), alternates, score, and its city, region and country with
  `context_matches` and `context_certain` (reverse lookup's de facto country and admin1 rules,
  border nearness, an LRU cache of points), coordinates typed as text and override rules' added
  places. The contexts' full reverse lookups are the core's too, as `Result.to_dict()` JSON
  (`Engine::result_json`) with the override rules applied there (`placewise_engine::overrides`),
  so Python hands the core only its compiled rules (an override hook only Python can run still
  looks the points up in Python). `placewise.search.entities`' `Contexts`, `place`,
  `light_place`, `entity`, `build`, `point_entity` and `context.near_border` / `Where.matches`
  are gone (internal). The golden corpus: 0 of 1,329,643 records differ.
- **Breaking, npm: `find`, `suggest` and `get` answer `Entity.to_dict()`**, as the Python
  package's `find` does, built by the core: on every search of the golden corpus the wasm build's
  Entities equal Python's whole (score and alternates too), with no rules passed. Migrating from `{id, name, kind, layer, row, point,
  radius_km, score}`:
  - `id`, `name`, `kind` → `place.id`, `place.name`, `place.kind` (the place's `codes`,
    `aliases`, `source`, `tier`, `names` beside them);
  - `point`, `radius_km`, `score` stay (the score rounded to 6 decimals);
  - `layer`, `row` are gone (`place.source` names the dataset);
  - new: `bbox`, `city`, `region`, `country`, `context_matches`, `context_certain`, `alternates`,
    and `outline` with `geometry: true`;
  - coordinates typed as text: before `{id: "geo:<lat>,<lon>", kind: "point", point}`, now an
    Entity whose `place` is `{id: "geo:<lat>,<lon>"` (6 decimals), `name`: the point's label,
    `kind: "custom"}`;
  - `get(id, options?)` still gives one Entity or null; `find`'s, `suggest`'s and `get`'s options
    take `worldview`, `languages`, `regions` and `geometry`.
  The canonical corpus hash changes with them (docs/determinism.md).
- **npm: the repo layer of override rules by default.** The rules the Python package ships
  (`overrides/repo/aliases.toml`) are embedded in the core (`data/repo_overrides.json`, written
  by `python -m placewise.tools.repo_layer`, checked by a test) and the wasm engine applies them
  first, cited `override:repo:aliases.toml#n` as Python cites them; documents given apply after.
  `repoLayer: false` or `engine.setRepoLayer(false)` leaves them out (as an empty `repo_dir`).
  `explainOverrides()` lists them; "GTA" and "Bay Area" now score as in Python.

### One core for every client: search's tables in Rust

- **Search reads text the same in every binding.** What a query's text names (the states,
  provinces and countries a part reads as: "CA" California then Canada, "Ontario", "CAN"; other
  names of cities: Bombay, NYC; curated regions: GTA; coordinates and map URLs) and the context
  arguments `country=`, `admin1=` / `state=` and `kinds=` are read by the Rust core
  (`placewise_search::reading`, `coords`, `args`) over the reference tables it embeds
  (`placewise_engine::reference`, written from `placewise.constants` by `python -m
  placewise.tools.reference`). Python, the server and the CLI call them (`placewise.text`'s
  readings and aliases, `placewise.geo.coords.parse`, `placewise.search.context`); answers are
  unchanged (the golden corpus: 0 of 1,329,643 records differ).
- **npm**: `find` and `suggest` now read "CA", Bombay and GTA as Python does, accept country names
  and aliases in `countries` (a string or a list), and take `admin1` (or `state`), `kinds`,
  `radius_km`, `bbox` and `within`, refusing bad ones with the Python package's messages. Their
  answers equal the native engine's and name the Python package's places in its order on every
  search of the golden corpus (`wasm-golden` checks it). `placewise-canon answer` answers finds
  and suggests too.
- `placewise._core.read_query(text)` takes no host; `Host` (placewise-search) answers its text
  methods from the tables by default, and `TablesHost` is a host of the tables alone.

### Search: names in languages the query doesn't want rank last (#14 follow-up)

- **A place matched only by a name in a language outside the query's** (the per-query
  `languages`, else the setting `names.languages`, else `local`) ranks after every place matched
  by its own names (local and English) or by a name in a wanted language, keeps x0.7 among such
  matches and names no place for namesakes (docs/search.md, "Ranking", languages). Names in a
  wanted language now count as the place's own, so `find("Londres", languages=["fr"])` gives
  London; with `local`, Londres in Argentina comes first. However short the prefix, a long-tail
  language's name no longer beats a place's own name or code.
- **`languages` reaches search** from `find`/`suggest`, the server's `/v1/find`, the CLI's
  `--languages` and the npm package's `find`/`suggest` (`languages` option, default `local`).
- **Answers**: none change over packs without names packs, or with the admin 2 packs (the
  2,930 search records of the golden corpus: 0 differ). With every names pack of 2026.11.1 open,
  720 of the 2,930 differ: 27 type-ahead first answers ("Poo" is Pune, not the United States by
  its Vai name; "Koram" Koramangala, not Colombia by its Kaingang one), 620 lists below the first
  answer and 73 in scores only; no `find` changes its first answer (docs/deviations.md, "Search
  languages"). Search-quality floors unchanged: top-1
  0.997 / top-3 1.000 without names packs, 0.992 / 0.995 with every one.
- **"Gan" and the 64 candidates compared for namesakes**: kept. Comparing every place found by
  the whole text, or counting each name once, changed 11 and 42 type-ahead answers over the
  2026.11.1 packs, several for the worse; "Gan" keeps the answer the admin 2 packs gave it.

### Static mirrors (#18)

- **Your mirrors first:** a pack is tried on the mirrors the caller gives (`Store(mirrors=[...])`,
  `placewise data install|update|list --mirror URL_OR_DIR`, Rust `InstallOptions::extra_mirrors`),
  then `data.mirrors` / `PLACEWISE_DATA_MIRRORS`, then the index's own URL, then the index's
  `mirrors` (before: the index's URL, its mirrors, then `data.mirrors`). The index is still read
  from `data.index_url` first. Every copy is checked against the index's size and SHA-256; when
  all fail, one error names each place tried.
- **Plain directories** are mirrors (turned into `file://` URLs), and a mirror may be given by its
  `index.json`. `placewise-store` adds `FileFetcher` (reads `file://` copies, hands other URLs to
  the application's fetcher) and `mirror_url`.
- Docs: [docs/self-hosting.md](docs/self-hosting.md#hosting-a-mirror), "Hosting a mirror";
  [docs/pack-format.md](docs/pack-format.md#mirrors-and-the-order-copies-are-tried).

### index.json frozen at data 2026.11.1; reproducible, traceable data releases (#15)

- **index.json frozen** (maintainer decision, 2026-12-16; replaces the six-month deprecation
  window): placewise 0.1.x and 0.2.x stay on data 2026.11.1, which stays published unchanged. New
  data releases publish `index-v3.json`, `.pw` packs, `build-manifest.json`, `SHA256SUMS`,
  `ATTRIBUTION.md`, `DISCLAIMER.md` and the frozen `index.json` pointer. `packbuild.release` takes
  `--packs DIR... --pw FILE...` (a `.pw` per pack, required), writes no `.tar.xz`, and refuses the
  2026.11.1 tag or any asset that would touch it (`packbuild.frozen` pins its 18 assets and is
  checked against the live release before uploading).
- **Old clients keep working**: 0.1.x and 0.2.x read `releases/latest/download/index.json`, so
  every later release uploads the same `index.json` (`packbuild/frozen-index.json`): 2026.11.1's
  index with absolute URLs at the 2026.11.1 release. They keep installing data 2026.11.1 with no
  setting changed (checked with 0.1.0a2 and 0.2.0). `packbuild.release` refuses a release without
  it or with other bytes under its name; `python -m packbuild.frozen check` checks the live latest
  release.
- **Planner**: no schema-2 archives or `index.json` in the asset count; `--legacy-assets` removed.
- **Reproducible packs**: `pack.json`'s `created` is `$SOURCE_DATE_EPOCH` or the version's first
  day, never the build time; `world` and `twn` rebuilt twice give identical bytes
  ([docs/determinism.md](docs/determinism.md#reproducible-releases)).
- **build-manifest.json** per release (`packbuild.build_manifest`): code and lockfile commits, the
  sha256 and size of every input and output; publishing refuses a dirty checkout.
- **Attestations**: placewise-data's `.github/workflows/attest.yml` (moved there: data releases are
  published in placewise-data, whose `release: published` event runs it) checks a published
  release against its manifest and the frozen `index.json` pointer, and attests its files with
  `actions/attest-build-provenance`; verify with `gh attestation verify <file> --repo
  amolvenkataraman/placewise-data`. The first attestation happens at data 2026.12.
- **`placewise data verify --provenance`** (`--via sigstore|gh`, `--manifest VERSION=PATH`):
  each installed pack against its release's `build-manifest.json` and that manifest's Sigstore
  attestation, through the `sigstore` package (`pip install 'placewise[provenance]'`) or
  `gh attestation verify`.
- **Pack digests in the Rust store** (`placewise-store`): `Index::digests`,
  `Store::published_sha256` (an installed `.pw`'s published SHA-256, compressed or inflated; also
  `Store.published_sha256` in Python), and `Pins` from `SHA256SUMS` or `build-manifest.json` to
  pin packs at build time and check an index or the installed packs against them.

### Worldview 2.0: names, subdivisions, waters and islands per view (#20, placewise-data#8)

- **Answers from data** ([docs/worldviews.md](docs/worldviews.md)): each view's country, admin-1
  (an admin-1 row, a unit only the view has such as `iso:CN-HK`, or none), admin-2, `disputed` flag,
  claimants and names come from the worldview tables, compiled from placewise-data's worldview
  dataset. Schema-3 world packs carry them (`packbuild.pack3 convert`, `--no-worldviews`); the
  engine has a built-in copy for packs without them (`crates/placewise-engine/data/worldviews.pw`,
  `python -m packbuild.worldviews builtin`). A world they don't know answers from its Natural
  Earth columns as before.
- **Traced**: `Result.sources["worldview"]` (`"world/worldview:0005"`) names the decision of
  placewise-data's register behind a contested answer; `Disputed` gains `decision` and `names`
  (each view's name); `Disputed.administered_by` is `None` where nobody holds the area.
- **Changed answers** (the register's proposed calls; [docs/deviations.md](docs/deviations.md#worldview-20-20)):
  every Natural Earth disputed area is flagged, India's too; the IN view no longer calls Azad
  Kashmir "Pakistan-occupied Kashmir"; under CN Hong Kong and Macau are China's admin-1 units (Hong
  Kong's districts the admin-2) and Kinmen is Fujian with Kinmen the admin-2; Russian-occupied
  oblasts stay Ukraine, flagged; Crimea stays Russia de facto, flagged; contested water bodies are
  dual-named by default ("Sea of Japan (East Sea)") and named per view ("Gulf of America" under
  US); Natural Earth's pseudo-units answer as who holds the ground.
- **Views**: Natural Earth's `UN` and `WB` columns are no longer views (the register's 31 are).
- **Removed**: `placewise.constants.worldviews.DE_FACTO_UNITS`, `UNFLAGGED_HOLDERS`, `VIEW_UNITS`,
  `VIEW_ADMIN1`, `VIEW_AREA_NAMES` (now data); `_core.engine_curated_defaults`;
  `packbuild.worldviews.constants_drift` and the `drift` command.
- **Release gate**: `packbuild.release` refuses `.pw` packs whose tables apply a decision that is
  not approved; `python -m packbuild.worldviews gate`, which the wheels workflow's `publish` job
  needs, refuses a package whose built-in tables do. `placewise-worldviews` joins the source
  registry (CC BY 4.0).
- **Golden tool**: approved deviations may be narrowed by `"decisions"` and `"views"`.
### Admin 2 worldwide (#25) and the China family's packs (#24)

- **`Result.admin2` for 165 more countries.**
  - Any pack's `admin2` layer answers (crates/placewise-engine `naming/admin2.rs`).
  - A point gets the unit of the country the world pack places it in, on de facto ground. If no
    unit contains it, it gets the nearest unit within the shore snap.
  - Neighbours' units are never used.
  - Disputed areas get a unit only when the view reports the whole holder elsewhere. So the CN
    view keeps Taiwan's townships.
  - `Result.sources["admin2"]` names the pack, and `Place.source` the row's own source.
  - Country packs' own rules (usa, can, ind) come first.
- **`packbuild.admin2.packs`** builds the admin 2 packs as schema-3 `.pw` files, from three kinds
  of source: national portals (JPN, DEU, FRA, GBR, AUS), OCHA COD-AB where its upstream is
  credible, and geoBoundaries (gbOpen, `-igo`, `-pd`).
  - The planner groups them into 21 packs (76.5 MB), with 147 of 800 release assets in all.
  - The packs answer admin 2 for 75.8% of the world's people.
  - `--with-osm` measures OpenStreetMap locally; it is not released.
- **`packbuild.china`** builds three packs:
  - `twn`: NLSC's counties, townships and villages, with official English and Chinese names and
    Sanhe village's exclave joined; 2.9 MB.
  - `hkg`: the 18 districts, with Cap. 547 names.
  - `chn`: the provinces.

  `mac` has no source but OpenStreetMap (`mac-sa` with `--with-osm`). Mainland counties (OSM) wait
  for the maintainer's decision.
- **COD-AB's FAO contributions signed off (2026-12-16).** The maintainer chose to ship CHN, CUB,
  MAR and TJK on OCHA's CC BY 3.0 IGO licence with a provenance caveat; placewise-data lifted their
  publish blocks.
  - `chn` gains `admin2`, the 358 prefecture-level units (English names; 0.96 MB alone), and the
    admin 2 packs gain CUB, MAR and TJK (`world-country` 5.2 MB, `asia` 4.6 MB; 77.7 MB in all,
    still 147 of 800 release assets). Admin 2 answers 94.5% of the world's people (was 75.8%).
  - **Caveats**: a registry source's `caveat` is printed in ATTRIBUTION.md and carried in the
    manifest (`caveats`, {source id: text}) and index-v3 entry of every pack holding the data it
    concerns. COD-AB's: "CHN, CUB, MAR and TJK: the upstream national source is not named by OCHA
    or FAO ...".
  - `--with-blocked` is gone from `packbuild.admin2.packs` and `packbuild.china`.
- `packbuild.planner estimate --measured/--drop` replaces placeholders with built units, and
  `packbuild.coverage` counts `admin2`, `admin3` and `villages` layers in any pack by their tagged
  names.

### placewise in the browser: the `placewise` npm package (#17), one hash on every platform (#13)

- **`placewise` on npm** (`web/core`; docs/wasm.md): the Rust core built for wasm32 (new crate
  `placewise-wasm`, wasm-bindgen) with a TypeScript wrapper. It answers lookups, `find`, `suggest`
  and `get` in the page or in Node, over packs given as bytes or read with HTTP Range requests.
  The module is 418 KB gzipped (UC4's budget: 1.5 MB). Answers equal the native engine's bit for
  bit, and the Python package's in every field both compute (CI checks both on more than 10,000
  points). `.github/workflows/npm.yml` publishes it by trusted publishing on a `v*` tag. npm
  stages the release until a maintainer approves it.
- **The Sandbox's lookups run on the wasm engine** in the page. The server's `/v1` is the
  fallback (`?engine=http`). `/packs/index.json` also lists the world pack's country names, and
  the page's CSP allows `'wasm-unsafe-eval'`.
- **Determinism in CI** (docs/determinism.md): the canonical corpus hashes the same on Linux
  x86_64 and aarch64, macOS arm64, Windows x86_64, wasm32-wasip1 under wasmtime, and wasm32 under
  Node; `determinism-agree` fails on any difference. `placewise-canon` computes it.
- `placewise_engine::naming::Tables::default()` now holds the India state-code aliases
  (`ind_aliases`) the Python package passes, so engines built without Python match India's states.

### Pack schema 3: one range-readable file per pack (#10, placewise-data#3)

- **Format** (`docs/pack-format.md`, "Schema 3"): `<name>-<version>.pw`, a 64-byte header, a
  hashed directory and the manifest at the head, then sections raw and 64-byte aligned or as
  independent zstd frames; rows in Hilbert order, with the old order kept as each layer's
  `priority`, stable 64-bit `fid`s, and `requires` and `fallback` in the manifest. Every answer
  is the same as from the schema-2 directory (the golden diff over every 2026.11.1 pack is empty).
- **Reading**: `open_pack`, `Geocoder(packs=[...])` and `--packs` take `.pw` files as well as
  directories; `placewise.packs.reader.open_remote(fetch, size)` reads one by HTTP range through
  a function you supply. Schema-2 directories still open.
- **Installing**: the store reads `index-v3.json` beside `index.json` when a release has one and
  installs `packs/<name>-<version>.pw`, hashed section by section, kept as `data.storage` says
  (`compressed`, the default, or `inflated`; `data.storage_packs` per pack). `placewise data
  verify`, `prune` and `remove` handle both kinds.
- **Building**: `python -m packbuild.pack3 convert` turns schema-2 directories into `.pw` files
  (the writer is the new `placewise-packwrite` crate, `placewise._core.write_pw`);
  `python -m packbuild.release --pw ...` lists them in `index-v3.json` and checks `index.json`
  lists none. Released clients keep installing from `index.json` (tested with the 0.2.0 wheel).
- **MSRV** is Rust 1.87 (`ruzstd`'s dictionary decoding).

### Breaking: the India pack without the Local Government Directory (data 2026.12)

The India pack (`ind`) no longer reads the Local Government Directory (LGD): the bytes it read are
lgdirectory.gov.in's own reports, whose terms placewise's licence gate refuses (placewise-data
`research/sources/lgd-directory.md`). Its states and districts are now unions of PIN code areas as
the India Post directory (GODL-India) files them (packbuild/README.md, "India pack").

- **Ids.** India's states and districts change id; code that stored them must map them.

  | Feature | Up to 2026.11.1 | From 2026.12 |
  |---|---|---|
  | state | `lgd:state:29` | `iso:IN-KA` (the world pack's admin1 id) |
  | district | `lgd:district:525` | `indiapost:district:IN-KA:bengaluru-urban` |
  | city | `lgd:ulb:<code>` | none: the GeoNames city (`geonames:<id>`) |
  | neighbourhood | `indiapost:<pin>:<office>` (`neighbourhoods`) | none |
  | PIN area, post office | `pin:560001`, `indiapost:<pin>:<office>` | unchanged |

  A district id is `indiapost:district:<ISO 3166-2>:<slug>`, the slug being the shown name in
  lower-case ASCII with hyphens; it changes only when the district's name does. `#india-view` rows
  keep their suffix (`iso:IN-LA#india-view`).
- **Layers.** `cities` and `neighbourhoods` are gone: India's locality and city come from the
  world rules (GeoNames' city score), its sublocality from the PIN area's own post office.
  `pincodes` lost `lgd_district`, `lgd_subdistrict` and `city`; `states` lost `lgd`; `districts`
  lost `lgd`, `lgd_name` and `census2011` and gained `indiapost_name`.
- **Districts** are India Post's (733; LGD had 786): 56 districts created since the directory's
  lists answer as the district they came from (Nandyal as Kurnool, Nubra as Leh Ladakh). Curated
  names correct the directory's outdated ones (Aurangabad -> Chhatrapati Sambhajinagar).
- **Regions.** The Mumbai Metropolitan Region lists its PIN areas instead of LGD talukas: 7,101 to
  7,290 km² (two PIN areas more). The regions dataset no longer takes `lgd_units`.

## 0.2.0 (unreleased)

The engine is the Rust core (epic #19, Phase 1): pack reading (#4), the maths (#5), reverse lookup
(#6), forward search (#7) and the pack store (#8) run in compiled crates, and the NumPy engine is
gone. Answers were compared with the NumPy engine on the golden corpus: 17,720 of 1,326,079
records differ, almost all in the last bits of a distance, each class with its reason and decision
in `docs/deviations.md`. The pack format (schema 2) and data 2026.11.1 are unchanged.

### Install

- Wheels are `abi3`, one per platform for every CPython from 3.10: Linux (glibc and musl, x86_64
  and aarch64), macOS (arm64 and x86_64) and Windows (x64). Building from the sdist needs a stable
  Rust toolchain.
- The licence of the wheel is `(Apache-2.0 OR MIT) AND CC-BY-4.0 AND Unicode-3.0`: the data
  tables generated into the package are CC BY 4.0 and Unicode-3.0 (`NOTICE`).
- The `[geodesic]` extra is empty: Karney's geodesics are built in, GeographicLib is no longer
  needed. `pip install placewise[geodesic]` still works.
- NumPy stays the only runtime dependency (`docs/deviations.md`, "NumPy").

### Breaking: API

| What | 0.1 | 0.2 | Migration |
|---|---|---|---|
| `LabelSettings(template=...)` (`label.template`) | any `str.format` syntax | only `{field}`, `{{` and `}}`; conversions (`{city!r}`), format specs (`{city:>20}`), attributes and indexes raise `ValueError` when the settings are made (#6) | format the label yourself from the Result's fields |
| `NearSettings` | | new fields `airport_large` (40 km, inserted before `notable_urban`) and `airport_scheduled` (True, last) | pass its fields by keyword |
| `Geocoder.cities`, `Geocoder.timezones` | lazy attributes | removed: the steps run in the compiled engine (#6) | read `Result.city`, `Result.tz` |
| `placewise.search.Search.indexes` | each pack's name index | removed (#7); `Search.core` is the compiled search | `Pack.names` for one pack's index |
| `PointIndex(lat, lon, cell_deg=...)` | grid cell size | a k-d tree; `cell_deg` is checked and ignored (#5) | drop the argument |
| `constants.packs.POINT_CELL_*`, `REFINE_*`; most of `constants.store` (`INDEX_SCHEMA`, `CHUNK_BYTES` ...); `constants.lookup.AIRPORT_AT_KM` | tuning values of the NumPy code | removed; `AIRPORT_AT_KM` is a dict by airport type | none: they only tuned the old code |

Names outside the packages' `__all__` were never public (`docs/code-structure.md`); those that
went with the NumPy engine are listed in `docs/deviations.md`, class 10.

### Changed answers

- **Airports**: the point is AT an airport within 2.5, 1 or 0.5 km of a large, medium or small one
  (2 km for all before); NEAR weighs size and scheduled service (`near.airport_large`,
  `near.airport_scheduled = false` for the old "any airport").
- **Time zones at sea**: beyond the 12 nmi territorial sea, `Result.tz` is the nautical zone of the
  longitude (`Etc/GMT+10` at 150° W; source `nautical:longitude`) instead of none.
- **Points exactly on an edge** belong to exactly one neighbour, the same on every platform (#4).
- **Distances and bearings** differ from 0.1 in their last bits (under 0.6 mm, 2e-4°): the maths
  runs through `libm`, the same bits on every platform (#5).
- **Bug fixes**: 25 island points beyond every admin1's territorial waters (the Aleutians, Maine,
  Nunavut ...) answer instead of raising `KeyError` (#29); 9 ocean points just inside 370.4 km of
  a country get their offshore reference (#5).
- **Type-ahead**: 3 of 2,930 search records differ: typo candidates tied at the edit pool are
  taken by key number, the same on every platform (#7). No `find` answer changed.

### Added

- `placewise.outline(ident, simplify_m=None)`, `Geocoder.outline` and `Client.outline`: a place's
  outline as GeoJSON; `Outline.to_geojson`, `Entity.geojson`; `placewise.io.to_geojson`,
  `write_geojson`, `entity_feature`, `outline_geometry`.
- `Client.parse` and `POST /v1/parse`: location texts read against the packs.
- `placewise sandbox`: the map Sandbox on a loopback server.
- `Place.type` (an admin2's "county", "census division" ...), appended last.
- `placewise.geo`: `nest`, `open_ring`, `planar_signed_area`, `simplify_ring`.
- The data index may list `mirrors` (#8): packs are tried at the index's URL, then at each mirror,
  then at `data.mirrors`, and installed from the first copy whose size and SHA-256 match.

### Speed and memory

With all 14 packs (`benchmarks/bench.py`, one server, `docs/deviations.md`, "Speed and memory"),
against 0.1.0a2 on the same machine: the first lookup takes 1.4 s instead of 6.7 s, a single
lookup 0.47 ms instead of 5.6 ms (median), batches near cities run at 9,700 points/s instead of
1,800, and the process peaks at 2.5 GB instead of 6.1 GB. With the world pack alone a lookup takes
0.04 ms and the process peaks at 467 MB. #9 brought peak memory below its level before #6
(2.85 GB; 3.30 GB after it): the engine decodes each layer's strings once, and builds the
distance tree of each border only when a distance to it is asked.
