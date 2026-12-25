# Town borders, country by country

`packbuild/municipal_borders` turns a country's official borders into a layer that names the town of a
point. What differs between countries is in one small record each, `packbuild/municipal_records/<ISO3>.json`.
This page is how to fill one in, check it and build its pack.

## The steps

```
export MUNICIPAL_PACKS=<folder of the published packs, with index-v3.json>
M="python -m packbuild.municipal_borders"

$M new PER                       # a draft from COD-AB (levels 2 and 3) and the published packs
$M check PER                     # the levels side by side, and what looks wrong
                                 # edit packbuild/municipal_records/PER.json; repeat
$M validate PER                  # form, licence and upstream, nothing left to do
$M build PER --out <folder>      # per-municipal-2026.12.2.pw, or a published pack with its rows marked
```

`new --levels 2 3 4` drafts more of COD-AB's levels, `new --geoboundaries ADM3` adds geoBoundaries'. The
first `check` of a country downloads its files and its people (GHS-POP tiles); `places` fetches the
localities of Overture's places, once for every country (about half an hour). They stay in
`~/.placewise/packbuild/municipal` (`--cache`). The dependencies are the `municipal` group:
`uv sync --group municipal`.

## Which level

The town is what people there write in an address and answer when asked where they live. It may be a
district inside a city plus the city: **San Juan de Lurigancho** and **Lima**. The unit is then the
town (`locality`) and `rollups` give the city (`city`).

`check` prints, for each level:

| Line | Reads |
|---|---|
| people in a town | the share of GHS-POP's people inside a municipal unit |
| linked to GeoNames | units that are a town of the world pack, so they answer with its names in every language |
| GeoNames towns named right | GeoNames' towns lying in a unit of their name |
| places: ... | the locality of Overture's places: the unit's own name, its city's, another unit's, none's |
| **PLACES RIGHT** | the first two of those, each place weighted by the people around it |
| Today's packs | the same share in the published packs |

The level with the most places right is usually the one. Then work down the lists under the table:

- **Perhaps roll up**: units where a fifth of the places write a bigger city nearby. Add the city's own
  districts as `rollups`; leave a town that merely has a big neighbour. The JSON report
  (`suggested_rollups`) has them ready to copy.
- **Perhaps link**: a unit whose town has another name (Tingo María, in the distrito Rupa-Rupa): `links`.
- **Perhaps spell**: the source lost letters ("Kadiköy" for Kadıköy): `clean.spelling`.
- **Biggest disagreements**: what is left, by people. Look at the point before believing either side:
  a place's locality is often its province.
- **Names of several units**: two places of one name, or a mistake of the source. Look at both:
  `clean.names` puts a wrong one right.
- **Ambiguous links** and **unlinked units**: a wrong link is worse than none.

`check --apply` puts all three kinds of suggestion into the record. They are what places write, not a
decision: read the diff, take out what is wrong, and check again (a rename can make a link needless).

