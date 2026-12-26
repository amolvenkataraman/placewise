<!-- header:start -->
<div align="center">

<img alt="placewise: Offline geocoding that names places the way people do, plus a geo toolkit. No API bills." src="https://raw.githubusercontent.com/amolvenkataraman/placewise/master/.github/assets/banner.svg" width="100%">

![python: 3.10+](https://img.shields.io/badge/python-3.10%2B-0f6f68?labelColor=15181c&color=0f6f68)
[![licence: Apache-2.0 OR MIT](https://img.shields.io/badge/licence-Apache--2.0%20OR%20MIT-0f6f68?labelColor=15181c&color=0f6f68)](#licence)
[![data: placewise-data](https://img.shields.io/badge/data-placewise--data-0f6f68?labelColor=15181c&color=0f6f68)](https://github.com/amolvenkataraman/placewise-data)

[Why](#why) · [Quick start](#quick-start) · [What it does](#what-it-does) · [Coverage](#coverage) ·
[Data](#data) · [Docs](#documentation)

</div>

<a href="https://haiscale.amolven.com/M2/"><img alt="HAI Scale M2, Mixed, even split. Placewise's design is mine: the scope, the naming rules, the data and licence choices, the worldview policy and the code structure. AI coding agents wrote much of the code and docs to that design; I steered, reviewed and tested the work. Provided as is and where is, with no warranty." src="https://raw.githubusercontent.com/amolvenkataraman/placewise/master/.github/assets/hai.svg" width="100%"></a>

<sub>Not an official source of place names or boundaries. Full terms: [DISCLAIMER.md](https://github.com/amolvenkataraman/placewise/blob/master/DISCLAIMER.md)</sub>
<!-- header:end -->

placewise names a GPS point the way a person would, on your own machine, for free. No API, no
per-request bill, and no coordinate leaves your computer.

The usual free answer is "the nearest big city", which puts a photo from the Canadian side of
Niagara Falls in Buffalo, New York, and a boat on Lake Ontario in Rochester. The good answer is
Google's Geocoding API, at about $5 per 1,000 points: some $500 for a library of 100,000 photos, and
every place you have been goes to Google. placewise is the third option.

> [!WARNING]
> **Alpha.** It works, but expect breaking changes before 1.0. What changed is in the
> [changelog](https://github.com/amolvenkataraman/placewise/blob/master/CHANGELOG.md).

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
| Eldorado National Forest, 18 km east of Pollock Pines | Pollock Pines | Eldorado National Forest, California | The point is in no town, so the radius names one it isn't in |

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

## Quick start

The 0.3.0 release candidates are wheels on the
[GitHub release](https://github.com/amolvenkataraman/placewise/releases), not on PyPI, which gets
final versions only:

```
pip install --pre placewise --find-links https://github.com/amolvenkataraman/placewise/releases/expanded_assets/v0.3.0-rc.4
placewise data install usa usa-zip can        # detail beyond the world pack; or: placewise data mode auto
```

```python
import placewise

r = placewise.lookup(43.6426, -79.3871)       # downloads the world pack on first use
r.label                                       # "Toronto, Ontario, Canada"
r.admin1.codes, r.tz, r.airport               # ISO codes, "America/Toronto", Nearby(YTZ, 1.8 km)

r = placewise.lookup(36.1147, -115.1728)      # the Las Vegas Strip, with the usa and usa-zip packs
r.locality.name, r.sublocality.name           # "Las Vegas", "Paradise" (the census place)
r.postal.name, r.admin2.name                  # "89109", "Clark County"

placewise.lookup(35.6812, 139.7671, languages=["en"]).label  # names are local by default: ask for English
placewise.lookup(35.9208, 74.3089, worldview="IN").label     # as India's government sees it: in Ladakh, India

placewise.find("Yosemite")[0]                 # search: the place, a point inside it, its box and radius
placewise.find("Paris", country="USA")[0]     # Paris, Texas
placewise.suggest("Mississ")                  # type-ahead
placewise.Geocoder().lookup_many(lats, lons)  # many points at once, far faster per point
```

`print(r)` shows a readable card with the source of every field. From the command line:

```
placewise lookup 43.6426 -79.3871             # the same card; --json for the data
placewise lookup --csv points.csv --out named.csv
placewise find "Lake Tahoe"
placewise serve                               # an HTTP API; placewise.Client speaks it
placewise sandbox                             # a map of the data and what it answers
```

## What it does

- **[Reverse lookup](https://github.com/amolvenkataraman/placewise/blob/master/docs/naming.md)**:
  three names per point (neighbourhood, locality, city), county or district, metro area, postal
  area, time zone, nearest airport,
  [water](https://github.com/amolvenkataraman/placewise/blob/master/docs/water.md) and
  [parks](https://github.com/amolvenkataraman/placewise/blob/master/docs/parks.md), with the source
  of each.
- **[Forward search](https://github.com/amolvenkataraman/placewise/blob/master/docs/search.md)**:
  names, codes, typos and prefixes to places with a point inside, box, radius and outline.
- **[Names in local
  languages](https://github.com/amolvenkataraman/placewise/blob/master/docs/naming.md#names-in-local-languages)**:
  東京, Montréal, சென்னை, with the English name beside them, or in the languages you ask for.
- **[Area lookup](https://github.com/amolvenkataraman/placewise/blob/master/docs/area-lookup.md)**:
  what holds all over a box or polygon, proven.
- **[Worldviews](https://github.com/amolvenkataraman/placewise/blob/master/docs/worldviews.md)**:
  contested places by who holds the ground, or as a given country sees them. Every contested answer
  cites a reviewed decision.
- **[Overrides](https://github.com/amolvenkataraman/placewise/blob/master/docs/overrides.md)**:
  rename, add or hide places with a small file of rules.
- **[Location
  text](https://github.com/amolvenkataraman/placewise/blob/master/docs/text-parsing.md)**: "Greater
  Toronto Area", "Remote - EMEA" or "Bengaluru (BLR)" read into places.
- **[Countries and
  groups](https://github.com/amolvenkataraman/placewise/blob/master/docs/world.md)**: countries,
  subdivisions, and groups such as the EU, with dated memberships.
- The same engine in the browser and Node, as [the npm
  package](https://github.com/amolvenkataraman/placewise/blob/master/docs/wasm.md), and in
  [Rust](https://github.com/amolvenkataraman/placewise/blob/master/docs/rust-api.md).

With every pack open, one lookup takes about half a millisecond. On 364 test searches the right
place comes first 99.7% of the time.
[Benchmarks](https://github.com/amolvenkataraman/placewise/blob/master/docs/benchmarks.md) has the
rest.

## Coverage

**Coming next (preview, not released yet):** with official town borders, 11 European countries turn
light green, and Japan and Iceland dark blue. The colours are estimates until that data is released.

<a href="https://github.com/amolvenkataraman/placewise-data#readme"><img src="https://raw.githubusercontent.com/amolvenkataraman/placewise-data/main/coverage/map-preview.svg" alt="Preview map, not released: with the new official borders and parks, 11 European countries are light green, Japan and Iceland dark blue"></a>

**Today**, with the newest measured data:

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

The colour is what a lookup answers for 90% of a country's people: red is no data, yellow the
nearest city point, blue municipal or official boundaries, green those plus extras such as postcode
areas and parks. Every country's row is in
[placewise-data](https://github.com/amolvenkataraman/placewise-data/blob/main/coverage/map.md).

- **United States, Canada, India**: official boundaries down to the postal area. India has no city
  outlines, and its districts are India Post's.
- **Almost everywhere else**: countries, states, counties or districts, and the nearest notable city
  rather than its boundary. Postcodes in about 120 countries.
- **Not covered**: street addresses and house numbers (not a goal), roads and trails, terrain.
  Outside the US and Canada parks are points, so "near" and never "within".

## Toolkits

These need no data.

**Coordinates** (`placewise.geo`)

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

**Tracks** (`placewise.tracks`, `placewise.io`)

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

**Privacy** (`placewise.privacy`)

```python
from placewise import privacy

key = b"..."                          # at least 16 secret bytes, kept and reused
shared = privacy.apply(track, privacy.preset("public_share"), key)
```

Privacy zones whose cut points don't give away the hidden place, secret-length trimming, keyed grid
snapping, geo-indistinguishable noise, time coarsening, and an audit of what a track reveals. Every
tool documents what it does *not* protect against.

## Data

Only the **world** pack installs by itself, on first use. Everything else is a pack you add, or let
placewise fetch when a lookup first needs it:

```
placewise data status          # what is installed, and what auto mode would fetch
placewise data mode auto       # fetch country packs on demand (it tells the download host which country)
placewise data mode locked     # never download anything
```

[The data guide](https://github.com/amolvenkataraman/placewise/blob/master/docs/data.md) lists every
pack with its size, and covers mirrors, offline use and checking what you downloaded.
[Choosing packs](https://github.com/amolvenkataraman/placewise/blob/master/docs/choosing-packs.md)
says what a city lookup, a hiking app and a server install, and the
[data policy](https://github.com/amolvenkataraman/placewise/blob/master/docs/data-policy.md) what an
update costs and how long a version gets new data. Settings come
from `placewise.toml`, `PLACEWISE_*` variables and arguments
([settings](https://github.com/amolvenkataraman/placewise/blob/master/docs/data.md#settings)).

Coordinates are WGS84 degrees, always `(lat, lon)`. Distances are kilometres unless a name ends in
`_m`.

## Documentation

[All the guides](https://github.com/amolvenkataraman/placewise/blob/master/docs/README.md) · [Python
API](https://github.com/amolvenkataraman/placewise/blob/master/docs/python-api.md) ·
[Self-hosting](https://github.com/amolvenkataraman/placewise/blob/master/docs/self-hosting.md) ·
[Changelog](https://github.com/amolvenkataraman/placewise/blob/master/CHANGELOG.md) ·
[Contributing](https://github.com/amolvenkataraman/placewise/blob/master/CONTRIBUTING.md) ·
[llms.txt](https://github.com/amolvenkataraman/placewise/blob/master/llms.txt), the docs and the
rules for using placewise correctly, for an LLM or coding agent

## Licence

The code is under the [Apache License, Version
2.0](https://github.com/amolvenkataraman/placewise/blob/master/LICENSE-APACHE) or the [MIT
license](https://github.com/amolvenkataraman/placewise/blob/master/LICENSE-MIT), at your option.

The data packs keep their sources' licences, and an app that shows their data should show the credit
lines in [ATTRIBUTION.md](https://github.com/amolvenkataraman/placewise/blob/master/ATTRIBUTION.md)
(`placewise attribution` prints those of your packs). placewise's own contribution to them is CC BY
4.0. The default packs ask only for attribution; the OpenStreetMap packs, off unless you [opt
in](https://github.com/amolvenkataraman/placewise/blob/master/docs/share-alike.md), are under the
ODbL 1.0. The package itself holds a few small data tables, listed in
[NOTICE](https://github.com/amolvenkataraman/placewise/blob/master/NOTICE), so as a whole it is
`(Apache-2.0 OR MIT) AND CC-BY-4.0 AND Unicode-3.0`.

## Disclaimer

placewise and its data packs are provided "as is" and "where is", with no warranty of any kind and
no legal liability for their use. Names, boundaries and other data may be wrong or out of date and
are not an official determination of any territory's status. See
[DISCLAIMER.md](https://github.com/amolvenkataraman/placewise/blob/master/DISCLAIMER.md).
