# Measuring coverage, and the source studies

What share of the world, and of its people, a set of packs answers; the map in placewise-data's
README; and the two studies that chose the sources of admin 2 units and of the share-alike packs.

## Coverage

`python -m packbuild.coverage` measures how much of the world, and of its people, a set of packs
answers, and writes placewise-data's `coverage/computed/<data version>.json` with a generated
Markdown summary beside it. Every number is defined once, with its formula, in
`packbuild/coverage/metrics.py`.

```
export PACKBUILD_ARCHIVE=~/placewise-raw
uv run python -m packbuild.coverage ~/.placewise/packbuild/out/*-2026.11.1 --seed-manual
```

- **Cells.** GHS-POP R2023A, 2020 epoch, 1 km World Mollweide (source `ghsl-pop`, in the registry's
  `coverage.json`: weights only, in no pack), summed into blocks of `--block` km (default 2: 34.6
  million cells; about 9 minutes and 4.5 GB on one core for the 14 packs of 2026.11.1). A block
  holds its cells' people and land km² and counts wholly where its centre falls. The grid's cells
  with data are the land: Antarctica and the sea are left out.
- **Keys** (`packbuild/coverage/layers.py`): (layer, admin level, name language). Each pack layer
  maps to one: `admin` 0-3, `locality`, `postal`, `metro`, `region`, `park` ...; `*` is any feature,
  `en` one named in English, `local` one named in a language of its place's local-use list in
  placewise-data's language policy ([Language policy](names.md#language-policy): the list of the
  feature's admin-1 where the policy has one, else its country's; read from the `--data` checkout,
  its digest recorded in the report's `inputs`). A key is present at a cell when a polygon of a
  layer mapped to it contains the centre, or a point is within its reach: the GeoNames city radius
  (30 km), a postcode's `reach_km`, a park point's `radius_km`. The country and the world admin1 are
  the engine's own answers (country polygon, else the nearest within 12 nmi; borders refined by the
  country packs); an admin1 of another country does not count.
- **Metrics.** Population-weighted and area-weighted (land; the `eez` mask is declared and waits
  for a maritime source) shares per country and key; feature-count shares per layer, country and
  attribute (`name:<language>`, `population`, `admin1` and `admin2` links); reference agreement
  of the engine's admin1 and country with the country packs' states and provinces (US without its
  territories, which are countries of their own; Canada; India, comparing Natural Earth's four
  superseded ISO 3166-2 codes under today's), by population, land and cells. A share with nothing
  to divide by is null.
- **Worldviews.** De facto in full; every view the world pack has (`--views` to choose) lists only
  the countries whose figures differ, null where the view leaves a country no ground. Only the
  cells whose country or presence changes are recomputed per view.
- **`--seed-manual`** writes `coverage/manual.csv`, the by-hand matrix: every ISO 3166-1 country x
  (admin 0-3, locality, postal) x (`en`, `local`), de facto, plus a row per view that changes the
  country; status (none, partial, good from 90% of the people; never `verified`), sources and notes
  seeded from the report, review "seeded, unreviewed". Re-seeding keeps every row a reviewer has
  touched (any other review value).
- **`--date`** is the run's date, recorded in the report as `computed` (default today).

### README map

placewise-data's README opens with the release it is being updated for and a world map of data
quality. Both come from placewise-data's `release.json` (`data_version`, `placewise_version`,
`status`: in progress, frozen or published) and its newest `coverage/computed/<data version>.json`
(CalVer order):

```
uv run python -m packbuild.coverage map            # rewrite coverage/map.svg and the README blocks
uv run python -m packbuild.coverage map --check    # write nothing; exit 1 if any is stale (CI)
uv run python -m packbuild.coverage map --redraw   # also redraw the outline from Natural Earth
```

