# Changed answers

What placewise 0.3.0 answers differently from 0.1.x for the same question, and why. API changes and
how to migrate are in the [changelog](../CHANGELOG.md). Contested places cite their record in the
[decision
register](https://github.com/amolvenkataraman/placewise-data/blob/main/decisions/INDEX.md), by
number; every record is approved.

Each class of change is also listed in `golden/approved-deviations.json` (lookups and search) or
`golden/geo-deviations.json` (coordinate maths) with the fields it may touch. A new release is
compared with the previous answers over 1.3 million queries, and a difference outside these classes
fails.

## At a glance

| You used to get | Now | Section |
|---|---|---|
| English or mixed names | the local name, with English in `name_en`, where the packs carry names | [Names in local languages](#names-in-local-languages) |
| `disputed` only for some areas | every disputed area is flagged, and the answer names its decision | [Worldview 2.0](#worldview-20) |
| Shenzhen as the city of a Hong Kong point under `CN` | a Hong Kong place | [Worldview 2.0](#worldview-20) |
| Karnataka for "Mysore", a place for "75007" | Mysuru, the postcode | [Search order](#search-order) |
| a country for Scarborough Shoal, Abyei, the Spratly Islands and Bir Tawil | no country | [Worldview 2.0](#worldview-20) |
| water beside the point with `near=False` | nothing in `near` | [`near=False`](#nearfalse-drops-the-water-beside-a-point) |
| no postcode or city for some borders and territories | one | [Postcodes near borders](#postcodes-near-borders) and the two after it |
| a town up to 30 km away in a national forest or park's backcountry | the forest, or the park alone | [Park and forest labels](#park-and-forest-labels) |
| a point read out of `"SW1A 1AA"` | `ValueError` | [Text that is no coordinate](#text-that-is-no-coordinate) |
| `along_track` never negative | signed | [Coordinate maths](#coordinate-maths-in-geocoordinates) |

## Points, distances and labels

- **A point exactly on a border belongs to one side**: the one east of a north-south edge, north of
  an east-west one. It could be either side, both or neither. The rule is the same on every
  platform ([pack-format-schema2.md](pack-format-schema2.md#polygon-layers)).
- **Distances and bearings** differ in their last bits: under a millimetre, and under 0.0002
  degrees. They are now the same bits on every platform.
- **Far at sea**, a country just inside 200 nautical miles is named where it used to be missed: "On
  the Indian Ocean, 368 km NW of Australian Indian Ocean Territories".
- **Small islands** beyond every state's territorial waters (the Aleutians, the Dry Tortugas,
  Nunavut) answer. They raised `KeyError`.
- **Unnamed admin-1 slivers** (Natural Earth's `ne:ATA+99?`, `ne:VEN+99?` ...) are no admin1: a
  point in one has none, one at sea the nearest named one. They were named by their id.
- **At sea**, beyond 12 nautical miles of land, the time zone is the nautical one of the longitude
  (`Etc/GMT+10` at 150° W, source `nautical:longitude`). There was none.
- **"At" an airport depends on its size**: within 2.5 km of a large one's reference point, 1 km of a
  medium one's, 0.5 km of a small one's. It was 2 km for all ([naming.md](naming.md#airports)).
- **Typed prefixes** whose close spellings tie are settled the same way on every platform, so a few
  suggestions changed ([search.md](search.md#ranking)).

- **Chinese and Japanese labels** run from the largest place to the smallest with nothing between
  them, as addresses there do: 日本東京都, 中国北京市, 台灣臺北市臺北. A label with a name in any other
  script keeps commas ([naming.md](naming.md#the-parts-of-a-label)).
- **On water**, a label in another language is the water's name alone: 北冰洋, "lac Ontario".
- **"On the Persian Gulf (Arabian Gulf)"** has its "the".
- **Scarborough Shoal, the Spratly Islands and Bir Tawil** are labelled with their names. No country
  holds them, and the label was empty.

## Worldview 2.0

0.3.0 answers contested places from a table compiled from placewise-data's worldview dataset, where
0.1.x used Natural Earth's columns and a short list of exceptions. Each contested answer names its
decision in `sources["worldview"]` ([worldviews.md](worldviews.md)).

| What | Now | Decisions |
|---|---|---|
| `disputed` | set for every Natural Earth disputed area, whoever holds it, India's included | 0003 |
| `disputed.name` | a neutral or the administrator's name: Falkland Islands, Southern Kuril Islands, Senkaku Islands; a view's official name under that view (Malvinas Islands, Diaoyu Islands) | 0024, 0029 to 0032 |
| No country by default | Scarborough Shoal, the Spratly Islands, Abyei, Bir Tawil, the Southern Patagonian Ice Field, Rockall, Bassas da India, Perejil, Hans Island: nobody holds the land, or its status was left open | 0032, 0027, 0026, 0049, 0069, 0043 |
| Areas Natural Earth gives a code of their own | the country holding the ground: Guantánamo Bay the United States, Baikonur Kazakhstan, Bajo Nuevo and Serranilla Colombia | 0049 |
| `admin1` under a view | that view's own: Hong Kong, Macau and Taiwan under `CN`, Fujian for Kinmen; none where a view gives a claimant no subdivision | 0002, 0004 to 0019 |
| City under a view that merges a territory | the territory's own: Sheung Shui under `CN` is "Fanling, Hong Kong, China", not Shenzhen's | 0055 |
| Western Sahara under `US` | Morocco | 0017 |
| Seas with two names | both by default: Sea of Japan (East Sea), Persian Gulf (Arabian Gulf); one under some views | 0033, 0034 |
| Gulf of Mexico, Lake Ontario | unchanged; Gulf of America and Lake America under `US` | 0035, 0036 |
| `UN` and `WB` | no longer views | 0002 |

## Worldview fixes

Matsu and Wuqiu are on the map from data 2026.12: Taiwan, Lienchiang or Kinmen, where they were
China or open sea. Views that give them to China answer Fujian, with the county as `admin2`
([worldviews.md](worldviews.md#matsu-and-kinmen), decision 0004).

## The TW view

Under `TW`, everywhere outside Taiwan now answers as by default, except the Paracel, Spratly and
Diaoyutai Islands. Mainland China is China, named "People's Republic of China"; it was Taiwan.
Elsewhere the country is the one holding the ground: India for Arunachal Pradesh, Russia for the
southern Kuril Islands ([worldviews.md](worldviews.md#the-tw-view), decision 0051).

## Names in local languages

With packs that carry names (data 2026.12 on), `Place.name` is the name people there use: भारत, 北京市,
Brasil, México. `Place.name_en` has the English one. Ask for English with `languages=["en"]`, per
call or in the settings ([naming.md](naming.md#names-in-local-languages)). Packs without names
answer as before.

Search finds a place by any of its names. Short prefixes may complete to a local name first ("Ce"
gives Česko).

## Search languages

A place found only by a name in a language you didn't ask for comes after every other match
([search.md](search.md#ranking)). Typing "Poo" gives Pune, not the United States by its name in Vai.

## Search order

- A number is a postal code first: "75007" gives the codes before Paris's 7th arrondissement, and
  "75007, France" finds the code. It found nothing.
- A state found only by a former name or an alias comes after a city of that name: "Mysore" is
  Mysuru, not Karnataka, and "Queens" is not County Laois.
- "Taiwan, Province of China" and "Falkland Islands (Malvinas)" find the place and are no longer in
  `aliases` (decision 0066). A country's name with a comma, "Korea, Republic of", is read as one
  name.

The rules are in [search.md](search.md#ranking).

## English names in 0.3.0

Data 2026.12 changes the English name of 24,089 features, against 2026.11.1. The full list, with
both names and the source of the new one, is placewise-data's
[`research/english-names-0.3.0.tsv`](https://github.com/amolvenkataraman/placewise-data/blob/main/research/english-names-0.3.0.tsv).
The rules are decision 0001 and, for romanisations, 0056 to 0065:

| Class | Features | What changed | Examples |
|---|---|---|---|
| `english` | 14,381 | Wikidata's or GeoNames' English name, where the stored one was mostly local | Bosporus to Bosporus Strait |
| `spelling` | 6,699 | marks, case or punctuation only | Muzaffarābād to Muzaffarabad |
| `local` | 1,505 | no source has an English name, so the local one answers | Pilsen to Plzeň |
| `cldr` | 989 | Unicode CLDR's English name | Lisboa to Lisbon, Wien to Vienna |
| `gazetteer` | 257 | a national gazetteer's romanisation | Hsinchu to Hsinchu County |
| `fallback` | 133 | a computed romanisation | Dovhopillya to Dovhopillia |
| `naturalearth` | 109 | Natural Earth's English name | Karlovarský to Karlovy Vary |
| `curated` | 9 | a curated override | Distrito Federal to Mexico City |
| `pack` | 7 | the pack's own name, cleaned | |

## `near=False` drops the water beside a point

`Result.near` no longer lists the lakes, seas and rivers beside a point on land when `near=False`.
They were the costliest part of such a lookup. The water a point is on (`water`) and the label are
unchanged, and a point on the sea keeps its offshore country.

## Postcodes near borders

A point near a border gets its own country's nearest postcode within reach. It got none when the 8
nearest postcodes were all the neighbour's.

## Postcodes of territories

French Guiana, Guadeloupe, Martinique, Réunion, Mayotte, Svalbard, Christmas Island and the Cocos
Islands get postcodes: Cayenne reads 97300. They had none, because the source lists them under the
territory's own code.

## Cities of Western Sahara

A point there gets its city, under every view: "Laayoune, Laâyoune - Boujdour - Sakia El Hamra,
Morocco". It had none where the view answers Morocco (decision 0017).

## Park and forest labels

In a national forest or grassland, or one of Europe's nature parks, biosphere reserves and protected
landscapes, and in no town, the label names it: "Eldorado National Forest, California, United
States" 18 km east of Pollock Pines, which it used to name. These take in whole towns, so in a town
or within 5 km of one the label is still the town's: "South Lake Tahoe, California, United
States". A national or state park's label names a town only where the point is in it or within 5 km
of it: in Yosemite's backcountry "Yosemite National Park", where it read "Yosemite Valley, Yosemite
National Park" 24 km from the valley ([naming.md](naming.md#labels)).

Over the golden queries with the 2026.11.1 packs, 6,850 of 1,323,489 labels change and nothing
else: 5,589 name a forest (2,989 of them read only the state and country), 1,214 drop a town from a
park's label and 47 name another Forest Service unit, such as Land Between the Lakes.

## Text that is no coordinate

`geo.parse` raises `ValueError` for text with a word no coordinate has. It used to skip the words
and read the digits: "SW1A 1AA" was (1, 1). Hemisphere letters, `lat`, `lon`, `deg` and the like,
`geo:` URIs and map links read as before.

## Longitude 180

A lookup at longitude 180 answers as one at -180, the same meridian. It used to be outside every
outline: on land in Chukotka it read "Offshore". The result keeps the longitude you asked for.

## Coordinate maths in geocoordinates

`placewise.geo` now runs on the geocoordinates crate, so its answers are the same bits on every
platform. Rounding differs by less than a micrometre. What else changed:

**Headings, destinations and paths**

| Change | Where |
|---|---|
| **`along_track` is signed**: negative when the closest point is behind point 1 | `along_track` |
| A latitude beyond 90 degrees, or a NaN, answers NaN, as `haversine` does | all but `equirectangular` |
| Points 1 and 2 in one place or exactly opposite fix no path: NaN | `cross_track`, `along_track` |
| One place written two ways (180 and -180, a pole at two longitudes) has heading 0 | `initial_bearing`, `final_bearing` (180) |
| From a pole, a heading is measured from the meridian of the longitude given | `destination` |
| Between exactly opposite points one great circle is followed; the answer used to stay at an end | `along` |
| Up to 26 m lost within a millimetre of opposite, and 1 cm beside a pole, are right now | `midpoint`, `along_track`, `destination` |

**UTM, UPS and MGRS**

| Change | Where |
|---|---|
| **UPS stops at the polar caps** (84 N, 80 S); elsewhere is a ValueError | `to_ups`, `from_ups`, `from_mgrs` |
| **MGRS references stop at 1 m**, 5 digits per axis | `from_mgrs` |
| **A forced zone reaches 30 degrees** from its central meridian; farther is a ValueError | `to_utm`, `from_utm` |
| A NaN or a latitude beyond 90 is a ValueError that names the point, also for one point of an array | all |
| A northing across the equator or the pole from its hemisphere is a ValueError | `from_utm` |
| A square that its zone cuts gives the centre of the part inside | `from_mgrs` (`1NAA`) |
| A square outside its zone altogether is refused | `from_mgrs` (`32XNJ`) |

**ECEF, Web Mercator, tiles, geohashes and Plus Codes**

| Change | Where |
|---|---|
| **Geohashes are 1 to 12 characters, zooms 0 to 30**; beyond is a ValueError | `geohash_*`, `tile*`, `quadkey` |
| A latitude beyond 90 or a NaN is NaN where the answer is numbers, a ValueError where it is a code or a tile | all; Plus Codes clip latitude, as their specification has it |
| 180 is the place -180 is, and 181 is -179 | `geohash_encode`, `tile`, `to_web_mercator` |
| A tile that doesn't exist is a ValueError | `tile_bounds`, `quadkey` |
| Metres off the square map are NaN | `from_web_mercator` |
| A code shortens across the antimeridian too, and never to a bare `+` | `plus_codes.shorten` |
| A cell's edges are the decimals they stand for (21.246, not 21.245999999999995) | `plus_codes.decode` |
| A code naming no place on the globe is not valid, and spaces around a code are ignored | `plus_codes.is_valid`, `is_full`, `is_short` |
| Arrays of two dimensions keep their shape | `geohash_encode` |

In lookups this changes one thing: exactly at the South Pole, the heading to the airport there is 0.
