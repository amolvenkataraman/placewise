<!-- header:start -->
<div align="center">

<img alt="placewise: Offline geocoding that names places the way people do, plus a geo toolkit. No API bills." src="https://raw.githubusercontent.com/amolvenkataraman/placewise/master/.github/assets/banner.svg" width="100%">

![python: 3.10+](https://img.shields.io/badge/python-3.10%2B-0f6f68?labelColor=15181c&color=0f6f68)
[![licence: Apache-2.0 OR MIT](https://img.shields.io/badge/licence-Apache--2.0%20OR%20MIT-0f6f68?labelColor=15181c&color=0f6f68)](#licence)
[![data: placewise-data](https://img.shields.io/badge/data-placewise--data-0f6f68?labelColor=15181c&color=0f6f68)](https://github.com/amolvenkataraman/placewise-data)

[Why](#why) · [Coverage](#coverage) · [Quick start](#quick-start) · [What it does](#what-it-does) · [Data](#data) · [Status](#status)

</div>

<a href="https://haiscale.amolven.com/M2/"><img alt="HAI Scale M2, Mixed, even split. Placewise's design is mine: the scope, the naming rules, the data and licence choices, the worldview policy and the code structure. AI coding agents wrote much of the code and docs to that design; I steered, reviewed and tested the work. Provided as is and where is, with no warranty." src="https://raw.githubusercontent.com/amolvenkataraman/placewise/master/.github/assets/hai.svg" width="100%"></a>

<sub>Not an official source of place names or boundaries. Full terms: [DISCLAIMER.md](https://github.com/amolvenkataraman/placewise/blob/master/DISCLAIMER.md)</sub>
<!-- header:end -->

**TL;DR:** the free way to turn a GPS point into a place name is "find the nearest big city within
some radius", which is how a photo taken on the Canadian side of Niagara Falls ends up in Buffalo,
New York, and a boat on Lake Ontario ends up in Rochester. The good way is Google's Geocoding API,
which is lovely until you look at the bill: roughly **$5 per 1,000 points**, so naming one 100k-photo
library costs about $500, a location history of a few hundred thousand points about $1,000, and you
pay again every time the data changes, while every place you have ever been goes to Google.
placewise is the third option: the answer a person would give, computed on your own machine, for free.

## Status

> [!WARNING]
> **Early alpha.** It is usable, but expect rough edges and breaking changes.
>
> **Works today:** reverse lookup on the world data (countries, states and provinces, 172k cities,
> airports, time zones by polygon), with full depth for the **US, Canada and India** (municipality,
> county or district, metro area, ZIP / FSA / PIN code, neighbourhoods), first naming rules ("Las
> Vegas" for the Strip, Mississauga for Pearson, Gurugram in Haryana), curated regions (GTA, GTHA,
> Bay Area, Delhi NCR ...), water ("On Lake Ontario"; "Over" given an altitude), US and Canadian parks ("within Yosemite
> National Park"), worldviews (default de facto; `IN` answers India for every area India claims),
> forward search (`placewise.find("Yosemite")`, codes, typos, context such as `country="USA"`;
> `docs/search.md`), location-string parsing, the geo toolkit, track files, privacy tools, a local
> service and a self-hosted web server. Also: 177k notable places (landmarks, stations,
> universities, stadiums), park outlines in 35 European countries, postcodes in 116 more countries,
> town outlines worldwide, precise US/Canada/India borders and islands (a point in Niagara Falls, NY
> is never Canada; Treasure Island is land, not "On San Francisco Bay"), and a readable result card
> (`print(result)`, `placewise lookup 43.65 -79.38`). Speed and accuracy figures are in
> [By the numbers](#by-the-numbers).
>
> **Doesn't work yet:** India city outlines and neighbourhoods (dropped in 2026.12 with the Local
> Government Directory, whose licence placewise can't accept; India's states and districts are
> PIN-code areas),
> UK parks (the European data has had no UK since 2021), full detail for countries beyond the US,
> Canada and India, terrain elevation, roads and trails, the `reverse`/`explain` CLI commands,
> Docker.
>
> **Install:** `pip install --pre placewise` (alpha). Only the world pack installs on first use;
> add country packs with `placewise data install usa can ind`, or turn on auto mode
> (`placewise data mode auto`) to fetch them when a lookup first needs them (see [Data](#data);
> `placewise data status` shows them all).

## By the numbers

What placewise is optimized for (bulk offline, mobile, self-hosted HTTP, browser) and the budget
each use case is held to: `docs/use-cases.md`.

Measured with [`benchmarks/bench.py`](https://github.com/amolvenkataraman/placewise/blob/master/benchmarks/bench.py) on a shared desktop (AMD Ryzen 7 7800X3D,
one thread, Python 3.12), placewise 0.2.0, data 2026.11.1. Run it on your own packs to compare.

**Speed**

| | World pack only | All 14 packs |
|---|---|---|
| First lookup in a fresh process | 0.06 s | 1.4 s (0.8 s with `near=False`) |
| One lookup after that (median / p95) | 0.04 / 0.06 ms | 0.47 / 0.62 ms |
| Batch, `lookup_many`, points near cities | 32,000 points/s | 9,700 points/s; 17,700 with `near=False` |
| Batch, points anywhere on the globe | 42,000 points/s | 15,600 points/s; 22,300 with `near=False` |
| Search, `find` (median / p95, 364 queries) | | 0.7 / 2.2 ms |
| Type-ahead, `suggest` (median / p95) | | 1.7 / 3.7 ms |
| Peak memory | 470 MB | 2.5 GB, after 100k-point batches |

The engine is compiled Rust since 0.2.0. On the same machine 0.1.0a2, the last NumPy release,
took 6.7 s for the first lookup with every pack, 5.6 ms per lookup, and peaked at 6.1 GB
(`docs/deviations.md`, "Speed and memory", with the answers that changed and why). With every pack
installed most of the time goes to `near`: distances to the nearest park, lake, landmark and
postcode outline. `near=False` skips it when only the containing places are needed.

**Budgets** (`benchmarks/budgets.py` on a controlled machine during development, not in CI;
data 2026.11.1, schema-3 packs with their prebuilt indexes; `docs/use-cases.md`, "Checking the
budgets", has the procedure, and "Where the budgets stand" the rest):

| Use case | Measured | Budget |
|---|---|---|
| Bulk, all packs: points per CPU-second per core, every field / `near=False`, warm | 25,000–27,000 / 33,000–39,000 inflated, on a loaded desktop | ≥ 25,000 / 35,000 |
| Bulk, all packs, inflated: own memory per process / 4 processes' PSS | 230 MB / 1.70 GB | ≤ 1 GB / 2 GB |
| Phone: bundled `world-admin` pack (country and admin1 equal `world`'s beyond 40 m of a border) | 7.29 MB | ≤ 8 MB |
| Phone: `world-admin` + a country pack, resident / first lookup | 89–91 MB / 70 ms | ≤ 100 MB / 150 ms |
| Service, all packs: lookup p50 / p99 | 0.47 / 1.3 ms | ≤ 2 / 20 ms |
| Service, all packs: cold start | 1.4–1.6 s (0.64–0.76 s inflated), on a loaded desktop | ≤ 1 s, met inflated |
| Browser: first lookup over HTTP ranges, `world-admin` | 55–88 ms, 0.6 MB fetched | ≤ 300 ms |

**Accuracy** (`tests/e2e`, real packs, public places only)

- Search: **99.7% top-1, 100% top-3** on 364 queries: cities, airports by code, parks, landmarks,
  postcodes, typos, old names (Bangalore, Gurgaon), context (`"Paris", country="US"`). The one miss
  is Manali (the Chennai suburb outranks the hill station).
- Reverse lookup: 137 hand-checked points, plus 33 border and island points (Niagara Falls on both
  sides, Detroit/Windsor, Point Roberts, Derby Line/Stanstead, Raxaul/Birgunj, Treasure Island,
  Alcatraz, Mackinac): all correct.
- India (2026.11.1's LGD-keyed layers): state lines agree with an independent reference for 99.7%
  of points, districts 85%.
- 5,147 Python unit tests, the Rust crates' own tests, 904 end-to-end checks, and 1.3 million
  golden-corpus answers compared on every engine change (`docs/deviations.md`).

**Data** (1.74 million features in 14 packs: 650 MB on disk, 228 MB to download; the base is
49 MB on disk, 14 MB to download)

| | | | |
|---|---|---|---|
| Cities (world) | 172,034 | Postcodes, 116 countries | 867,468 |
| Notable places | 177,600 | US ZIP Code areas | 33,791 |
| Park outlines (US, Canada, Europe) | 203,790 | India PIN-code areas / post offices | 19,628 / 100,138 |
| US places / counties | 32,629 / 3,235 | Canadian municipalities / named places | 5,161 / 25,906 |
| Town outlines (GHS-SMOD) | 39,220 | Lakes / named reservoirs | 4,659 / 1,222 |
| Airports | 6,146 | Disputed areas (worldviews) | 99 |

**Code**: about 30,000 lines of Python and 22,000 of Rust (the engine, search, pack reader and
store, in `crates/`), NumPy the only runtime dependency, Python 3.10+; one abi3 wheel per platform.

## Coverage

<table>
<tr>
<th>placewise</th>
<th>A nearest-point library (reverse_geocoder and the like)</th>
</tr>
<tr>
<td><a href="https://github.com/amolvenkataraman/placewise-data#readme"><img src="https://raw.githubusercontent.com/amolvenkataraman/placewise-data/main/coverage/map.svg" alt="World map of what placewise answers by country: green for the US and Canada, light blue where municipal boundaries name the city, yellow for most of the world, orange for much of Africa"></a></td>
<td><a href="https://github.com/amolvenkataraman/placewise-data#compared-with-a-nearest-point-library"><img src="https://raw.githubusercontent.com/amolvenkataraman/placewise-data/main/coverage/map-library.svg" alt="The same map for a nearest-point library, modelled: every country yellow or below, no extras"></a></td>
</tr>
</table>

What a lookup answers in each country for 90% of its people, from red (no data) through yellow
(the nearest city point, with the limits below) and blue (municipal or official boundaries) to
green (accurate, with extras such as counties, postcode areas and parks). The library's map is
modelled from the same coverage report: the nearest GeoNames point is at best yellow and has no
extras. The maps follow the newest data release in progress; the levels, and every country's
row, are in placewise-data's [README](https://github.com/amolvenkataraman/placewise-data#readme) and [`coverage/map.md`](https://github.com/amolvenkataraman/placewise-data/blob/main/coverage/map.md).

Detailed data is built for the **United States, Canada and India**. Everywhere else is covered by
world-wide datasets, so answers are sensible but coarser. ●●● official boundaries at full detail ·
●● good, approximate in places · ● basic (nearest point or coarse outline) · — not available.

| Layer | United States | Canada | India | Europe & UK | Asia-Pacific | Latin America & Caribbean | Africa & Middle East |
|---|---|---|---|---|---|---|---|
| Country | ●●● | ●●● | ●●● | ●● | ●● | ●● | ●● |
| State / province (admin1) | ●●● Census | ●●● StatCan | ●●● states from PIN areas | ●● Natural Earth 1:10m | ●● | ●● | ●● |
| County / district (admin2) | ●●● Census counties | ●●● census divisions | ●● India Post districts (from PIN areas) | — | — | — | — |
| City / locality | ●●● incorporated places + CDPs, ZIP postal city | ●●● municipalities + named places (CGNDB) | ●● nearest GeoNames city | ●● town outline (GHS-SMOD, optional pack `world-towns`) or nearest GeoNames city | ●● | ●● | ●● |
| Neighbourhood | ●● GeoNames sections | ●● CGNDB neighbourhoods | ● post-office areas | ● GeoNames sections | ● | ● | ● |
| Metro / region | ●●● metro areas (CBSA/CSA) + curated (Bay Area …) | ●●● CMAs + curated (GTA, GTHA …) | ●● curated (Delhi NCR, MMR, BMR) | — | — | — | — |
| Postal code | ●●● ZIP areas (ZCTA), optional pack `usa-zip` | ●● FSA (first 3 characters) | ●●● PIN-code areas | ● nearest GeoNames postcode point, optional pack `world-postal` (UK: outward codes) | ● | ● | ● (few countries) |
| Time zone | ●●● by county | ●●● by division | ●●● | ●● by admin1 | ●● | ●● | ●● |
| Parks & protected areas | ●●● NPS, USFS, state (PAD-US); city and county parks: optional pack `usa-parks-local` | ●●● CPCAD (no city parks) | ● Wikidata points ("near" only) | ●●● EEA nationally designated areas, 35 countries (no UK), optional pack `eur-parks` | ● Wikidata points | ● | ● |
| Lakes, rivers, seas | ●● Natural Earth + HydroLAKES + Global Dam Watch reservoirs ≥ 10 km² | ●● | ●● (many lakes unnamed) | ●● | ●● | ●● | ●● |
| Airports | ●●● OurAirports + city served | ●●● | ●●● | ●●● | ●●● | ●●● | ●●● |
| Notable places | ●●● ~38k (Wikidata) | ●● ~4k | ●● ~12k | ●●● | ●● | ●● | ● |
| Search (name → place) | ●●● every layer above | ●●● | ●●● incl. old names (Bangalore, Gurgaon) | ●● cities, admin1, water, parks, landmarks | ●● | ●● | ●● |

Worldviews: the default is de facto (who administers the ground); `worldview="IN"` answers India,
with its state, for every area India claims; `"CN"` puts Taiwan, Hong Kong and Macau in China
(`docs/worldviews.md`).

**Current limitations**

- Outside the US, Canada and India the city is the nearest notable GeoNames place, not a municipal
  boundary, and state lines are Natural Earth's 1:10m outlines (a few hundred metres off at borders;
  where a US, Canadian or Indian pack's state or province holds the point, it decides the country:
  Niagara Falls, New York; Treasure Island; Petrapole, `docs/naming.md`).
- Outside those three countries admin1 is Natural Earth's first-level unit, which for France and
  Italy is the department or province (Seine-et-Marne, not Île-de-France) and for the UK and
  Ireland the county. The 2026.11.1 world pack gives some in the local language (Noord-Holland,
  Nordrhein-Westfalen); packs built after it carry Natural Earth's English names (North Holland),
  keeping the local name for search, and each unit's region (Île-de-France) as data.
- "At" an airport is a radius around its reference point that follows the airport's size (2.5 km
  large, 1 km medium), not its outline (`docs/naming.md`, "Airports").
- India's states and districts are unions of PIN-code areas, as India Post files them: its
  directory (May 2024) lacks 56 districts created since (Andhra Pradesh's 2022 districts, Ladakh's
  2024 ones), which answer as the district they came from. India has no city outlines or
  neighbourhoods since 2026.12 (the city is the nearest notable GeoNames place) and no open park
  outlines.
- Canada's postal data stops at the FSA (M5V); full six-character postcodes aren't open data.
- Lakes under 10 km² and rivers below Natural Earth's detail are missing; HydroLAKES names are sparse
  outside North America.
- Parks outside the US, Canada and Europe are points with a radius, so they're "near", never "within";
  Europe's outlines skip the UK and Türkiye, and some national parks keep their local-language name.
- Search ranks well-known places first; very small or ambiguous names may need a `country=` or
  `near=` hint. It finds a place by any name in the open packs (local, English and, with names
  packs, other languages); published packs carry names in local languages from 0.3.0's data on.
- Names in local languages come from open sources (Wikidata, GeoNames, CLDR, Natural Earth,
  national gazetteers): small places often have only their stored name, and English is best
  effort (`docs/naming.md`, "Names in local languages").
- No street addresses or house numbers (not a goal).

**Planned**

- India: town and village points, satellite-city roll-ups, more metro regions (HMDA, CMDA, PMRDA),
  park outlines if an openly licensed source appears.
- US and Canada: county subdivisions (New England towns), city neighbourhood polygons from open city
  portals, smaller lakes.
- World: municipal outlines where an openly licensed global source allows (geoBoundaries), a fame
  signal for towns so search ranks famous small places (Manali) over bigger namesakes, park outlines
  for the UK.
- Speed: build the parks and water distance indexes lazily by region, so a full install's first
  lookup and nearby search get closer to the core packs' speed.
- A few more countries at full depth only where the government data is as good and stable as the US
  and Canada's (candidates: New Zealand, Australia, UK).

## Why

Most offline geocoders (and many apps built on GeoNames) label a point with the nearest place above
some population inside a radius. It's simple and it's wrong in ways people notice immediately:

| Point | Nearest-city radius answer | placewise | Why the radius gets it wrong |
|---|---|---|---|
| Fort Erie, Ontario | Buffalo, New York (country: Canada) | Fort Erie, Ontario, Canada | City and country come from opposite sides of the border |
| The Las Vegas Strip | Paradise | Las Vegas (in Paradise CDP) | Legally correct, but nobody says Paradise |
| Emeryville, California | Oakland | Emeryville | A small incorporated city next to a big one |
| Toronto Pearson airport | Toronto | at YYZ, Mississauga | No airport awareness; the airport isn't in Toronto |
| Gurugram, Haryana | Delhi, state Delhi | Gurugram, Haryana · Delhi NCR | The nearest place is across a state line |
| A boat on Lake Ontario | Rochester, 50 km away | On Lake Ontario | Water has no cities, so the radius reaches for one |
| Mid-Atlantic, 50 N 30 W | a town 1,176 km away | On the North Atlantic Ocean (Over, given a flight's altitude) | Same, but worse |
| Yosemite Valley | Yosemite Valley | Yosemite Valley · Yosemite National Park | No park layer |

And the alternatives:

| Option | Cost | Catch |
|---|---|---|
| Google Geocoding API | ~$5 per 1,000 requests after a small free allowance | Every coordinate goes to Google; terms restrict storing and reusing results |
| Mapbox, HERE, OpenCage, LocationIQ | Cheaper than Google, still metered | Coordinates leave your machine; storage terms vary; rate limits for bulk history |
| Self-hosted Nominatim / Photon / Pelias | Free | ~1 TB of disk and 64 GB+ of RAM for the planet, hours to import, ops work; "city" follows OSM tagging |
| reverse_geocoder and similar | Free, tiny | The same nearest-city radius as above |
| **placewise** | Free; a few MB of code, data packs of tens of MB per region | No street addresses or house numbers (not a goal) |

placewise works from real boundaries (municipalities, counties, census areas, postal areas, water
bodies, parks) built from open government and open-data sources, and only falls back to "nearest
city" where nothing better exists. Every answer says which dataset and rule produced it, and you
can override any of it.

It is built for everyone from someone who just wants their Yosemite photos labelled to GIS
professionals: plain words on the simple path, precise terms (EPSG codes, ellipsoids, error
bounds) one step away.

## Quick start

```
pip install --pre placewise
placewise data install usa usa-zip can        # detail beyond the world pack; or: placewise data mode auto
```

```python
import placewise

r = placewise.lookup(43.6426, -79.3871)       # downloads the world pack on first use
r.label                                       # "Toronto, Ontario, Canada"
r.admin1.codes, r.tz, r.airport               # ISO codes, "America/Toronto", Nearby(YTZ, 1.8 km)
placewise.Geocoder().lookup_many(lats, lons)  # vectorised: 1,400 to 15,000 points/s (By the numbers)

r = placewise.lookup(36.1147, -115.1728)      # the Las Vegas Strip; needs the usa pack (and usa-zip for postal)
r.locality.name, r.sublocality.name           # "Las Vegas", "Paradise" (the census place)
r.postal.name, r.admin2.name                  # "89109", "Clark County"

placewise.lookup(35.9208, 74.3089, worldview="IN").label   # "Gilgit, Ladakh, India" (docs/worldviews.md)

placewise.find("Yosemite")[0]                 # Entity: place, a point inside it, bbox, radius, context
placewise.find("Paris", country="USA")[0]     # Paris, Texas; also admin1=, near=, within=, kinds=
placewise.find("YYZ")[0].place.name           # "Toronto" (the city it serves); kinds="airport" for the airport
placewise.get("census:0646870")               # by id; placewise.suggest("Mississ") for type-ahead
placewise.outline("iso:US-CA", simplify_m=500)  # its outline as GeoJSON (docs/search.md)

from placewise.text import parse_location
parse_location("US-CA-Menlo Park; Remote - US and Canada")  # structured places, offline
```

`print(r)` shows a readable card (the label and coordinates, then one aligned line per field with
its source; `r.card()` adds colour on a terminal, Jupyter shows a table); `repr(r)` stays exact.
From the command line: `placewise lookup 43.6426 -79.3871` prints the card (`--json`,
`--worldview IN`, `--packs DIR`), `placewise lookup --csv points.csv --out named.csv` names a
whole file (lat/lon columns; `--lat-column`, `--lon-column`), and `placewise find "Lake Tahoe"`
prints a card per place found (`--json` for Entities).
The same lookups run as a local service or a self-hosted web server (`placewise serve`, see
`docs/self-hosting.md`), with `placewise.Client` offering the identical interface.

## What it does

- **Forward search** (`docs/search.md`): names, aliases, codes (IATA, postal, ISO, Wikidata),
  typos and prefixes to places with a point inside, box, radius, outline and context; context
  from the text ("Paris, TX") or arguments (country, state, near, bbox, within, kinds).
- **Reverse lookup** (`docs/naming.md`): three names per point (sublocality, locality, city),
  county or district, metro and curated regions, postal area, time zone (by polygon), nearest
  airport, water body (`docs/water.md`), parks (`docs/parks.md`), with the source of every field.
- **Names in local languages** (`docs/naming.md`): `name` is the name people there use (東京,
  Montréal, சென்னை), `name_en` the English one, `names` every name with its language, kind and
  source; `languages=["en"]` per call, `names.languages` and per-region `names.regions` in the
  settings.
- **Area lookup** (`docs/area-lookup.md`): the answer for a whole box or polygon, proven field by
  field, or which fields straddle it (`lookup_area`, npm's `lookupArea`, and in the Sandbox).
- **Worldviews** (`docs/worldviews.md`): de facto by default; per-country views (e.g. `IN`, `CN`)
  and an operator lock for services that must follow one country's map.
- **Overrides** (`docs/overrides.md`): rename, relabel, add or hide places, from the repo, your app
  or a local file.
- **Location search** (`docs/text-parsing.md`): parse messy place strings ("Greater Toronto Area",
  "Remote - EMEA", "Bengaluru (BLR)") into structured places, with filters that explain themselves.
- **Countries and groups** (`docs/world.md`): `placewise.world` for countries, subdivisions, 72
  country groups with dated memberships (EU, Schengen, NATO, EMEA ...) and country profiles.

## Geo toolkit (`placewise.geo`), no data needed

```python
from datetime import date
from placewise import geo

geo.distance(43.6532, -79.3832, 45.5019, -73.5674)                       # km, haversine
geo.distance(43.6532, -79.3832, 45.5019, -73.5674, method="geodesic")    # Karney, WGS84
geo.initial_bearing(43.65, -79.38, 45.50, -73.57)                        # degrees
geo.destination(43.65, -79.38, bearing=45, distance_km=10)
geo.parse("43°38′33.2″N 79°23′13.4″W")                                   # also Google/Apple/OSM URLs
geo.to_utm(43.6426, -79.3871)                                            # also UPS, MGRS, ECEF, ENU
geo.plus_code_encode(43.6426, -79.3871)
geo.sun_times(43.6426, -79.3871, date(2026, 6, 21))
```

Also: geohash, map tiles and quadkeys, encoded polylines, line simplification, nearest point on a
line, spherical areas, antimeridian-aware bounding boxes, a two-stage polygon index for detailed
GeoJSON or shapefile boundaries, and a registry of every coordinate system used with its EPSG code
(`placewise.constants.crs`).

## Tracks (`placewise.tracks`, `placewise.io`)

```python
from placewise.tracks import Track

track = Track.read("ride.fit")        # GPX, FIT, TCX, KML/KMZ, GeoJSON, NMEA or CSV, detected from content
track = track.clean()                 # sort, dedupe, drop invalid fixes, remove spikes, split gaps
track.stats()                         # distance, moving time, elevation gain, speeds, heart rate
track.position_at(photo_times)        # where you were at each time (great-circle interpolation)
track.stays()                         # places you stopped, with gap bridging
```

Readers and writers need no dependencies (FIT is decoded from the public spec). Operations include
Kalman smoothing, thinning, resampling, splits and best efforts, camera clock-offset estimation for
photo geotagging, trips, travel modes, flights, time inside an area, border crossings, days per
country, merging recordings from several devices, and route comparison (Hausdorff, Fréchet,
corridor overlap, deviations).

## Privacy (`placewise.privacy`)

```python
from placewise import privacy

key = b"..."                          # at least 16 secret bytes, kept and reused
shared = privacy.apply(track, privacy.preset("public_share"), key)
```

Privacy zones whose cut points don't give away the hidden place, secret-length trimming, keyed grid
snapping, geo-indistinguishable noise, time coarsening, and an audit of what a track reveals. Every
tool documents what it does *not* protect against.

## Data

The base install is just the **world** pack (14 MB to download in data 2026.11.1, about 38 MB from 2026.12), installed on first
use. Everything else is a pack you add, by hand or on demand:

```
placewise data status                 # mode, installed packs and their size on disk, what auto mode fetches
placewise data mode                   # how packs arrive: manual (default), auto or locked
placewise data mode locked            # never download anything (written to placewise.toml)
placewise data mode auto --kinds country,parks,water   # auto mode may fetch these kinds of pack
placewise data install usa            # download, verify and install a pack (and any it requires)
placewise data list                   # installed and available packs, every version
placewise data update                 # newer versions (never automatic, never deletes)
placewise attribution                 # the installed packs' sources, licences and credits (--all, --short)
```

**Modes** (`data.mode` in `placewise.toml`, `PLACEWISE_DATA_MODE`, `placewise data mode`):

- **auto** (opt in with `placewise data mode auto`): the first lookup batch with points in the US installs `usa`, a point in
  Canada `can`, and so on, once, before the batch runs, with a log line naming the pack and its
  size. Only the kinds in `data.auto_packs` are fetched, by default `country` packs, the ones that
  change the main answer (city, county, metro area, postal code). Add `parks`, `water`,
  `notable`, `postal` or `towns` to fetch those too (`PLACEWISE_DATA_AUTO_PACKS=country,parks`).
  From release 2026.12 many packs are split by region: a point in Japan then fetches `jpn` and,
  with `postal`, `jpn-postal`, and asking for names in a language (`languages=["ja"]`,
  `names.languages`) fetches its names packs. Every pack fetched is of the release installed; once
  a newer one is out, auto mode fetches nothing more until `placewise data update`. A search
  that asks for a kind (`find("Banff", kinds="park", country="CA")`) fetches that kind's packs for
  its country (`can-parks`) even when it isn't in `auto_packs`. Installed packs are used straight
  away; a lookup that needs nothing new doesn't download anything (auto mode plans from the cached
  index, fetching a fresh one only when that is over a week old). Fetching a country pack does tell the download host which
  country you looked up; choose `manual` or `locked` if that matters to you.
- **manual** (the default): packs arrive only with `placewise data install`; the world pack still
  installs on first use. A lookup that a missing pack would improve logs once which pack to install.
- **locked**: never download anything, not even the index; use exactly what is installed (a
  missing world pack is an error). `--offline` and `data.offline = true` (the older spelling)
  mean locked whatever the mode. Servers and read-only deployments should run locked.

**Share-alike packs** (`data.share_alike` in `placewise.toml`, `PLACEWISE_DATA_SHARE_ALIKE`,
`placewise data share-alike on|off`; default off): the `-sa` packs hold OpenStreetMap data under
the ODbL 1.0. Without the setting none is ever installed, fetched or answered from; with it they
are treated like any other pack, and `placewise attribution` adds the OpenStreetMap credit you
then owe. The npm package's option is `shareAlike: true`. They fill admin levels no
attribution-only source has (decided 2026-12-16, placewise-data#10): China's counties, India's
current districts and its tehsils, Russia's municipal districts, admin 2 and 3 of Iran, Algeria,
Israel, Jordan and Albania, Morocco's communes, and Hong Kong's, Macao's, Kosovo's and Nicaragua's
admin 2, in `chn-sa`, `ind-sa`, `rus-sa`, `dza-sa` and `world-country-sa` (37.9 MB together). They
add a `Result.admin3` and, on any answer drawn from them, `sources["licence"] = "ODbL-1.0"`.
What using, publishing or bundling them asks of you (usually nothing for private use, a credit
for public use): [docs/share-alike.md](docs/share-alike.md).

The default keeps the base lean: only the world pack until you install more. Auto mode with its
default kinds fetches only country packs, and only for the countries you look up. Sizes for the
2026.11 data on disk:

| Pack | On disk | What it adds |
|---|---|---|
| `world` (base) | 49 MB | countries, states/provinces, 172k cities, airports, time zones, worldviews, search |
| `usa` | 69 MB | states, counties, places, metro areas, ZIP postal cities |
| `can` | 88 MB | provinces, divisions, municipalities, metro areas, FSAs, named places |
| `ind` | 68 MB | states, districts, cities, PIN-code areas, post offices, neighbourhoods |
| `usa-zip` | 53 MB | US ZIP Code areas (without it US points have no postal code) |
| `usa-parks` | 63 MB | national, state and regional parks and forests (PAD-US) |
| `usa-parks-local` | 42 MB | city and county parks |
| `can-parks` | 18 MB | protected and conserved areas (CPCAD) |
| `eur-parks` | 38 MB | park outlines in 35 European countries (EEA) |
| `world-parks` | 2 MB | national parks and reserves elsewhere, as points |
| `world-water` | 52 MB | seas, rivers, lakes ≥ 10 km², named reservoirs, surface elevations |
| `world-notable` | 46 MB | 177k landmarks, stations, universities, stadiums |
| `world-postal` | 57 MB | postcode points in 116 countries outside the US, Canada and India (`docs/postal.md`) |
| `world-towns` | 8 MB | town and city outlines outside the US, Canada and India (GHS-SMOD) |

Everything together is about 650 MB; the US, Canada and India core (`world`, `usa`, `can`, `ind`)
about 275 MB. `placewise data status` shows the current ones.

Everything placewise downloads lives in `~/.placewise/` unless configured otherwise (`--data-dir`,
`PLACEWISE_DATA_DIR` or `data.data_dir` in `placewise.toml`; `placewise data where` prints it).
Packs are memory-mapped and checksummed (format: `docs/pack-format.md`). Data sources are listed in
`src/placewise/sources/`, one JSON file per purpose (boundaries, places, regions, postal codes,
airports ...) giving the sources used in each region, and `ATTRIBUTION.md` is generated from them,
so an app that ships placewise data can link to that one file.

Packs are published as release assets of `amolvenkataraman/placewise-data` (`index-v3.json` plus
one `.pw` per pack; `index.json` and its `.tar.xz` archives stay frozen at data 2026.11.1, and every
release carries the same `index.json` pointing there); any copy
of a release's files works as a mirror (`--index-url`, `--mirror`, `data.mirrors` or
`PLACEWISE_DATA_MIRRORS`; a URL or a local directory): a pack is installed from the first copy that
sends the bytes the index names, trying your mirrors before the official host
(`docs/self-hosting.md`, "Hosting a mirror"). To use one copy for everything, GitHub's or your own,
give its address once: `PLACEWISE_INDEX_URL`, `data.index_url` or `--index-url` takes a release's
URL, a directory, or just an `index-v3.json`, which lists every pack's SHA-256 and the mirrors that
have the packs.

From 0.3.0, a release lists schema-3 packs in `index-v3.json`: one `<name>-<version>.pw` file
per pack, 1.3× the `.tar.xz` but installed as downloaded (about half a schema-2 directory) and
readable by HTTP range requests without installing (`docs/pack-format.md`, "Schema 3"). placewise
uses `index-v3.json` when a release has one. `data.storage` keeps installed `.pw` packs
`compressed` (the default) or `inflated` (every section raw: about twice the disk, less memory
with every pack in use), and `data.storage_packs = ["world:inflated"]` sets it per pack.
**`index.json` is frozen at data 2026.11.1** (decided 2026-12-16; this replaces the six-month
deprecation window announced before). placewise 0.1.x and 0.2.x read only `index.json` and `.tar.xz`
archives: they stay on data 2026.11.1, which stays published unchanged, and no later release
publishes a `.tar.xz`. Those versions read the latest release's `index.json`, so every later
release carries the same frozen `index.json`, whose packs download from the 2026.11.1 release:
they keep installing data 2026.11.1 with no setting changed (`docs/pack-format.md`,
"Compatibility and migration").

Every release from 0.3.0 on also carries `build-manifest.json` (the code and lockfile commits it
was built from and the sha256 of every input and output) and Sigstore attestations of its files,
made by placewise-data's attest workflow when the release is published; a rebuild from the same
lockfile and raw archive gives the same bytes. Checking installed packs: `placewise data verify
--provenance` (`pip install 'placewise[provenance]'`, or the GitHub CLI); checking a download:
`gh attestation verify <file> --repo amolvenkataraman/placewise-data` ([docs/determinism.md](docs/determinism.md#attestations)).

## Settings

Settings come from shipped defaults, then `placewise.toml` (`./placewise.toml`, else the user
config folder, or `$PLACEWISE_CONFIG`), then environment variables, then keyword arguments
(`placewise.load_settings(near_airport=5)`). Environment variables are
`PLACEWISE_<SECTION>_<KEY>` (`PLACEWISE_NEAR_AIRPORT=5`, `PLACEWISE_DATA_MODE=locked`).
**placewise reads every `PLACEWISE_*` variable and rejects one it doesn't know** with an error that
names it, so a typo never silently does nothing; an app must name its own settings with another
prefix (`MYAPP_PLACES_DB`, not `PLACEWISE_MYAPP_DB`). The only other names it takes are
`PLACEWISE_CONFIG` (the settings file) and `PLACEWISE_KEYS_FILE` (the server's API keys).

## Conventions

- Coordinates are WGS84 degrees, always in `(lat, lon)` order (GeoJSON uses `(lon, lat)`).
- Every function accepts scalars or numpy arrays and broadcasts; scalars in, plain floats out.
- Distances are kilometres unless a name ends in `_m`.
- Names are local by default (`names.languages = ["local"]`); ask for `["en"]` for English labels.
- Standard coordinate systems only (no obfuscated ones like GCJ-02).

## Licence

The code is licensed under either of the [Apache License, Version 2.0](LICENSE-APACHE) or the
[MIT license](LICENSE-MIT), at your option (see also [NOTICE](NOTICE)). Unless you state otherwise,
any contribution you intentionally submit for inclusion in this work, as defined in the Apache-2.0
license, is dual licensed as above, without any additional terms or conditions.

The data packs keep their sources' licences (`ATTRIBUTION.md`); placewise's own contribution to the
packs, and its curated datasets in the placewise-data repository, are CC BY 4.0. Every pack used by
default is attribution-only; the opt-in share-alike `-sa` packs are OpenStreetMap data under the
ODbL 1.0, each licensed as a whole ([docs/share-alike.md](docs/share-alike.md)). The package also
ships a few small tables generated from data (cities from GeoNames and placewise's curated names,
regions and country groups, CC BY 4.0; currency codes from Unicode CLDR, Unicode License v3), so
the package as a whole is `(Apache-2.0 OR MIT) AND CC-BY-4.0 AND Unicode-3.0`; [NOTICE](NOTICE)
lists them.

## Disclaimer

placewise and its data packs are provided "as is" and "where is", with no warranty of any kind and
no legal liability for their use. Names, boundaries and other data may be wrong or out of date and
are not an official determination of any territory's status. See [DISCLAIMER.md](DISCLAIMER.md).

## Development

```
uv sync                 # creates .venv with the dev tools, building placewise._core (Rust)
uv run pytest           # tests
uv run ruff check .     # lint
uv run ruff format .    # format
cargo clippy --workspace --all-targets -- -D warnings   # Rust lint (docs/code-structure.md, "Rust crates")
cargo test --workspace
```

Requires Python 3.10+ and, to build from source, a Rust toolchain (stable): the package builds with
maturin, and its compiled module `placewise._core` comes from `crates/` (wheels need neither). The runtime depends on numpy only. `packbuild/` (not shipped) turns public datasets into packs.

### Try the Sandbox

The Sandbox ([docs/sandbox.md](docs/sandbox.md)) is a local map of the packs and what placewise
answers at any point. From a checkout, with [mise](https://mise.jdx.dev) and Rust (rustup) installed:

```
mise trust                                    # once per checkout
mise run sandbox                              # then open the address it prints
```

This builds the engine and the page from the checkout, so it shows your local changes; the first
build takes a few minutes. The page says what it will download (about 73 MB, then a few MB for each
region you zoom into) and fetches nothing until you agree. To use your own packs, an unreleased
build's included, pass `--packs path/to/packs`; a relative path starts at the checkout's root. Other
`placewise sandbox` options (`--port`, `--open`, `--decisions`, `--coverage`) work too.