- **Level** (`packbuild/coverage/grade.py`, the one definition): per country, de facto, what a
  lookup answers for 90% of its people, on seven levels, the first rule that holds winning: no data
  (not measured, or admin 1 under 90%); accurate (a city for 90%, official states or provinces,
  `usa/states` and `can/provinces`, and city boundaries, `usa/places` and `can/csd`; or, in any
  country, official states and official municipalities that each hold 90% of its people: the
  `official_state:*` and `official_town:*` shares, which leave out every outline drawn from other data),
  some extras (accurate and 2 or 3 of the 6 extras: counties and districts, postcode areas, metro
  areas, curated regions, park outlines, city and county parks) and most extras (4 or more); mostly
  accurate (admin 2 units that are municipalities, `MUNICIPAL`: Brazil, Mexico, Japan, Colombia,
  Australia, Taiwan, South Korea, or units a pack marks `municipal`, answering for 70%); region only (a city under 90%); approximate
  (a city, with the limits the README lists: the nearest GeoNames point, Natural Earth state lines,
  India's PIN-built states). Lakes and rivers, landmarks, airports, postcode points and time zones
  come from the world packs nearly everywhere, so they are named on the map, not counted. Metro
  areas and curated regions count from 5% of people (a neighbour's metro over a border is less). Metro
  areas a model drew (`method` "derived", world-metro's) are worldwide data too: they are measured under
  a key of their own, `modelled_metro`, and never count. Parks count by layer name in any pack but a
  share-alike one.
- **Details** (`coverage/map.md`, written with the map): the levels' rules, the municipal list,
  the extras and what is worldwide, admin depth, names in a local language per level, and a row per
  country with its extras.
- **Map** (`packbuild/coverage/worldmap.py`): Natural Earth 1:10m admin-0 (de facto, the locked
  bytes), Equal Earth, Douglas-Peucker to 0.8 px, rings under 3.5 px² dropped (a dot where a whole
  country vanishes), integer coordinates; about 120 KB. One colour per level, worst to best: red,
  orange, yellow, light blue, dark blue, light green, dark green, each labelled under its swatch
  with its countries and share of people; below the greens, a country with 2 or more extras gets
  45° stripes, light green (2 or 3) or dark green (4 or more), 2.4 units every 16 (15% of the
  area); each country is a `<path>` with a `<title>` (name, level, why, the extras it has and
  lacks) shown on hover when the SVG is opened. Natural Earth's wrong NAME_EN for `ne:PGA`
  is drawn as the Spratly Islands. The same inputs give the same bytes.
- **Library map** (`coverage/map-library.svg`, `grade.library`): the same map for a nearest-point
  library (reverse_geocoder and the like, the nearest GeoNames point in a k-d tree), modelled from
  the same report rather than measured: placewise's level capped at approximate, no extras. The
  README shows it under the main map with a table of both.
- **Outline reuse.** Without `--redraw` the outline is read back from the existing `map.svg`, so
  regenerating and `--check` need neither raw data nor any dependency: the `map` command and its
  modules are stdlib only, and placewise-data's CI runs `--check` from a placewise checkout.

The reports credit GHS-POP and state the change, as CC BY 4.0 asks (placewise-data
`research/licences/CC-BY-4.0.md`).

## Admin 2 sources study

`python -m packbuild.admin2` measures, for every country, which licensable source answers its admin
2 and for what share of its people and land, and writes placewise-data's
`coverage/computed/admin2-sources.json` and `.md`; the per-country analysis is placewise-data's
`research/admin2-sources.md`.

```
uv sync --group osm                       # pyogrio (GDAL), pyproj
export PACKBUILD_ARCHIVE=~/placewise-raw PACKBUILD_CACHE=<a folder on its file system>
uv run python -m packbuild.admin2 <packs>/{world,usa,can}-2026.11.1 <packs>/ind-2026.12
uv run python -m packbuild.admin2 --report-only     # the .md again, from the JSON
```

- **Candidates** (`candidates.py`), by class: `national` (the shipped usa, can and ind layers, and
  JPN N03, DEU VG250 Kreise, FRA départements, GBR ONS LADs, AUS ABS LGAs and TWN NLSC townships
  read from the archive), `codab` (COD-AB's global admin 2 where its upstream is national, an IGO or
  an NGO), `geoboundaries` (the registered `geoboundaries`, `geoboundaries-igo` and
  `geoboundaries-pd` files), `blocked` (COD-AB's FAO contributions citing only "HDX COD-AB (OCHA)")
  and `refused` (COD-AB from GADM, SALB, OpenStreetMap or geoBoundaries; geoBoundaries China's
  ADM2). A country's source is the first class it has in that order (`choose`).
- **Study packs** (`study.py`), under `--out` and never released: `a2-national`, `a2-codab` (a
  layer per class) and `a2-geoboundaries`, simplified at 50 m, each unit with its country.
- **Coverage**: one `packbuild.coverage` run over every GHS-POP cell (2 km blocks, as
  `packbuild.coverage`), each class in keys of its own and of the unions `attr` (publishable today)
  and `attr+blocked`; other layers are counted by features only, so they cost nothing.

## OpenStreetMap study

`python -m packbuild.osm` measures what OpenStreetMap (source `openstreetmap`, ODbL, in the
registry's `coverage.json` and in no pack) would add over the attribution-only sources, country by
country, and writes placewise-data's `coverage/computed/osm-sa-study.json` and `.md`; the analysis
and the `-sa` rule are placewise-data's `research/osm-sa-study.md`.

```
uv sync --group osm                       # pyosmium, pyogrio (GDAL), pyproj: the study only
export PACKBUILD_ARCHIVE=~/placewise-raw
export PACKBUILD_CACHE=<a folder on the archive's file system>   # hard links, not copies
uv run python -m packbuild.sources fetch openstreetmap   # 30 country extracts, 48.5 GB
uv run --group osm python -m packbuild.osm ~/.placewise/packs/{world,world-towns,usa,can,ind}-2026.11.1
uv run python -m packbuild.osm --rules-only     # the rules and summary again, from the JSON
```

- **Extracts** (`extract.py`): each archived country extract is cut to its
  `boundary=administrative` relations (admin_level 4-9), with the ways and nodes they use, and its
  `place=*` nodes (pyosmium's BackReferenceWriter); libosmium assembles the relations into
  multipolygons. The cut lives in the cache, never in the archive.
- **Study packs**, written under `--out` and never released: `<alpha3>-sa` (`study.py`), a
  polygon layer per OpenStreetMap admin_level (`level4` ... `level9`) and the settlements
  (`places`, each reaching 10, 5, 2 or 1 km for a city, town, village or hamlet), every feature
  given to the country the engine answers at a point inside it; `<alpha3>-attr` (`attr.py`), the
  attribution-only admin 2 and 3 to compare with (COD-AB's global admin 2, MLIT N03 with
  each designated city's wards joined, BKG VG250 Kreise and Gemeinden, IGN ADMIN EXPRESS
  départements and communes). `levels.py` says which admin_level is placewise's admin 2 and 3 in
  each country.
- **Coverage** (`measure.py`): one `packbuild.coverage` run (its `specs` and `keys_of` hooks) over
  the GHS-POP cells inside the study countries' bounding boxes, every source in keys of its class
  (`attr`: publishable today; `blocked`: attribution-only inputs `sources.lock.json` blocks;
  `osm`) and of their unions, so every share is `packbuild/coverage/metrics.py`'s own. Each
  OpenStreetMap level also has its own key, to check the level table against, and so has any unit
  below admin 1 (`sub`), so a level a country skips is told from a gap.
- **Agreement** with the national references (US counties, Canada's census divisions and
  subdivisions, India's districts, N03, VG250, ADMIN EXPRESS): reference and OSM units are paired by
  mutual best population overlap, and metrics.Agreement's G is the share of the reference's people
  (land, cells) whose OSM unit is their unit's partner; also whether the paired names agree.
- **Rules** (`report.py`): the gain of OpenStreetMap at a level over a baseline, and three candidate
  thresholds (strict, moderate, permissive) with a quality gate, giving each its `-sa` pack list and
  sizes (zlib-compressed study packs as a stand-in for schema 3's zstd), and the release assets
  they would take as `packbuild.planner` pools them (2 MiB or more a pack of its own).