**Shown under a name unlike the official one** lists linked units whose town an answer would call
something else in the country's own language, because GeoNames or Wikidata has a wrong name (Lima's
Miraflores is "san borja") or one that says what the place is ("Selçuk district"). Where the shown
name is wrong, set the unit's link to `""`, so that it answers with its official name, and say why in
`known_limits`. Where most are, `"clean": {"unlink_misnamed": true}` leaves all of them unlinked and
the report's `unlinked_misnamed` lists them. An unlinked town has no names in other languages, so this
is for until placewise-data has the right names (the unit's own, in the source's languages, are in
the pack's names table). Old, short and second-language names are listed too:
those are not wrong.

**Shown in another spelling** ("Paranaque City" for Parañaque) is for a curated name in
placewise-data's `datasets/names/overrides.json`, not for unlinking: the town keeps its id and its
names in other languages. The JSON report's `respelled` lists them all.

Where the units' own names are their towns' names, `"clean": {"town_names": true}` is better than either:
a linked town then shows the unit's name in the languages the source has, and keeps its id and its
other names. Not where the source's names are a district's ("Mueang Chiang Mai") or lost their accents.

A name that is only the shown one without its accents (`name_en` "Cesme" beside Çeşme) is left out and
stays searchable; where GeoNames' English name is only a label ("Selçuk district"), the unit's own
spelling stands in for it.

This is a development measure from data anybody can see. The score of a country is taken by somebody else,
from borders and addresses the builder never saw: don't tune a record until this number is 100.

## The record

```json
{
  "schema": 1,
  "iso3": "PER",
  "status": "draft",
  "reasons": ["The distrito is the municipality and the town people and addresses name."],
  "source": {"id": "ocha-cod-ab", "licence": "CC-BY-3.0-IGO",
             "upstream": "Instituto Geográfico Nacional (IGN)", "date": "2015-07-24"},
  "layers": {
    "admin2": {"format": "pack", "pack": "south-america", "layer": "admin2"},
    "admin3": {"url": "https://...", "sha256": "...", "size": 10554779, "format": "geoparquet",
               "id": {"column": "adm3_pcode", "prefix": "codab:"},
               "names": [{"column": "adm3_name", "tag": "es"}]}
  },
  "town": "admin3",
  "clean": {"accents_from_geonames": true},
  "links": {"codab:PE250101": "geonames:3693345"},
  "rollups": [{"city": "geonames:3936456", "where": {"column": "adm2_pcode", "equals": "PE1501"},
               "why": "the districts of Lima province are one city"}],
  "known_limits": ["Borders of 2015: districts made since then are missing."]
}
```

| Field | |
|---|---|
| `status` | `draft`; `checked` once somebody other than its author has checked it; `refused` (its terms or its borders won't do); `needs-decision` (the maintainer's: a contested border or name). Only the first two build |
| `reasons` | why this status and level, in words; the first is the one shown |
| `source` | the registry id, the licence, **who made the borders** (`upstream`) and their date |
| `layers` | the candidate levels, `admin1` to `admin4`. A file has `url`, `sha256`, `size`, `format`, `id`, `names` (BCP-47 tags; `und` when unknown; `"unless": [columns]`: not of this language where one of those has the same name, as Switzerland's file repeats Genève in its German column; `"matches"`: the pattern whose group is the name, where a column holds two, "Merano/Meran") and maybe `type` (`{"column": ...}` or `{"value": "distrito"}`), `layer` (of a GeoPackage), `member` (the path of the file in a .zip or .7z; of the `.shp` for a shapefile), `encoding` (of the names, where a shapefile does not say it, as Istat's), `"join": true` (the rows of one `id` are pieces of one unit: Belgium's statistical sectors), `merged` ({a unit's id: the id of the unit it is now a part of}, without prefixes: a law newer than the file joined them, or the file has a city's parts alone, as Vienna's districts; the id may be a new one if two units or more have it), `pages` (GeoJSON that a service gives in pages: the URLs after `url`; `sha256` and `size` are of all the pages, one after another; all must be in the coordinates of the first) and `source` (when it isn't the record's). `format` is `geoparquet`, `geojson`, `topojson`, `flatgeobuf`, `geopackage`, `sqlite`, `shapefile` or `filegdb` (both zipped), or `pack`: a layer a published pack already has |
| `town` | the level that is the town |
| `filter` | `drop`: rows that aren't units at all. `not_municipal`: units that are no town (a lake, a forest, a zone, disputed ground); they stay in the layer, so that no neighbour's name reaches into them. Rules: `column`, one of `equals`, `in` and `matches`, and `why`. `one_town` (`{"why": ...}`): only units linked to a town and holding no other town of GeoNames (a section, `PPLX`, is none) are municipal, with those a roll-up makes a part of its city (`as: town`); for countries whose municipality mostly holds several towns, where no town may lose its name |
| `clean` | the names as shown: `replace` ([[pattern, to]]), `strip_prefix`, `strip_suffix`, `title_case`, `spelling` ({as published: as written}), `accents_from_geonames`, `ignore` (words that make no difference when names are compared: `["City"]`, so that Bacoor City is Bacoor; the name shown keeps them), `stem` (link a unit to the town in it whose name starts with the same letters, at least so many: Yaltynska and Yalta), `names` ({unit id: name}, where the source has another unit's name: Chile's file calls Pozo Almonte Tocopilla; or a name that reads as none: Italy's comune None), `english` ([unit ids] whose town has a wrong English name, "do not use" for Eislingen: with `town_names`, the unit's name is the English one too), `show_tag` (the language of `name`; default `en`, else the first), `show_tags` (rules with a `tag`, where a part of the country speaks another: French in Wallonia). The published name stays, as an alias |
| `links` | {unit id: GeoNames id}, over the automatic links; `""`: no town |
| `rollups` | units whose city is a bigger one: `city`, `where` and `why`, or by parent, `{"by": "adm2_pcode", "name": "adm2_name", "matches": "^Kota (.+)$"}`, which finds each city by name inside its group. With `"optional": true` a group without a town of its name is left alone, with `"unlinked": true` so are the units that are a GeoNames town themselves (Ella is a town in its own right, not Badulla), and `"except"` lists more such units by id. `{"unit": {"pack": "idn", "layer": "admin2"}, "name": "adm2_name", "why": ...}` gives the units still without a city that layer's unit of the same name (Badung for Kuta): only where they are really part of it. `"as": "town"`: the units have no name of their own that people use |
| `known_limits` | what is wrong and stays wrong; the pack's manifest carries it |

