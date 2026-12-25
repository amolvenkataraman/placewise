# What each pack is built from

One section per pack: its layers, sources, ids, build rules and known gaps. How to run the builds in
order is in [release.md](release.md). Counts and sizes are data 2026.11.1's unless said otherwise.

## World pack

| Layer | Kind | Source | Licence |
|---|---|---|---|
| `countries` | polygon | Natural Earth 1:10m admin-0 countries, land borders from official outlines ([Land borders](#land-borders)) | public domain + the outlines' (attribution) |
| `admin1` | polygon | Natural Earth 1:10m admin-1 states/provinces, their outer land borders as `countries` | the same |
| `cities` | point | GeoNames cities1000, without placewise-data's `datasets/names/excluded_places.json`, + admin1CodesASCII + countryInfo | CC BY 4.0 |
| `airports` | point | OurAirports airports.csv (large, medium, scheduled small) | public domain |
| `timezones` | polygon | the hand-drawn shapes of `datasets/timezones/world.json`; every unit's zone is the `tz` column of `countries` and `admin1` (see [Time zones](#time-zones)) | CC BY 4.0 + public domain |
| `country_facts` | point | one row per country (`iso:XX`, at its capital, else Natural Earth's label point): GeoNames countryInfo, timeZones and capitals; CLDR currency, conventions and date patterns; Wikidata driving side (`packbuild.country_profiles`) | CC BY 4.0, Unicode-3.0, CC0 |

**Admin-1 names and regions** (`sources.naturalearth.admin1`): `admin1.name` is English: the
curated `datasets/names/admin1.json` (Natural Earth's name_en where it is wrong: Mexico City,
South Tyrol), else Natural Earth's `name_en` (North Holland; it also fixes NE's "Seien-et-Marne"),
except where that is the country's own name or another unit of the country has the same one
(Latvia's municipalities named after their old district), else NE's `name`; `name_local` keeps
NE's `name` where it differs (Noord-Holland), indexed for search. `region` and `region_code` are
NE's grouping of the units where it gives one: for France and Italy the ISO 3166-2 first-level
region of each department or province (Île-de-France, FR-IDF; Lombardia, IT-25), elsewhere a
statistical region (England's "South East") or empty.

**Names people type** (`packbuild.world_aliases`, for forward search's name index): `cities`,
`admin1` and `countries` carry pipe-separated `aliases` (English names, exonyms, nicknames, short
forms), `abbreviations` ("NYC", "Ont.", "U.S."), `former_names` ("Bombay", "Orissa", "Zaire") and,
on cities, `airport_codes` ("YYZ|YTO"), at most 12 per feature and none equal to its own name. They
come from placewise-data's `datasets/names/aliases.json` (curated: codes, short forms, nicknames,
former names, and GeoNames names to suppress; it also generates
`constants/countries/city_aliases.py`), India's former state and city names in
`datasets/names/ind.json`, and GeoNames alternateNamesV2 (streamed from the 205 MB zip): English
names that aren't nicknames, `abbr`, IATA codes attached to cities and English short names;
historic names only for cities of 100,000+ people and only where a curated dataset lists them, and
never a name another city of the same country has. `admin1` also gets `geonames`, Natural Earth's
GeoNames id for the unit, and `population` (`world.admin1_population`): the people of the GeoNames
cities in it (sections of cities left out), joined by that id through admin1CodesASCII or by name
in its country; null for units GeoNames doesn't have as admin-1 (England's counties, France's
départements). The name index ranks admin-1 units by it.

**City served** (`packbuild.served`): `airports.served_city` is the `cities` id of the city an
airport serves (YYZ -> Toronto, not Mississauga), from `datasets/airports/served.json` (curated,
every large airport and the medium scheduled ones in India, the US and Canada; the build checks each
id, name, country and that the city is within 100 km), else the nearby rule for any airport with an
IATA code: of the cities of its country within 60 km, the highest population / (km + 10)².

Attribution records (`placewise.model.Source`) are in `packbuild/sources/__init__.py`; building
them checks each licence against `placewise.constants.licences`.

Natural Earth labels some states as one another (eight of Guyana's ten regions, four of Eritrea's,
Ecuador's Napo and Tungurahua, a Slovenian pair): `packbuild.state_names` finds them by the cities in
them and gives each its own code and name.

Ids: `iso:CA`, `iso:CA-ON` where the ISO code is real and unique, otherwise Natural Earth's own
code (`ne:SOL`, `ne:BIH-4801`); `geonames:<id>`; `ourairports:<ident>`.

Natural Earth's default files draw borders de facto. Its per-worldview attributes (`ADM0_A3_XX`,
`FCLASS_XX`) are kept as str columns, and its 99 disputed areas, with every view's `ADM0_A3_XX`,
are the `worldviews` polygon layer (0.95 MB); see `docs/worldviews.md`. Search finds an area by its
name, by that name with Natural Earth's "I." and "Is." spelled out ("Rockall Island", "Rockall"),
and by the `default` and `aliases` placewise-data's `worldviews/names.json` gives it (the `aliases`
column); an area a same-named country unit stands for (Bir Tawil, Taiwan) is found as that unit
alone (the `unit` column).

### Land borders

Natural Earth is drawn for maps at 1:10,000,000: its land borders lie one or two kilometres from the
real ones, in places more. Bad Säckingen (Germany) answered Switzerland and Gamboru (Nigeria)
Cameroon until data 2026.12.1. `packbuild.borders` (`world --border-packs`) moves the ground between
Natural Earth's line and the official one to the country it belongs to, and to that country's nearest
first-level unit, in both layers, so the two agree. Time zones and postcodes follow the country.

**The evidence** is what a country publishes as its own extent: the units of built packs that come from
its own agency (`states` before `admin2` before the towns; the US states, Canada's provinces), and only
with `--border-cod-ab` COD-AB's original file of the country, from Source Cooperative
(`rules.ORIGIN_LINES`), whose use the maintainer decides. COD-AB's units in a pack are no evidence:
OCHA gives them the outer edge of FAO GAUL's admin 0, so two neighbours always agree there, also where
that line is kilometres off. No line comes from a file `packbuild.admin2.candidates` refuses or holds
for its origin (GADM, OpenStreetMap, EuroGeographics ...), nor from the countries of `rules.NO_LINE`.
There a neighbour's own line speaks alone.

**What moves.** Per border one line is taken, the one drawn with more vertices. Ground changes country
where the other country's outline covers it. Where only one of the two has a line, ground it claims
moves within 5 km of Natural Earth's; ground it leaves to the neighbour moves at any distance, to a
country whose own line has it before one without a line. A lake such a line leaves out stays, as many
outlines stop at the shore (Malawi's): one of the packs given must be `world-water`.

**What keeps today's answer**, and is written to `--report`:

- ground within 5 km of Natural Earth's disputed areas, and the borders and places of
  `rules.HELD_PAIRS` and `HELD_PLACES` (Russia - Ukraine, Armenia - Azerbaijan, Ethiopia - Somalia,
  Preah Vihear, Sir Creek ...): packbuild decides no contested ground,
  and none of it goes to a third country either;
- ground where the two countries' own lines are more than 500 m apart;
- ground neither outline covers, such as a river both stop at;
- ground two countries' outlines would both gain;
- ground a move would leave cut off from its new country, under 0.1 km²;
- 3 km around a town GeoNames has in the country that would lose it.

A worldview's answers don't change: the disputed areas and every view's columns are as before. The
vertices depend on GEOS, so shapely is pinned in the `borders` dependency group. The world pack grows
by 2%, or 11% with COD-AB's original files; `world-admin` may then need a coarser `--tolerance-m` to
stay under its 8 MB.

`python -m packbuild.borders WORLD.pw` does the same to a published pack, for a trial without the raw
sources: its names, search and worldview tables stay the published ones.

## Time zones

Packs carry time zones as a **`tz` column on the admin layers they already have**
(`packbuild/timezones.py`), drawn from the curated tables in placewise-data's
`datasets/timezones/` (CC BY 4.0; registry id `placewise-timezones`), so `Result.tz` doesn't need
the share-alike timezone-boundary-builder data. 216 of tzdb's 247 countries have one zone: the
country is the zone. The rest follow admin lines, so `world.json` maps Natural Earth countries and
admin-1 units to IANA zones, `usa.json` states and Census counties (plus the Navajo Nation and
Annette Island from Census AIANNH, `uscensus` download `aiannh`), `can.json` provinces, census
divisions and subdivisions; each entry cites tzdb or the law it follows, and a few hand-drawn
boxes cover what no unit fits (Eucla, the western Aleutians, research stations, remote islands).

| Where | `tz` |
|---|---|
| world `countries`, `admin1` | the unit's own entry: a zone; `-` an entry with no zone (tzdb records none: the nearest-city rule answers); `""` no entry (an admin-1 unit takes its country's; a country split by its admin-1 units has none) |
| usa `counties`, can `csd` | the unit's resolved zone: its own entry, else its census division's (Canada), else its state's or province's |

A unit split along a line no pack draws has its zones joined by `|` (the first is the default): the
nearest GeoNames city inside the unit whose zone is listed decides. A split zone is never passed
down to a finer unit (the build fails), since the nearest-town rule searches the unit it was given
to. The **`timezones` layer** holds only the hand-drawn shapes and AIANNH areas (columns `zone`,
`zones`, `basis` = `shape`, `unit`, `within`, `country`); a pack whose table has none (can) has no
such layer. Nothing else copies a unit's outline. The build fails, listing every problem, on a zone
missing from `zoneinfo.available_timezones()`, a unit of the layer without an entry (full coverage),
an entry naming a unit the layer lacks or one of another country, an unknown source or a bad shape.

The engine (`timezones.rs`) reads the zone of the units it has already found, with no polygon query
of its own beyond the small shapes layer: the worldview's country's zone where it reports a disputed
area in a one-zone country; else, on agreed ground in a country pack's country, a shape of that pack
containing the point, else the `tz` of the county or subdivision the naming rules found the point
inside (not one it was only snapped to); else the world unit the admin answer found (a shape of its
country, else its admin-1 unit's entry, else its country's); else the nearest city of the same
country (as before). At sea beyond the territorial sea: none. India is one zone (Asia/Kolkata); with
the de facto polygons it covers India-administered ground.

Known gaps (the unit is split, so the nearest city decides): Mexico's US-border municipios and
Bahía de Banderas, Pará (east/west), Sakha's districts, Broken Hill (Yancowinna). Not drawn:
Europe/Busingen, Australia/Lindeman.

## US pack

```
uv run python -m packbuild.us --version 2026.12        # writes ~/.placewise/packbuild/out/usa-2026.11/
```

Everything comes from the US Census Bureau (registry id `uscensus`, public domain), except the
postal city names of the ZIP Codes the Census files lack (GeoNames, `geonames`, CC BY 4.0):

| Layer | Kind | Source | Key columns |
|---|---|---|---|
| `states` | polygon | CB 2025 state 1:500k | `usps`, `statefp` |
| `counties` | polygon | CB 2025 county 1:500k + delineation list 1 (2023) + ACS 5-year B01003 | `name` with LSAD, `state`, `cbsa`, `csa`, `central`, `population` (ACS; ranks counties in the name index) |
| `places` | polygon | CB 2025 place 1:500k + 2025 gazetteer + SUB-EST2025 + ACS 2020-2024 B01003 + delineation list 2 | `lsad`, `class` (incorporated / cdp), `funcstat`, `state`, `population`, `population_source`, `principal`, `intpt_lat/lon` |
| `cbsa` | polygon | CB 2025 CBSA 1:500k + delineation lists 1 and 2 | `type` (metro / micro), `csa`, `counties`, `principal_cities` |
| `csa` | polygon | CB 2025 CSA 1:500k + delineation list 1 | `cbsas`, `counties` |
| `postal_cities` | polygon | the ZCTAs (below) whose postal city can name a locality | `postal_place` |
| `regions` | polygon | curated regions as unions of counties (see [Regions layer](#regions-layer)) | `kind`, `members`, `aliases`, `area_km2` |

The time zones are a `tz` column on `counties` (each county's zone, else its state's: [Time
zones](#time-zones)), and `timezones` holds the few areas no county fits (Navajo Nation, Annette
Island, the western Aleutians).

The ZIP Code areas themselves are the optional **`usa-zip`** pack (`python -m packbuild.us_zip
--version 2026.12`; pack.json `kind` postal, `covers` US, `requires` usa):

| Layer | Kind | Source | Key columns |
|---|---|---|---|
| `zcta` | polygon | CB 2020 ZCTA5 1:500k + 2025 gazetteer + ACS B01003 + ZIP Code Business Patterns 2023 + GeoNames US postal codes + 2020 ZCTA-to-place relationship | `aland`, `intpt_lat/lon`, `population`, `postal_city`, `postal_place`, `postal_source` |

With usa-zip installed a US lookup has `postal` and search finds ZIP Codes; without it `postal`
is empty for US points and everything else answers the same. The naming rules let a ZIP Code's
postal city stand for a CDP or unincorporated land in a metro county, so `usa` keeps
`postal_cities` (`packbuild/us_zip.py`): the ZCTAs, outlines unchanged, whose `postal_place` is a
place of the pack and whose box meets a metro county's box widened by 0.05° (past the rules' 1 km
shore snap); anywhere else the postal city never applies. 19,495 of 33,791 ZCTAs, 3.5 of 5.9 M
vertices, with only `id`, `name` and `postal_place`.

Ids: `census:<GEOID>` for places and counties; `census:cbsa:<code>`, `census:csa:<code>` and
`census:zcta:<zcta>` for the rest, because those GEOIDs collide with each other and with county
GEOIDs (ZCTA 06085 is in Connecticut, county 06085 is Santa Clara); states are `iso:US-CA`, the
same id as the world pack's admin1. Member lists (`counties`, `cbsas`) are comma-separated codes.

- **Datum.** CB files are NAD83 (EPSG:4269), which `placewise.io.read_shapefile` refuses. NAD83 and
  WGS84 differ by 1-2 m in the US, well inside the 1:500k generalisation, so
  `census.read_census_shapefile` accepts a geographic NAD83 .prj and reads the coordinates as
  WGS84 unchanged. Other datums (NAD27) and projected files are still refused.
- **Places** are incorporated places first, then CDPs (and Puerto Rico's comunidades and zonas
  urbanas, `class` "cdp"), so an incorporated place would win where both cover a point (none was
  found in 2025). `population` is the newest SUB-EST estimate where there is one (incorporated
  places and Urban Honolulu CDP, `population_source` "sub-est2025"), else the ACS 5-year estimate
  of table B01003 ("acs5y2024": every CDP, Paradise 185,913); 32,316 of 32,629 places have one
  (the Island Areas and a few inactive places don't). The Las Vegas Strip is in Paradise CDP, not
  Las Vegas city: names people use and Census names differ (`docs/naming.md`).
- **Populations** come from the ACS table-based summary file (`acsdt5y2024-b01003.dat`, 18 MB,
  every geography in one pipe-separated file keyed by GEO_ID), which needs no API key, unlike
  api.census.gov. Vintage 2020-2024; the 2021-2025 file is due in December 2026 (bump the URL).
- **Principal cities** are OMB delineation list 2 (July 2023, `list2_2023.xlsx`): 1,294 cities of
  935 CBSAs, CDPs among them (Paradise, Arlington VA, The Woodlands). `places.principal` is the
  CBSA code a place is a principal city of; `cbsa.principal_cities` lists the CBSA's place ids
  largest first (the file is alphabetical; OMB titles a CBSA by its largest principal city, so the
  first is the title's), leaving out the few not in the places layer. The naming rules read these
  instead of parsing CBSA titles.
- **Postal cities.** `zcta.postal_city` is the city USPS gives the ZIP Code's addresses (89109 Las
  Vegas, 94128 San Francisco, 11201 Brooklyn). USPS's City State file is copyrighted and sold per
  copy, and the HUD crosswalk needs a login, so the names come from ZIP Code Business Patterns
  2023 (`zbp23totals.zip`, public domain: the USPS city of the 34,954 ZIP Codes with a business,
  upper case without punctuation) and, for the ZIP Codes it lacks, GeoNames' US postal codes
  (`US.zip`, CC BY 4.0, 41,490 ZIP Codes, cached in `geonames-postal/` beside the others since
  GeoNames' dump has a `US.zip` too). Compared on the 33,791 ZCTAs: Business Patterns has 30,917,
  GeoNames 33,642; where both have one they agree on 30,876 (99.9%) once case and punctuation are
  ignored, and most of the 41 differences are newer names in Business Patterns (92509 Jurupa
  Valley, incorporated 2011, where GeoNames says Riverside; 33460 Lake Worth Beach). Public domain
  is preferred, so Business Patterns goes first: 30,917 ZCTAs take its name, 2,725 GeoNames', 149
  have none. `postal_place` is the census place the name means: a place of that name in the
  ZIP Code's state, preferring one the 2020 ZCTA-to-place relationship file
  (`tab20_zcta520_place20_natl.txt`) says overlaps the ZCTA (a state can have two places of a
  name), then incorporated, then the most people; names compare without case, accents, spacing or
  punctuation and with Saint/Mount/Fort as St/Mt/Ft ("MC LEAN" is McLean). 27,038 ZCTAs match a
  place; a matched name is shown in the place's spelling, else GeoNames' or title case.
  `postal_source` says which file named it. The `zcta` layer's sources are `uscensus` and
  `geonames` (`postal_cities`: `uscensus`, plus `geonames` should a kept ZCTA's name come from it).
- **ZCTAs** are the Census Bureau's areal approximation of USPS ZIP Codes. USPS publishes ZIP Codes
  as delivery routes, not areas; most addresses' ZIP matches their ZCTA but not all, PO-box-only
  ZIPs have no ZCTA, and unpopulated land is in none. ZCTAs are defined once a decade, so the
  2020 file is current. Polygons cost about 52 MB (26 MB of the archive; hence usa-zip); gazetteer
  points would be 2 MB, but the nearest internal point names the containing ZCTA only ~70% of
  the time near populated places, so the pack ships polygons (`census.zcta_points` is the
  alternative).
- **Shoreline.** CB shapes are clipped to the shoreline: points in bays and coastal water fall in
  no county, place or ZCTA, and gazetteer internal points (computed from full TIGER/Line) can fall
  outside the clipped shape (San Francisco's is on the Farallon Islands).
- **Delineation.** OMB list 1 is an .xlsx; it is read with the standard library (zip + XML).

## Canada pack

```
uv run python -m packbuild.ca --version 2026.12   # StatCan's map service; writes ~/.placewise/packbuild/out/can-2026.11/
```

| Layer | Kind | Source | Licence |
|---|---|---|---|
| `provinces` | polygon | StatCan 2021 cartographic boundary file, provinces/territories (`lpr_000b21a_e`) | StatCan Open Licence |
| `cd` | polygon | ... census divisions (`lcd_000b21a_e`): counties, regional municipalities (Halton, Peel) | StatCan Open Licence |
| `csd` | polygon | ... census subdivisions (`lcsd000b21a_e`): municipalities (Milton, Toronto), reserves, unorganised areas; `tz` each one's time zone ([Time zones](#time-zones)) | StatCan Open Licence (+ CC BY 4.0 for `tz`) |
| `cma` | polygon | ... census metropolitan areas and agglomerations (`lcma000b21a_e`) | StatCan Open Licence |
| `fsa` | polygon | 2021 Census forward sortation area boundary file (`lfsa000b21a_e`) | StatCan Open Licence, with Canada Post's notice |
| `populated_places` | point | Canadian Geographical Names Database (NRCan), generic category "Populated Place" | OGL-Canada 2.0 |
| `regions` | polygon | curated regions as unions of CDs, CSDs or CMAs (see [Regions layer](#regions-layer)) | CC BY 4.0 + StatCan Open Licence |

Populations (`population`, null when StatCan suppresses the count) come from the census population
and dwelling count tables 98-10-0002-01 (provinces, CDs, CSDs), 98-10-0005-01 (CMAs/CAs) and
98-10-0019-01 (FSAs), joined on DGUID. Registry: `statcan-boundaries-2021`, `statcan-fsa-2021`,
`statcan-population-2021`; credit lines are the "Adapted from Statistics Canada ..." notice the
licence requires for value-added products.

Ids are `statcan:<UID>`: PRUID (`statcan:35`), CDUID (`statcan:3524`), CSDUID (`statcan:3524009`),
CMAPUID (`statcan:35535`: province + CMA code, so Ottawa - Gatineau is two features, `35505` and
`24505`, both named "Ottawa - Gatineau" and carrying the whole CMA's population; `name_full` keeps
"(Ontario part / partie de l'Ontario)") and CFSAUID (`statcan:M5V`). Province codes (`ON`, `QC`,
...) are the SGC 2021 alpha codes. A CSD's `cduid` is its CSDUID's first four digits.

**Downloads.** The zips live on www12.statcan.gc.ca, which answers scripted clients with a
Cloudflare browser check (HTTP 403, seen November and December 2026), so `--via files` only works
with zips downloaded by hand. `--via service`, the default, reads the same 2021 cartographic files
from Statistics Canada's own ArcGIS REST service (geo.statcan.gc.ca, layers `lcsd000b21s_e` etc.:
the `s` is StatCan's file-name code for "services"), in pages of Esri JSON in the native projection,
cached under `~/.placewise/packbuild/<layer>/` with a `<layer>.json` sidecar. The service's gateway
gives up after 60 s, which the largest boundaries don't fit in at full resolution (Ontario alone
times out; Nunavut has 190,000 km of coastline), so requests are planned by perimeter
(`SHAPE_Length`): OBJECTID ranges of at most 8,000 km, features over 10,000 km alone, and features
over 15,000 km generalised by the service itself (`maxAllowableOffset`, about 1 m per 600 km of
perimeter, 25 to 400 m in practice). The sidecar's `generalised_m` lists them; they are the big
northern and coastal units (Nunavut, NWT, Labrador, Nord-du-Québec, the BC coast, Ontario's Hudson
Bay shore), whose length is mostly coastline; their borders, too, can move by up to the offset.
`--via files` reads every feature at full resolution.

**Projection.** StatCan publishes the boundary files only in Statistics Canada Lambert (EPSG:3347,
NAD83), never in longitude/latitude, and `placewise.io.read_shapefile` refuses projected files.
`packbuild/projection.py` implements Lambert conformal conic (2SP, IOGP Guidance Note 7-2) on GRS
1980; it is tested against the guidance note's worked example and against vertices StatCan's map
service returns in both EPSG:3347 and EPSG:4269 (agreement to ~1e-9°). The `.prj` of each shapefile
is checked against the EPSG:3347 parameters. NAD83(CSRS) is used as WGS84 without a datum shift:
they differ by 1-2 m in Canada, below the simplification.

**Simplification.** The cartographic files are clipped to the shoreline but not generalised (a
vertex every few metres), so rings are simplified with Douglas-Peucker at 10 m, in Lambert metres,
before unprojecting (`--tolerance-m`, 0 to keep everything). Each feature is simplified on its own,
so neighbours' shared borders can differ by up to the tolerance; rings smaller than it (rocks,
islets) are dropped, but a feature never loses its last ring.

**Named places.** `populated_places` is CGNDB's national CSV (`cgn_canada_csv_eng.zip`, 16 MB,
refreshed weekly; registry `nrcan-cgndb`) cut to populated places: hamlets (Lake Louise), rural
communities (Field), towns, and the urban communities, neighbourhoods and boroughs inside
amalgamated cities (Scarborough, Kanata, Malton, Port Credit, Ville-Marie), without railway
points, post offices, stations and former or vacated places (`cgndb.DROPPED`): 26,123 of 29,780.
Columns: `id` (`cgndb:<CGNDB ID>`), `name` (as decided, English or French), `generic` (the generic
term), `province`, `scale` ("Relevance at Scale", the map scale from which the name shows: a
prominence). It comes from NRCan, not StatCan, so the www12 browser check doesn't block it.
StatCan's population centres and designated places were checked and contain no Lake Louise.

**Metro regions.** CMAs are StatCan's commuting-based units, but the GTHA (Greater Toronto and
Hamilton Area) is not a CMA: Toronto, Hamilton and Oshawa are separate CMAs, Burlington (Halton) is
in the Hamilton CMA and the Toronto CMA takes in part of Simcoe County. So the GTA, GTHA and Golden
Horseshoe are curated as unions of census divisions (and one CSD) in the `regions` layer below.

**Not here:**

- *Postal codes.* FSAs are the first three characters of the postal code; these are StatCan's
  census FSAs (one per dissemination area, from the postal codes respondents reported), which can
  differ from Canada Post's delivery areas (the CN Tower is in census FSA M5J although its postal
  code is M5V). Full six-character postal codes and their coordinates are Canada Post data and are
  not open data in Canada; placewise uses no postal-code-to-coordinate dataset.

## India pack

```
uv run python -m packbuild.india --version 2026.12     # writes ~/.placewise/packbuild/out/ind-2026.12/
uv run python -m packbuild.india --version 2026.12 \
    --pincode-boundaries All_India_pincode_Boundary-19312.geojson --pincode-directory pincode.csv
```

| Layer | Kind | Source | Licence |
|---|---|---|---|
| `states` | polygon | states and union territories as unions of PIN area pieces, by the state the India Post directory files each PIN area under (`iso:IN-KA`, `iso`, `kind`, `aliases`; names from ISO 3166-2:IN and the curated dataset) | GODL-India + CC BY 4.0 |
| `districts` | polygon | the directory's districts the same way (`indiapost:district:IN-KA:bengaluru-urban`, `state_code`, `indiapost_name`, `aliases`: former names first) | GODL-India + CC BY 4.0 |
| `pincodes` | polygon | All India Pincode Boundary (Department of Posts, 2025), district and state joined from the directory | GODL-India |
| `post_offices` | point | All India Pincode Directory (Department of Posts): offices whose coordinates lie in or within 2 km of their own PIN area | GODL-India |
| `regions` | polygon | curated regions as unions of PIN areas, grouped by district or listed (see [Regions layer](#regions-layer)) | CC BY 4.0 + GODL-India |

Every polygon layer but `regions` has `india_view_only`; the derived layers have `area_km2`. The
build takes about 3.5 minutes.

Registry: `indiapost-pincode-boundary`, `indiapost-pincode-directory`, `placewise-names`
(placewise-data `datasets/names/ind.json`), `naturalearth`. Ids: `pin:560001`;
`indiapost:<pincode>:<office name>` (`#2`, `#3`, ... when a name repeats under one PIN code); states
`iso:IN-KA`, the world pack's admin1 ids; districts `indiapost:district:<ISO 3166-2>:<slug>`, the
slug being the district's name as shown (the curated name, else the directory's in title case) in
lower-case ASCII with every other run of characters a hyphen
(`indiapost:district:IN-MH:chhatrapati-sambhajinagar`). `state_code` is ISO 3166-2 after the 2023
change (`IN-TS`, `IN-OD`, `IN-CG`, `IN-UK`), so it matches `iso:IN-KA`-style admin1 ids; the
`pincodes` and `post_offices` layers keep district and state names upper case as published.

**The Local Government Directory (LGD) is not used.** Packs up to 2026.11.1 drew LGD-keyed districts
(ids `lgd:district:<code>`), cities and neighbourhoods from lgdirectory.gov.in's reports, whose
terms the licence gate refuses (placewise-data `research/sources/lgd-directory.md`). The reports
stay archived and blocked, and `packbuild/ind/lgd/` stays for the tool that compares them. Since
2026.12:

- **States** come from the directory's state per PIN area, named from ISO 3166-2:IN
  (`constants.countries.ind`); `kind` is ISO's "state" or "union territory".
- **Districts** are the directory's (May 2024): 733. India Post files the PIN areas of 56 districts
  created since (most of Andhra Pradesh's 2022 districts, Ladakh's 2024 ones, Rajasthan's 2023 ones
  that remain, Sikkim's Pakyong and Soreng ...) under the district they came from, and spells others
  its own way (UTTAR KASHI, COOCHBEHAR, 24 PARAGANAS NORTH). A directory district whose name,
  folded, is a curated district's name, former name or alias in the same state takes the curated
  name (`packbuild/ind/names.py`): 17 directory names are outdated by an official rename, listed
  with their notifications in placewise-data `research/ind-districts.md`, and 32 are spellings the
  dataset corrects (UDAM SINGH NAGAR, MALDAH).
- **There are no cities or neighbourhoods** until an accepted source links urban local bodies to PIN
  areas (LGD's data.gov.in copies would). India's locality and city then come from the world
  rules (GeoNames' city score), and a sublocality from the PIN area's own post office.
- **Regions**: the Mumbai Metropolitan Region lists its PIN areas, those whose post office is in its
  talukas (7,290 km²).
- **Retired ids.** The `ind` pack carries a table from every `lgd:` id of 2026.11.1 to its successor
  (`packbuild/ind/retired.json`, written by `python -m packbuild.ind.retired derive --old OLD_DIR
  --release RELEASE_DIR` and checked by `... check`), so `get()` and override rules follow it until 2027.12:
  states by ISO code; districts by name in the same state, else the district holding 90% of the
  old one's PIN areas; cities (`lgd:ulb:`) by the nearest GeoNames city of the same name in
  the same state, within 15 km. Where that is ambiguous or nothing matches the successor is none,
  with a note why (184 of 1,773).

- **Downloads.** data.gov.in refused or blocked scripted requests in November 2026 (Akamai
  "503"/connection refused) and the boundary resource was reported returning 404 in May 2026; the
  directory's API needs a free key; AIKosh's copies go through a click-through. So each registry
  file names a mirror: the boundary GeoJSON pinned to a commit of a GitHub repository (the same
  bytes, git blob `6a73f2df`, are in three unrelated repositories) and the directory CSV as taken
  from data.gov.in in May 2024. GODL allows that redistribution. A file downloaded by hand from
  data.gov.in replaces its mirror (`--pincode-boundaries`, `--pincode-directory`; the directory's
  API export with lower-case headers reads the same).
- **Join.** A PIN area's `district`/`state` is the one most of its offices are filed under (ties:
  head office, then sub, then branch office, then by name). PIN areas cross district lines, so it
  is the postal answer, not an administrative one.
- **Coordinates.** Directory coordinates are kept only when both are plain numbers inside a box
  round India (6-38 N, 68-98 E); "NA", the 1/1 placeholder and values with stray characters (a
  trailing "-") are dropped, not repaired. GeoJSON whose `crs` is not WGS84 is refused.
- **Offices against their PIN areas.** Many directory coordinates are wrong: on the 2026.11 build
  only 91,016 of the 143,571 offices with usable coordinates (63.4%) lie inside their own PIN area,
  41,573 lie in another PIN area (often another district or state) and 1,577 in none (outside India,
  some in neighbouring countries, or off the coast). So an office keeps its point only if it is
  inside its own PIN polygon or within 2 km of its boundary (`indiapost.OFFICE_BUFFER_KM`,
  `keep_placed_offices`); the rest, and the 283 offices whose PIN code has no polygon, are left out
  of `post_offices`, and the build logs each count. That kept 100,138 offices: the 91,016 inside,
  which are now 90.9% of the layer, and 9,122 within 2 km. Why 2 km: PIN areas are generalised
  delivery zones and offices often sit on the road that bounds one, so a strict inside test drops
  good points (4,109 lie within 500 m outside, 6,342 within 1 km); past a couple of km the point is
  inside a neighbouring area, and the count keeps rising with no clear break (13,961 within 5 km,
  19,218 within 10 km), which is the signature of points misplaced by whole areas rather than
  metres. The test runs on placewise's own pack geometry (`PolygonLayer.contains`, and
  `nearest_edge_km` to the office's own area for offices near its bbox; distances exact on the
  sphere): the PIN areas are written to a temporary pack first; the check takes about 7 s of the
  build's ~16 s. Ids keep the directory's numbering, so a left-out office leaves a gap rather than
  renumbering the rest.
- **Districts** (`packbuild/ind/districts.py`). A PIN area's district and state are the ones most
  of its offices are filed under (above); the 164 PIN areas with no office in the directory take
  the district of the neighbour they share the longest border with. A district is the union of
  its PIN areas, so its outline is a postal approximation.
- **De facto pieces** (`packbuild/ind/defacto.py`). PIN areas follow India's official boundary
  (Gilgit and Skardu are in 194401, filed under Ladakh; Aksai Chin in 194101). Each PIN area
  reaching ground a neighbour administers in Natural Earth's de facto countries is cut along it
  (`packbuild/ind/clip.py`); the piece there is `pin:<code>#india-view` (`india_view_only`), and a
  derived unit with such pieces has a `#india-view` row too (`iso:IN-LA#india-view` covers 102,000
  km2, Jammu and Kashmir's 11,900). The engine shows them only under the IN worldview. 320 of 19,312
  PIN areas are cut, most by slivers where generalised borders overlap; Siachen Glacier (Natural
  Earth's nobody's unit) is not cut, as placewise answers it India de facto. **Not here:**

- *Surveyed state and district polygons.* The layers above are PIN-area unions; no surveyed source
  passed the licence gate. The Survey of India's Administrative Boundary Database is free but needs
  an account and an order, and its portal allows boundary files for consultative, research and
  education use. The National Water Data Portal republishes it without an account
  (`packbuild/sources/ind/nwdp.py` reads its attribute schema, LGD codes included), but under "Other
  (Open)" with a copyright policy that excludes third-party material, and its SHP and GeoJSON are
  projected (EPSG:7755, refused; its KMZ is WGS84). geoBoundaries' India ADM1 is CC BY 2.5 India
  (accepted, not built) and ADM2 is ODbL (share-alike pack only); LGD/Bharatmaps and Bhuvan layers
  carry no licence; GADM is denied. `--states`/`--districts` are refused until `boundaries.json`
  lists an `nwdp-soi-boundaries` entry for `ind`. Survey of India boundaries show India's official
  view, including areas India claims that other countries administer; Natural Earth's world admin1
  is de facto.
- *Census 2011 towns.* The Town Directory has no coordinates and Wikidata has few census towns
  with coordinates; GeoNames in the world pack covers towns and cities (the city score).
- *Cities and neighbourhoods* (urban local bodies as PIN areas, post offices inside them): until an
  accepted source links local bodies to PIN areas (above).

## China family packs

`python -m packbuild.china` (sources in placewise-data `research/china-family.md`). By default the
worldview keeps Hong Kong, Macao and Taiwan separate. The CN view reports them in China, and their
units still answer, because the engine's admin 2 rule follows the de facto ground.

```
uv sync --group osm
uv run python -m packbuild.china twn hkg chn mac --out <out> --pw   # <out>/<name>-2026.12/, <out>/pw/*.pw
```

| Pack | Layer | Rows | Source | `.pw` |
|---|---|---:|---|---:|
| `twn` | `counties` (`nlsc:<COUNTYCODE>`; special municipality, city, county) | 22 | NLSC, MOI (`nlsc-taiwan-boundaries`), OGDL-Taiwan-1.0 | 2.9 MB |
| | `admin2`: townships, districts and cities (`nlsc:<TOWNCODE>`, `county`) | 368 | | |
| | `villages` (`nlsc:<VILLCODE>`, `township`) | 7,781 | | |
| `hkg` | `districts` (Natural Earth's admin 1 ids, `ne:HKG-51xx`) | 18 | Natural Earth (public domain); names: placewise-names `names/hkg.json` (CC BY 4.0) | 13 KB |
| `chn` | `provinces`, with `name_zh_Hans` from Natural Earth's `name_zh` | 32 | Natural Earth | 0.96 MB |
| | `admin2`: the prefecture level (`codab:CHN.001.001`), English names | 358 | OCHA COD-AB global admin 2 (`ocha-cod-ab`), CC BY 3.0 IGO, with a provenance caveat | |
| `mac` | none: no source but OpenStreetMap has Macao's parishes | | | |

- **Names.** `name` is NLSC's official English (`Xinyi District`, `Wushun Vil.`), and
  `name_zh_Hant_TW` holds the Chinese. Hong Kong's `name_zh_Hant_HK` comes from Cap. 547, because
  Natural Earth's `name_zht` is wrong for 5 districts. Each pack's name index has both.
- **Exclaves.** Sanhe village (Majia township, Pingtung) is on ground that NLSC's main files
  draw in Changzhi township's Fanhua village. Its own files (`Town_Majia_Sanhe`, `Village_Sanhe`)
  hold Sanhe, and the township file also repeats Majia's main piece.
  - The build adds only the new piece. Majia (`nlsc:10013280`) becomes two outlines, and Sanhe
    (`nlsc:10013280006`) is added.
  - Majia and Sanhe are listed first, so the exclave answers where the files overlap (the engine
    takes the first unit listed).
  - The 206 village polygons with no code or name (unassigned ground, `未編定村里`) are left out.
- **Planner.** The planner may pool `hkg` and `chn` with small countries' admin 2. The 2026.12 plan
  pools them into `asia`, and `packbuild.admin2.packs assemble` builds them there.
- **Prefectures.** COD-AB's CHN is FAO's contribution and names no national upstream, so the pack
  carries COD-AB's [caveat](sources.md#raw-archive-and-lockfile). Only CHN is read from the global
  file (`lockfile.narrow`). GAUL's disputed units in that file (`XAC` Aksai Chin, `XAP` Arunachal
  Pradesh, `XPI`, `XSI`, `XSK`, `XSR`, `XXX`) have their own `adm0_pcode` at level 0, so they are
  never read as China's (the build checks every unit is a `CHN.` P-code); the worldview tables
  answer that ground per view. COD-AB gives English names only; local ones come from the [names
  build](names.md).
- **Share-alike.** China's counties and Macao's parishes ship from OpenStreetMap in the opt-in `-sa`
  packs ([OpenStreetMap -sa packs](#openstreetmap--sa-packs)), not here. `--with-osm
  <osm-study>/2026.12` still builds the study's `chn-sa` and `mac-sa` for comparison.

## Admin 2 worldwide

`python -m packbuild.admin2.packs` gives every country without a country pack its admin 2, from the
source `packbuild.admin2`'s study chose (placewise-data `coverage/computed/admin2-sources.md`):

| Source | Countries |
|---|---:|
| national portals (JPN N03, DEU VG250 Kreise, FRA départements, GBR ONS LADs, AUS ABS LGAs) | 5 |
| OCHA COD-AB global admin 2, national, IGO or NGO upstream, or FAO's contribution with a caveat (CUB, MAR, TJK) | 152 |
| geoBoundaries gbOpen (GHA and others), `-igo` (EGY, UZB, CPV) and `-pd` (BEN, PRI, GUM, MNP) | 11 |

Steps (each one's output is kept in `--work`):

```
W=<scratch>/admin2
uv run python -m packbuild.admin2.packs prepare --work $W     # prepared/<ISO3>.pkl, simplified at 25 m
uv run python -m packbuild.admin2.packs measure --work $W     # measurements-admin2.json (one unit per country)
uv run python -m packbuild.china twn hkg chn --out <china> --pw   # measurements-china.json
uv run python -m packbuild.planner estimate --index <index-v3.json> --coverage <coverage.json> \
    --measured $W/measurements-admin2.json <china>/measurements-china.json --drop mac --out m.json
uv run python -m packbuild.planner plan m.json --out <plan>
uv run python -m packbuild.admin2.packs assemble --work $W --plan <plan>/plan-<version>.json --out <out>
```

A country leaves without the raw archive, when its source may no longer be used:

```
uv run python -m packbuild.admin2.without <release>/*.pw --held \
    --inputs <release>/build-manifest.json --version <new> --out <out>
```

`--held` takes COD-AB's units of every country the licence gate refuses or holds (`COD_REFUSED`,
`COD_HELD` in `candidates.py`) and leaves its units from another source; `--countries KAZ MYS` takes
all of the countries named. Packs without such a unit are skipped. A pack with nothing left is not
written and leaves the release: all of `southern-europe` was COD-AB's. Installed copies of it stay
until the user removes them, and `placewise data update` passes over them.

The other units keep their ids, names, outlines, order and search entries: the pack is the one
assembling without the country gives. Its inputs record names what is left, and `rebuilt_from` the
pack and the countries left out. The next `prepare` from the raw archive takes the country again
unless its source is refused or blocked (`candidates.py`, `sources.lock.json`).

- **Layer.** One `admin2` polygon layer per pack, with these columns:
  - `id`: `codab:<pcode>`, `n03:`, `vg250:`, `insee:dep:`, `ons:`, `abs:lga:` or
    `gb:<ISO3>:<shapeID>`;
  - `name`: English where the source has it; empty where its name only says it has none ("n.a349",
    `packbuild.clean_names`), and then the unit answers nothing;
  - `name_<tag>`: every language the source tags;
  - `country`: ISO alpha-2;
  - `type`;
  - `source`: per row, where a pack mixes sources.

  The name index ranks units like US counties (base 0.45). COD-AB's Jammu and Kashmir unit (`XJK`)
  is left out because it has no ISO code.
- **Engine.** `crates/placewise-engine/src/naming/admin2.rs` handles every pack's `admin2` layer.
  A point gets the unit of the country the world pack places it in on de facto ground. If no unit
  contains it, it gets the nearest unit within the shore snap. Neighbours' units are never used.
  - It skips points in disputed areas unless the view reports the whole holder elsewhere. So the
    CN view keeps Taiwan's townships, but the IN view gives Kashmir no Pakistani unit.
  - Country packs' own rules (usa, can, ind) come first.
- **2026.12 plan.**
  - 168 countries, 48,625 units, and `chn`'s 358 prefectures.
  - 21 packs: `world-country` (37 small countries, CU and MA among them), 13 subregional pools
    (`asia` takes TJ and `chn`), and `aus`, `bra`, `chl`, `col`, `idn`, `jpn`, `mex`, `tha` and
    `vnm` alone.
  - 77.7 MB in total; the largest are `bra` (6.4 MB), `world-country` (5.2 MB) and
    `southern-europe` (5.2 MB); `asia` is 4.6 MB.
- **Coverage.** The packs answer admin 2 for 94.5% of the world's people (79.7% of land) in the
  default worldview.
- **Disputed ground.** GAUL's own units for disputed areas in the global file (`XAC`, `XAP`,
  `XPI`, `XSI`, `XSK`, `XSR`, `XXX`, `XJK`) have no ISO code and are never read. Where a country's
  units reach into a Natural Earth disputed area (Hotan and Ngari into Aksai Chin, Kashi into the
  Shaksgam valley, border slivers of Tan-Tan and Assa-Zag in Western Sahara), the engine answers
  them only as the worldview tables allow, with the area flagged and its decision traced; the IN
  view answers Ladakh's districts there.
- **Switch** (measured, never released): `--with-osm STUDY_DIR` (OSM for countries with no
  attribution-only source, as `-sa` packs). Use another `--work` folder.

## Regions layer

Each country pack ends with a `regions` polygon layer: the curated regions of placewise-data's
`datasets/regions/{usa,can,ind}.json` (CC BY 4.0, `datasets/LICENSE.md` there; read from a checkout
beside this repository or `$PACKBUILD_DATASETS`, see `packbuild/datasets.py`; registry id
`placewise-regions`), each drawn as the union of its `members`, which are features of the same pack.
`packbuild/regions_layer.py` builds it; every country builder calls it last.

| Column | |
|---|---|
| `id` | `region:gta`, `region:sf-bay-area`, `region:delhi-ncr` ... (the dataset id) |
| `name`, `short_name` | "Greater Toronto Area", "GTA" |
| `kind` | `metro` (OMB MSA/CSA, StatCan CMA), `official-planning` (an area a public body plans or governs as one: ABAG, Metrolinx, the NCR Planning Board), `vernacular` (a name in common use, drawn with official units) |
| `country` | ISO 3166-1 alpha-2 |
| `members` | comma-separated member ids: `census:06075`, `statcan:3520`, `pin:110001` |
| `aliases` | pipe-separated |
| `area_km2` | the union's area on the sphere |

Rows are smallest first, so `query` returns the most specific region and `query_all` every region
of a point (CN Tower: GTA, GTHA, Golden Horseshoe). Regions overlap freely.

- **Members.** US regions are counties (`census:<GEOID>`: the July 2023 OMB delineation for
  metros, ABAG's nine counties for the Bay Area); Canada regions are census divisions, subdivisions
  or CMAs (`statcan:<UID>`). India has no openly licensed district polygons (see the India pack),
  so an India region lists the districts its definition names (`districts`, spelled as the India
  Post directory spells them) and its members are the PIN areas filed under them, or, where the
  definition names units below districts, lists its PIN areas outright (the Mumbai Metropolitan
  Region: those whose post office is in its talukas; packs up to 2026.11.1 took them from LGD's
  sub-districts). A PIN area can cross a district line, so those outlines are the postal
  approximation of the units.
- **Build-time checks.** A member missing from the pack's layers, a region with no members, or
  (India) members that are not exactly the PIN areas of the listed districts fail the build with
  every problem listed: fix the dataset, never the build.
- **Union.** No geometry library: member rings are cut into directed edges, edges two members share
  (once each way) are dropped and the rest stitched into simple rings. Removing a pair of coincident
  edges changes no point's even-odd count, so the union answers exactly as its members' rings would,
  without the internal borders. Census and India Post boundaries share their borders' vertices, so
  their unions come out clean (the NCR's 520 PIN areas make 11 rings). StatCan layers are simplified
  per feature, so simplified neighbours overlap or gap by up to 10 m, and under even-odd an overlap
  would fall outside the region; the Canada build therefore keeps the members' rings unsimplified as
  it reads them (statcan's `raw`), dissolves them and simplifies the union once.
- **Location search.** `packbuild.regions` also generates `constants/countries/regions.py` from the
  same files. A region with `search_as` (the GTHA, the Delhi NCR core, the Bengaluru Metropolitan
  Region) has no entry there: location search reads its names as the region it names.

## Water pack

```
uv run python -m packbuild.water --version 2026.12                  # writes ~/.placewise/packbuild/out/world-water-2026.11/
uv run python -m packbuild.water --version 2026.12 --no-hydrolakes  # Natural Earth lakes only (12 MB pack)
```

| Layer | Kind | Source | Licence |
|---|---|---|---|
| `marine` | polygon | Natural Earth 1:10m `geography_marine_polys`: 294 named seas, gulfs, bays, straits, ocean halves | public domain |
| `lakes` | polygon | HydroLAKES v1.0 lakes of 10 km² or more (`--min-lake-km2`), simplified to 30 m (`--tolerance-m`), named from Natural Earth, then Wikidata (CC0), then HydroLAKES; plus Natural Earth's lakes (and NA/Europe supplements) HydroLAKES doesn't cover | CC BY 4.0, public domain |
| `reservoirs` | polygon | Global Dam Watch v1.0 reservoirs of 10 km² or more (`--min-reservoir-km2` defaults to the lakes' threshold) with a name, built as reservoirs (`LAKE_CTRL` empty), simplified like the lakes, that no named lake covers (`--no-reservoirs` leaves them out) | CC BY 4.0 |
| `rivers` | polygon | Natural Earth 1:10m river centerlines + NA/Europe supplements, as zero-area polygons (each line out and back, so boundary distances measure the line) | public domain |

Columns: `id` (`wikidata:Q...` where unique, else `ne:<ne_id>` / `hydrolakes:<Hylak_id>` /
`gdw:<GDW_ID>`), `name`, `type`, `wikidata`, `aliases` (pipe-separated), `area_km2` (polygons; rows
smallest first), `source` (lakes and reservoirs: `hydrolakes` / `naturalearth` / `gdw`, which sets
the shore margin), `elevation_m` (lakes and reservoirs: the surface in metres above sea level,
HydroLAKES' `Elevation` / Global Dam Watch's `ELEV_MASL`, NaN for Natural Earth's lakes and the
sources' -9999; it tells "On Lake Tahoe" from "Over Lake Tahoe" given an altitude, docs/water.md),
`scalerank` (rivers). Sources live in `packbuild/sources/water/` (registry `sources/water.json`).

- **Why a separate pack.** HydroLAKES makes it tens of MB, as big as the world pack (35 MB), and
  many users never need water; it rebuilds on its own schedule; and HydroLAKES' "don't redistribute
  in the original format" request stays scoped to the pack that carries a derivative of it. The
  Natural-Earth-only build is 12 MB (rivers 7.7, lakes 2.5, marine 1.5).
- **HydroLAKES download.** The 820 MB zip holds polygons largest first, so the build reads the
  zip's central directory by HTTP range request, fetches the .dbf (52 MB) and .shx, and inflates
  the .shp only up to the end of the last record kept (`sources/water/ranged_zip.py`): about
  220 MB in all at 10 km² (16,689 lakes); 1 km² (185,181 lakes) would need ~350 MB more.
- **Names.** HydroLAKES names 1,837 of its 16,689 lakes of 10 km²+. Natural Earth lakes covering an
  outline give it their name and Wikidata id (and are dropped); Wikidata lakes with an English
  Wikipedia article whose point falls inside name more (Dal Lake); unnamed outlines are dropped.
  HydroLAKES' `Country` (the outflow's) is never used.
- **Reservoirs.** Global Dam Watch (70 MB archive from figshare, cached in `gdw/`; only the
  reservoir .shp and .dbf are extracted) has 2,865 reservoirs of 10 km² or more; 2,300 have a name
  and are dam-made, and 1,222 of those are covered by no named lake (half or more of a grid of
  sample points inside them falls in the lakes layer: Lake Mead and Hirakud are named HydroLAKES
  outlines already, the Tehri reservoir is not). Names: `RES_NAME` when it says it is water, else
  `DAM_NAME` less "Dam", "Reservoir" added where needed (`sources/water/gdw.py`). Lake Tahoe and the
  other natural lakes behind lake-control dams stay lakes.
- **Rejected:** Marine Regions IHO Sea Areas (CC BY-NC-SA 4.0) and HydroRIVERS (HydroSHEDS v1
  licence); both ids are in `constants.licences.DENIED_SOURCES`. See `docs/water.md`.

## World postcodes pack

```
uv run python -m packbuild.postal --version 2026.12     # writes ~/.placewise/packbuild/out/world-postal-2026.11/
uv run python -m packbuild.postal --version 2026.12 --plan plan-2026.12.json \
    --previous ~/.placewise/data/world-postal-2026.11.1   # the plan's postal packs, ids kept
```

With `--plan` it writes the packs the release plan makes of world-postal's units
(`world-postal/<alpha-2>`): `jpn-postal`, `asia-postal`, ... and a `world-postal` pool of the rest.
Each pack holds whole countries, with every point's id as built (a code's `:2`, `:3` count within
its country). `--previous` names the previous release's postal packs (its `world-postal`, or the
`*-postal` packs a plan made): each point keeps the id it had there, matched by its place and point,
so a release build passes it (docs/postal.md, "Ids"). The engine answers a country from whichever
postal pack holds it. A plan that pools world-postal units with other data is refused.

| Layer | Kind | Source | Licence |
|---|---|---|---|
| `postal` | point | GeoNames postal codes, `allCountries.zip` (registry `geonames`, download `postal_world`, cached in `geonames-postal/`) | CC BY 4.0 |

Columns: `id` (`postal:<country>:<code without spaces or hyphens>`, then `:2`, `:3` ... for the
code's other points), `name` (the code as written), `place`, `country` (alpha-2), `reach_km` (u1,
whole km: the country's reach) and `secondary` (bool: every point of a code but its first, left out
of the name index). The name index holds each code as written and without spaces or hyphens; that
`codes` column is used at build time and not written. pack.json: `kind` postal, `covers` the alpha-2
codes of the countries it has points for, so auto mode fetches it for those only. Lookup rules and
the countries left out: `docs/postal.md`.

- **Rows.** 1,836,751 rows in 124 countries; left out: US, CA, IN (their packs carry postal areas),
  SG, PT, AE (undocumented sources), HK, MO (placeholder codes), Northern Ireland's BT codes (LPS
  terms), CEDEX codes and impossible points; then exact repeats and placeholder points (a coordinate
  3 or more codes share, where each has its own point too: Paris's centre). 867,468 points remain,
  507,930 codes in 116 countries; 59 MB installed; the ids (unique per point) are derived from
  country and code, not stored, which saves 25 MB (docs/pack-format.md, "Derived ids").
- **Reach.** Per country, 2 x the 90th percentile of the distance from each distinct point to its
  nearest neighbour, within 2 .. 30 km (`constants.postal`).

## Park packs

```
uv run python -m packbuild.parks usa usa-local can eur world --version 2026.12
```

NPS, USFS and PAD-US 4.1 (US), CPCAD (Canada) and the EEA's Nationally designated areas (36
European countries) as one polygon layer per tier, Wikidata points elsewhere; the US's local parks
(`parks_local`, tier 4) are the optional `usa-parks-local` pack, whose pack.json says `kind` parks,
`covers` US, `requires` usa-parks. `eur-parks` is optional too: `kind` parks, `covers` the
countries with sites (its name names no country: `constants.packs.MULTI_COUNTRY_REGIONS`, which
also lets the source registry list sources under `eur`). While the EEA's server is down, build it from
the published 2026.11.1 pack: `packbuild.parks eur --from-pack eur-parks-2026.11.1.tar.xz`. Tiers, ids,
sources and gaps in `docs/parks.md`.

## Notable pack

```
uv run python -m packbuild.notable --version 2026.12   # writes ~/.placewise/packbuild/out/world-notable-2026.11/
```

One point layer, `notable`: famous places from Wikidata (CC0), ranked by QRank page views (CC0).
Registry `sources/notable.json` (`wikidata`, `qrank`).

| Column | |
|---|---|
| `id` | `wikidata:Q...` |
| `name`, `aliases` | English label; English aliases and short names, `|`-separated, at most 6 (`sources/notable/aliases.py`: short forms like "UW" first, spelling variants of the name ("Harimandir") last, web addresses and the place's own codes dropped; "X railway station" also "X station") |
| `kind` | `airport`, `station`, `university`, `campus`, `stadium`, `museum`, `religious_site`, `bridge`, `park`, `beach`, `landmark`, `viewpoint`, `building` (`placewise.constants.notable.KINDS` maps each to a `PlaceKind`) |
| `fame` | 0..1: the place's percentile within its kind among the pack's places, averaged with its percentile within (kind, country) |
| `country` | ISO alpha-2 from Wikidata P17 when it names exactly one country, else "": informational only, never used to say where a place is (the boundary layers and the worldview do that) |
| `sitelinks` | Wikimedia articles about it |
| `iata`, `icao`, `ipeds`, `aishe`, `station_code` | external ids where Wikidata has them (station codes: Indian Railways, Amtrak, VIA Rail, else P296; upper case) |

- **Kinds.** `sources/notable/kinds.py` is the class allowlist: one SPARQL query per kind lists the
  instances of its root classes or their subclasses with a coordinate, an English label and a
  sitelink, never dissolved, demolished or closed; protected areas are left to the park packs and
  university faculties out. An item of several kinds takes the first in the list (the Eiffel Tower
  is a landmark, not a viewpoint; a cricket ground is a stadium, not a park). Airports need an
  IATA code (scheduled service); airports named for an air force, air base or the military are
  dropped everywhere.
- **Downloads.** The queries run on QLever's Wikidata endpoint (WDQS times out on classes this
  big; the Wikidata API rate-limits) as TSV, about 110 MB for all kinds, each cached with its
  sidecar in `notable-<kind>/wikidata`; a cached result whose sidecar names another query is
  fetched again. QRank is pinned to one dated file (2026-12-13, SHA-256 in the registry notes);
  QRank keeps only its three newest, so a rebuild after that needs the pin moved, or
  `--keep-downloads` on the build before to keep the cached copy.
- **Selection** (`sources/notable/rank.py`), 2026.11: 881,484 candidates; a floor of 1,000 page
  views a year (200 in India, the US and Canada) leaves 239,045; places with the same name key
  within 300 m are merged (a station and its building; the subway's "Union" and the railway's
  "Union Station"), the most famous keeping the others' names as aliases; then, per 16 km
  equal-area cell, the 5 most famous of each kind (12 in India, the US and Canada), plus every
  place at fame 0.98+ and every university, campus and airport: 177,373 places, 39 MB (the layer
  22 MB, the name index 18 MB; the budget is 40 MB); the build takes about 65 s and 1 GB from the
  cache. Viewpoints are all landmarks too, so none keeps that kind.
- **Lookups** (`crates/placewise-engine, notable.rs`): `Result.near` lists up to 3 notable places
  after the cities and parks, each only within the reach its fame gives (0.99+: 2 km, 0.9+: 1 km,
  else 300 m): the 3 best by `fame x (1 - distance / reach)`, listed nearest first. Airports
  (`Result.airport`) and places already named in `within` or `near` are left out. The label never
  changes.
- **Gaps.** Items without an English label (many Indian and Japanese stations have only local
  labels; Wikidata's `mul` labels are not read); India's universities without coordinates (only
  4,756 of 24,285 Wikidata items with an AISHE code have one); outlines (campuses, airports and
  stadiums are points); station complexes are merged only when their names match.

## World-towns pack

```
uv run python -m packbuild.towns --version 2026.12   # reads out/world-2026.11/, writes out/world-towns-2026.11/
```

One polygon layer, `towns`: the urban centres (class 30: 50,000+ people at 1,500/km²) and towns
(dense and semi-dense urban clusters, classes 23 and 22: 5,000+ people) of the GHS-SMOD R2023A
grid, epoch 2020 (JRC, CC BY 4.0; registry `sources/places.json`, `ghsl`), named from the world
pack's GeoNames places. pack.json: `kind` towns, `covers` `*`, `requires` world. The lookup rule is
in `docs/naming.md` ("Town and city outlines").

| Column | |
|---|---|
| `id` | `ghs:<country>:<geonames id>`: stable while GeoNames keeps the place |
| `name`, `geonames` | the naming place's name and its world `cities` id (`geonames:<n>`) |
| `class` | `centre` or `town` |
| `country` | the de facto country code the cluster was cut to (the world pack's `countries`) |
| `population` | GHS-SMOD's 2020 population of the cluster when the outline is all of it, else null (-1) |

- **No GDAL.** The 36 MB zip holds the 1 km Mollweide grid (ESRI:54009) as an 18 MB BigTIFF of
  256 x 256 LZW tiles with horizontal differencing, read tile row by tile row with numpy and a
  pure-Python LZW (`sources/ghsl/geotiff.py`, `lzw.py`; identical tiles are decoded once). Its
  class counts match JRC's published histogram exactly. Only the 1.1M settlement cells are kept,
  never the 650M-cell grid. The inverse Mollweide is `packbuild.projection.Mollweide`.
- **Clusters** (`sources/ghsl/cells.py`, `towns.py`): each cell gets the country at its centre
  (de facto, with the lookups' 12 nmi offshore reach); the US, Canada and India and cells out at
  sea are dropped; 4-connected cells of one class and country form a cluster, so San Diego and
  Tijuana, or Detroit and Windsor, are cut along the cells' edges. The name is the most populous
  GeoNames place of the cluster's country (no sections, historic or abandoned places) in its cells,
  else in a cell next to them; clusters without one (mostly small semi-dense ones) are dropped.
- **Outlines** (`sources/ghsl/trace.py`): the cells' edges as rings (cells that touch only at a
  corner stay apart), holes of up to 25 km² filled (parks, rivers), simplified to 400 m in
  Mollweide and unprojected.
- **2026.11.1:** 1,102,488 settlement cells, 840,829 outside the three countries, 112,446 clusters,
  39,220 named (7,466 centres, 31,754 towns; 29,389 with a population). The build takes about 22 s
  and 0.7 GB from the cached zip; the pack is 7.8 MB on disk (its ids derived, not stored). The zip
  is the only download; it can be deleted once the pack is built.
- **Gaps.** The 2020 grid misses newer growth; GeoNames' place can be a suburb's where the town's
  own point lies outside the cluster; one urban centre can hold several cities (Tokyo, Kawasaki and
  Yokohama), which the lookup's roll-up rule separates only for places of 100,000+ people.

## OpenStreetMap -sa packs

`python -m packbuild.osm.sa` ([docs/share-alike.md](../../docs/share-alike.md)) builds the
share-alike packs: OpenStreetMap's admin levels where no attribution-only source has them, by the
moderate rule (placewise-data `research/osm-sa-study.md`, "Decision"). `SHIP` lists them;
`packbuild.osm.report.decided` recomputes it from the study's JSON (`python -m packbuild.osm
--rules-only` writes it there as `decision`), and a test holds the two together.

| Country | Levels (OpenStreetMap admin_level) | Units |
|---|---|---:|
| CN | admin 3: counties (6) | 2,820 |
| IN | admin 2: districts (5); admin 3: tehsils (6) | 782; 6,434 |
| RU | admin 2: municipal districts and urban okrugs (6), the federal cities' okrugs (5) standing in | 2,326 |
| IR, DZ, IL, JO, AL | admin 2 and 3 | 478 + 1,131; 550 + 1,537; 15 + 232; 51 + 89; 61 + 371 |
| MA | admin 3: communes (8) | 1,496 |
| HK, MO, XK, NI | admin 2 | 18, 8, 38, 153 |

```
W=<scratch>/sa; CACHE=<the osm study's cache, holding its extracts' cuts>
uv run --group osm python -m packbuild.osm.sa prepare --work $W --world <world pack> --cache-dir $CACHE
uv run python -m packbuild.osm.sa measure --work $W            # $W/measurements-sa.json: a unit sa/<ISO2> per country
uv run python -m packbuild.planner estimate ... --measured <admin2> <china> $W/measurements-sa.json --out m.json
uv run python -m packbuild.planner plan m.json --out <plan>
uv run python -m packbuild.osm.sa assemble --work $W --plan <plan>/plan-<version>.json --out <out> --version 2026.12
```

- **Units** come from the archived, locked extracts (the study's cut of each), not from the study
  packs: each unit is given to the country the world pack answers de facto at a point inside it, as
  in the study. A unit OpenStreetMap tags `claimed_by` another country is left out: Russia's extract
  holds both Crimea's Russian municipal units (`claimed_by=RU`) and Ukraine's raions
  (`claimed_by=UA`); the world pack answers Crimea as Russia de facto (decision 0014), so the 10
  Ukrainian raions go, and the worldview tables keep the Russian ones out of every view that
  reports Ukraine. A level's stand-ins (`levels.FILL`) are added where no unit of the level holds
  their representative point (Moscow's 12 okrugs, Saint Petersburg's 18 districts, Sevastopol's 4).
- **Layers**: `admin2` and `admin3`, the admin 2 packs' columns (`id` `osm:r<relation>`, `name`
  English where OpenStreetMap has `name:en`, else its `name`; `name_en`, `name_und` (OpenStreetMap's
  `name`), `country`, `type`), simplified at 25 m; name index kinds `admin2` and `admin3`.
- **Packs** (2026.12 plan): `chn-sa` 10.6 MB, `ind-sa` 13.1 MB, `rus-sa` 8.3 MB, `dza-sa` 2.4 MB,
  and `world-country-sa` 3.4 MB (AL, HK, IL, IR, JO, MA, MO, NI, XK): 37.9 MB. The planner pools
  share-alike units only with each other.
- **Licence**: a `-sa` pack holds OpenStreetMap data only, `requires` `world` and names no
  `fallback`; its pack.json (so its manifest and index-v3 entry) carries `share_alike`, `licence`
  (`ODbL-1.0`), `licence_url`, `attribution` ("© OpenStreetMap contributors"), `copyright`, the ODbL
  4.3 `notice` and the 4.6 `offer`. `packbuild.release` refuses a `-sa` pack holding any other
  source, lacking a notice or naming a fallback, and its release notes explain the opt-in.
- **Re-measure** with `python -m packbuild.osm` each release, and drop a level the release an
  attribution-only source covers it.

## Name index

Every builder ends with `write_pack(..., names=names.for_pack(<pack>, layers))`: the pack's `names/`
directory (`docs/pack-format-schema2.md`, "Name index") that forward search reads. What goes in is data, one
`LayerNames` per layer in `packbuild/name_specs.py`: the official name columns, pipe-separated
`aliases` (short capitals such as "GTA" become abbreviations; columns a build lacks are skipped, so
world `aliases` columns are picked up as soon as they exist), former names, exact codes (columns or
templates such as `CA-{code}`, plus id prefixes such as `iso:` whose remainder is a code), name
suffixes to drop (India Post's "S.O", "B.O"), a label point for polygon layers (Census
`intpt_lat/lon`) and a rank on one scale across packs: populated places, counties, census divisions
and admin-1 units by population, CGNDB places by their scale and generic term (a community or
neighbourhood shown at 1:1.2M ranks like a town). Ids are always indexed. A layer of mixed kinds
names a `kind_column` and maps its values to PlaceKinds (`kind_values`): world-notable's `kind`
column, so a museum is found as a building and a station as a station; its rank is 0.15 + 0.7 x
(fame - 0.5) / 0.5 for fame 0.5+, its codes IATA, ICAO, station codes and the bare QID.
