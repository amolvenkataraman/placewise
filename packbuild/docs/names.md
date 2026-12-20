# The names build

How the names in packs are gathered, linked, chosen and split into names packs. What a user sees is
in [docs/naming.md](../../docs/naming.md#names-in-local-languages).

`python -m packbuild.localnames` has one command per step:

| Command | What it does |
|---|---|
| `wikidata` | asks QLever for the Wikidata names of the packs' items, into the archive |
| `english` | the name-and-place lookups for features without an English name, into the archive |
| `build` | gathers every candidate name of every feature: `candidates.tsv.gz` |
| `tables` | chooses display names and aliases: `names-<version>.tsv.gz`, which pack builds read |
| `units` | measures names units for the planner |
| `packs` | writes the planned names packs |
| `report` | conflicts and coverage, into placewise-data's `coverage/names/<version>.json` |
| `english-diff` | English names that differ from a release's |

```
export PACKBUILD_ARCHIVE=~/placewise-raw
OUT=~/.placewise/packbuild/out
uv run python -m packbuild.localnames wikidata $OUT/*-2026.12      # new answers: lock them
uv run python -m packbuild.sources lock
uv run python -m packbuild.localnames build $OUT/*-2026.12 --out names
uv run python -m packbuild.localnames english $OUT/*-2026.12 --candidates names/candidates.tsv.gz
uv run python -m packbuild.sources lock
uv run python -m packbuild.localnames build $OUT/*-2026.12 --out names    # again, with them
uv run python -m packbuild.localnames tables $OUT/*-2026.12 --candidates names/candidates.tsv.gz \
    --out names --data ../placewise-data
```

A release built from locked inputs needs only `build` and `tables` ([release.md](release.md)).

## Candidates

- **Features** (`features.py`): every feature of every layer that has a name, as
  `<pack>/<layer>/<id>`, with its group (country, admin1-3, city, town, locality, metro, airport,
  poi, park, water), its point, country, admin-1 and population, and the keys it carries: GeoNames
  id, Wikidata item, ISO 3166 code, IATA and ICAO codes, US county FIPS.
- **Links** (`links.py`): a Wikidata item and a GeoNames id per feature, each with the method
  that found it: the feature's own, GeoNames' `wkdt` alternate names, Natural Earth's
  `WIKIDATAID`, Wikidata's P1566 (GeoNames id), P882 and P12746/P12747/P6425 (FIPS and LGD), or a
  country's GeoNames id from countryInfo.
- **Wikidata** (`sources/wikidata.py`): POSTs to QLever naming the items one by one (2,000 a
  request, one request at a time with a pause) and archives the verbatim TSV answers as a page
  folder; `fetch` re-asks the same keys (`fetch.method` `wikidata-values`). The items linked
  after `labels` was archived (new packs, corrected links) are asked for alone, into
  `labels-more`, which the build reads after `labels` once it is locked.
- **Candidates** (`candidates.py`, `sources/national.py`): `candidates.tsv.gz`, one row per (feature
  id, BCP-47 tag, name, kind, source, match method), kind `official`, `local`, `alias` or
  `transliteration`. Sources: the packs' own names, GeoNames alternate names, Wikidata labels,
  aliases and official, native and short names, Natural Earth's `name_*` columns, CLDR territory
  and subdivision names (draft levels kept as `cldr~provisional`), and the national gazetteers
  (MLIT N03 and Japan Post romaji, MOLIT legal-dong codes, Taiwan MOI's romanization list), the
  last by name within the admin-1, as a last resort. Tags are canonicalised with CLDR's
  `languageAlias` and likely subtags (`tags.py`).
- **English** (`english/`, [docs/naming.md](../../docs/naming.md#english-fallback)): `nearby.py`
  links the features without an English name to Wikidata by one of their names and their place
  (QLever's `nearby` and `classes` page folders; guards: country, distance by group, settlement or
  park class, one item only), adding only the item's English (else Latin `mul`) label; `fallback.py`
  adds each remaining feature shown in a non-Latin script an `en` name of kind `transliteration`
  when the tables are written (a source romanisation, else `schemes/`: pypinyin, pinned in the
  `names` dependency group, and tables written here); `gap.py` measures what is left, by class and
  country, into placewise-data's `coverage/computed/<version>.json` (`python -m packbuild.coverage
  english PACK_DIR ... --names names-<version>.tsv.gz --candidates candidates.tsv.gz`), which every
  release's notes report.
- **Report** (`analysis.py`, `coverage.py`): placewise-data's `coverage/names/<data version>.json`:
  match rates, conflicts (pairs of sources disagreeing on a feature's primary name in a language,
  classified as case and punctuation, diacritics, qualifier, Han variant, script or different), how
  often each source agrees with the ranking, characterising terms, the share of features with a name
  in a local language and in English per country and group, the same shares weighted by population
  on GHS-POP (`packbuild.coverage`, keys `en`, `local`, `local-nonen`), and names-pack size
  estimates per continent and language. Local languages are placewise-data's language policy
  (`datasets/languages`: a first-level region's list where it has one, else the country's), or CLDR
  territoryInfo's official ones where the datasets folder lacks it.

## Linking names to features

Names from GeoNames and Wikidata reach a feature through its links: the GeoNames id or Wikidata item
it stores, or one found from its codes (`packbuild.localnames.links`). The national packs'
municipalities and localities mostly store neither: StatCan's subdivisions, CGNDB's places, India's
cities and neighbourhoods, and the Census Bureau's places. Such a feature takes the links of the one
world city or town (`world/cities`, `world-towns/towns`) that has its name, in the same country and
within 25 km (`qid<-name+near`). A world place that two features of one layer would take, such as a
parish and a village of one name, goes to neither. Without this step most places of the national
packs, which a lookup answers first, would have no name but their pack's own.

StatCan's and CGNDB's names state no language (`und`). In Canada such an official name is the
place's name in every language that has no form of its own: Montréal, Trois-Rivières and Saguenay in
French and in English, Toronto in both. The coverage and names reports count it so
(`packbuild.languages.ONE_NAME_COUNTRIES`). Where English has its own form, English shows that one
(Montreal, Quebec City), and French and the default show the official name; both are searchable.

A feature's region, which decides its local languages, is the first-level unit its point lies in.
Where that point finds no unit of the feature's country, the province or state its pack states
stands in. A box's centre can lie in a river, at sea or across a border, as Montréal's does. The
stated unit is not used everywhere, because the India pack states some former ISO codes (IN-OR for
IN-OD).

A Wikidata item a feature reaches through another source (GeoNames' link or P1566, an airport or
FIPS code, a place found by name) must name it: when none of the item's names, in any language,
resembles one of the feature's names from its other sources (equal, a word in common, one inside the
other, or nearly the same spelling), its names are dropped. GeoNames, for example, links dozens of
Philippine towns to government agencies. A feature that is the item (its own stored id) keeps them;
an item several features of a layer reach, with names of their own that differ, stays only with
those it names (the Leeward Islands lost the Windward Islands' item, Malabon Caloocan's). In the
same way CLDR's names of a subdivision code join a unit only if CLDR's English name is, or nearly
is, one of the unit's names from its other sources: Natural Earth codes Central Darfur SD-DE (East
Darfur's) and shifts some 30 Ugandan districts' codes by one, and CLDR calls UA-26 "Prykarpattia"
(35 units); those units keep Natural Earth's names. Natural Earth's pseudo-units that carry their
sovereign's ISO code (Clipperton Island, Baikonur, the Coral Sea Islands ...) are keyed by their own
id, so they keep Natural Earth's names and not the sovereign's (decision 0001 rule 2b). A Natural
Earth populated place a city or town reaches (through its GeoNames id, its Wikidata item or its name
nearby) gives its names only if its English name resembles one of the feature's names from its other
sources, as written or romanised by the English fallback's schemes (天水 is Tianshui): otherwise the
populated place is another, and none of its names are taken. Natural Earth gives Kirtipur
"Lalitpur", for example. A name GeoNames lists for the place itself counts as its own: Tongshan
keeps "Xuzhou", which GeoNames gives it as an alternate name.

The same holds for a linked item whose English label resembles none of the feature's display names
when, of three or more languages in which another source names the feature too, fewer than a quarter
agree (`packbuild.localnames.checks.other_labels`): GeoNames links Kolkata to its neighbourhood
Sealdah, Trento to the Roman Tridentum and Santos to its metropolitan region.

GeoNames' own Wikidata link (its `wkdt` name) is sometimes another item: Delhi's is Old Delhi,
Manchester's its city centre, Arlon's the Roman Orolaunum. Where Natural Earth links the same
GeoNames id to another item, Natural Earth's wins when all of these hold:

- its place is in the feature's country, within 10 km;
- its place is named as the feature, accents aside;
- its item is the feature's place too. The archived Wikidata labels carry no country (P17) or
  coordinates (P625), so the item is placed by the GeoNames places that name it (their `wkdt`
  name, or the item's GeoNames id, P1566): one of them must lie in the feature's country within
  10 km. Where no GeoNames place in `cities1000` locates the item, one of its labels in the
  feature's local languages must be a name GeoNames gives the feature in that language.

Natural Earth also gives some places a neighbour's GeoNames id (East Providence for Providence,
Prague, Oklahoma for Prague) or a neighbour's item (Busia, Uganda carries Busia, Kenya's, whose
GeoNames place is 2 km away across the border), and those checks keep GeoNames' link there. Where an
item has no archived labels to judge it by, GeoNames' link stands.

## Measuring names packs

`python -m packbuild.localnames units --search-from DIR` measures the names units from the names
tables of `python -m packbuild.localnames tables` (one per target pack, language and region). A unit
is too small to measure alone: written as a pack of its own, a few names pay for their sections'
framing and compress worse than among their language's other names, and its share of the search
index isn't written at all. So (`packbuild.localnames.ship.measure`):

1. **Each family is written once** as a names pack, with the search index over its names that
   `localnames packs --search-from` will write (`search/*`, keyed `nfkc1`,
   [docs/search.md](../../docs/search.md)), and its sections' stored and raw bytes are shared out
   among its units: the names sections by the raw bytes of each unit's entries (17 a name plus its
   UTF-8), the search sections by the raw index bytes its names give (24 an entry, plus 2 or 4 for
   its row in the published target when the measure is given it, `search/row`, plus the key; a key
   several languages give is shared among them, so a country named alike in 500 languages isn't
   charged 500 times).
2. **Thin families** (under `names.own`, which the planner pools) are written again, every thin
   family of a target in one pool, and shared out from it, each family's units at its own
   compression ratios (Thai compresses to a quarter of its raw bytes, a pool to a third).
3. **With `--plan`**, the units are measured again in the names packs a plan made from them, each
   pack written as planned. Planned again, every pack whose units stay together is planned at its
   written size. Only the boundary between a target's pools (`world-names-misc-1` and `-2`, the
   planner's `pool` bins) moves a little from one plan to the next; after three rounds,
   every pack is within 1.5% of its written size.
4. **The pools settle.** Names and worldview pools are binned **in key order** (language or view,
   unit id), not by size. Each new bin is filled to 98% of `pool` (`place.SLACK`), unless that
   would take another bin. `planner plan --previous PLAN` (the plan the units were measured
   against) keeps every pool of that plan whose members are all still there and measure at most
   110% of `pool` (`place.KEEP_OVER`), unless keeping them would take more packs than binning
   afresh; and a language that plan split stays split. A pool's measured size moves with its
   members, because a search key that several languages give is charged once among them: up to
   7% between rounds of the 2026.12 dry run. A language measured as parts (3.94 MB of French
   notable names) also came to less than the whole it would make (over the 4 MiB pool), so it
   went whole and split by turns. Once a plan repeats its pools they measure the same, and the
   next plan is the same. So a names or worldview pool can be up to 10% over `pool`.

A names pack's own bytes (header, directory, manifest: 5–27 KB, 11.5 KB on average) are no
unit's: the planner adds `NAMES_PACK_BYTES` (8 KiB) once per measured names pack.

## Language policy

placewise-data's `datasets/languages/` (CC BY 4.0) says which languages people in each country,
first-level region and disputed area use for place names, in order of local use: the list `local`
stands for in placewise's name resolution and the pack planner's split of local names from names
packs. `packbuild/languages/` loads it (`Policy`: the area's list under a view, else the admin-1's,
else the country's), checks it and prints its CLDR seed:

```
uv run python -m packbuild.languages check --world-pack ~/.placewise/packbuild/out/world-2026.11.1 --cldr
uv run python -m packbuild.languages seed      # CLDR territoryInfo's order beside every curated departure
```

The check fails, listing every problem, on a tag that isn't canonical BCP-47 (or Chinese without
its script, or one language in two forms with nothing telling them apart), a tag not declared in
`tags` or one declared and unused, an ISO 3166-1 country without an entry, an unknown source or one
without a URL or archived path, a subdivision id that isn't an admin-1 of that country in the world
pack, a disputed area or non-ISO unit of the world pack without an entry (or an entry for none), a
view the pack doesn't have, a holder that is neither a country nor an `ne:` unit with an entry;
with `--cldr`, a language or script CLDR's likelySubtags (the locked `cldr` download) doesn't know.
The seed reads CLDR's `territory_info` download (official and de facto official languages, most
spoken first). Tests: `tests/packbuild/test_languages.py`; the real dataset against the world pack
in `tests/e2e/test_e2e_languages.py`. Method and curation rules: placewise-data
`research/languages.md`.