**Licences.** Public domain or attribution only. The upstream decides, not the label: COD-AB's files of
Hungary and Kazakhstan say CC BY-IGO and come from OpenStreetMap. `validate` refuses an upstream that
names OpenStreetMap, GADM or UN SALB, a COD-AB country HDX says comes from one of them
(`COD_REFUSED` in `packbuild/admin2/candidates.py`: Malaysia's upstream reads "UNHCR", its methodology
"from www.gadm.org"), and a licence without an analysis ([sources.md](sources.md)). Read the methodology
and the caveats of the dataset's page, not only its source.
Without a stated upstream, find it before anything else.

**Contested ground.** A border or a name that is contested is the maintainer's to decide: mark the units
`not_municipal`, say so in `known_limits`, and set `needs-decision` when the pack can't do without it.

## What the build does

- **Outlines** are simplified together (25 m, World Mollweide): a border is cut where the units sharing
  it change, and each stretch is simplified once, so neighbours keep the same vertices. `check` measures
  slivers; a source that draws a border twice keeps its own.
- **Links**: a GeoNames town is a unit's when it lies in it (or within 5 km) and one of its names in any
  language is the unit's, or nearly; the seat of a higher level first, then the bigger town. One town per
  unit, one unit per town.
- **Columns** of the layer: those of an `admin2` layer ([packs.md](packs.md)), and `municipal` ("1"),
  `geonames` (the town's row in the world pack), `city_geonames` (the bigger city's), `aliases` and
  `source`.
- **A layer a published pack already has** isn't copied. The build writes that pack again with the
  columns added: same outlines, ids and name index. Records of one pack go in one command
  (`build TUR SAU`), or the second replaces the first.
- Two builds of the same record are the same bytes.

## Into a release

The packs `build` writes are trials. A release needs, for each country's file, a source and lockfile
entry in placewise-data ([sources.md](sources.md)); a published pack is rebuilt from its raw source with
the same columns, not from its own `.pw`; and `packbuild.coverage.grade` lists the country as municipal.

## The work list

`$M countries --codab ... --geoboundaries ... --research ... --out countries.csv` writes every
country's candidate source and level with its licence, upstream and what blocks it, most unserved people
first. `packbuild/municipal_borders/survey/levels.py` holds the hand-written part.
