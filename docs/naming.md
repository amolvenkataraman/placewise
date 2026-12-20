# Naming: three names per point

One "city" field can't serve both "where in town" and "where in the world", so a lookup's
`Result` carries three names, and the label picks among them:

| Field | Meaning | Examples |
|---|---|---|
| `sublocality` | what a local would add | Mission District, Williamsburg, Rouge, Whitefield |
| `locality` | the municipality you are in, corrected for how people talk | Emeryville, Mississauga, Las Vegas (not Paradise) |
| `city` | what you'd tell someone far away | Toronto for Pickering, San Francisco for SFO |

Beside them: `admin2` (county, census division), `borough` (New York City), `postal` (ZIP Code
area, from the optional `usa-zip` pack; forward sortation area, PIN code area; elsewhere the
nearest postcode point of the optional `world-postal` pack, always `near`: `docs/postal.md`) and `regions`
(smallest first). `Result.sources` names
the layer and rule behind every field (`"usa/places:metro"`, `"can/csd:nearest"`).
`Place.type` says what sort of unit a region or admin2 is, so callers needn't read id prefixes:
a region is `"metro"` or `"micro"` (US core-based statistical areas), `"combined"` (US combined
statistical areas), `"cma"` or `"ca"` (Canadian census metropolitan areas and agglomerations) or
`"curated"` (GTA, Bay Area, Delhi NCR); an admin2 is the US county's legal description in lower
case (`"county"`, `"parish"`, `"borough"`, `"census area"` ...), the Canadian census division's
type (`"census division"`, `"regional municipality"`, `"county"`, `"regional district"` ...) or
`"district"` in India.

**Share-alike packs** (`<region>-sa`, OpenStreetMap under the ODbL; installed and read only when
the user opts in with `data.share_alike`) add `admin3`, the level below admin2 (China's counties,
India's tehsils), answered from any pack's `admin3` layer by the admin2 rule (`naming/admin2.rs`:
the de facto country's units only; in a disputed area only while the view reports the whole
holder; the first unit listed; on the coast the nearest within `SHORE_KM`). A `-sa` pack's
`admin2` unit (India's OpenStreetMap districts in `ind-sa`) replaces a country pack's admin2 where
one of its units contains the point; elsewhere the country pack's answer stands. A Result that
used any `-sa` pack names the licence in `sources["licence"]` (`"ODbL-1.0"`), and
`placewise.attribution.credits(results)` gives the credit lines to show with it. Without such a
pack, `admin3` is absent and nothing else changes.

## Names in local languages

Every `Place` has three name fields (#14):

| Field | Meaning | Tokyo, default settings | Tokyo, `languages=["en"]` |
|---|---|---|---|
| `name` | the resolved name: by default the name people there use | 東京都 | Tokyo |
| `name_en` | the English name, or None: best effort, and a Latin-script local name is not English | Tokyo | Tokyo |
| `names` | every name the open packs have: `Name(text, tag, kind, source)`, display names first | (東京都, ja, local, …), (Tokyo, en, local, …), ... | the same |

Names come from the packs' names tables ([pack-format.md](pack-format.md#names-tables)). A pack
without them (every schema-2 pack, and schema-3 packs converted without names) gives the stored
name as `name`, None as `name_en` and an empty `names`, so answers from it are what they were
before 0.3.0.

### Resolution order

The name of a place is the first display name found along one list of languages:

1. the caller's `languages=` (per query: `lookup`, `lookup_many`, `find`, `get`, the server's
   `languages` parameter, the CLI's `--languages`);
2. else the library or server setting `names.languages`, default `["local"]`;
3. `local`, wherever it appears in either list, stands for the place's local languages: the
   operator's per-region override (`names.regions`, for example `{"IN-TN": ["ta", "en"]}`),
   most specific region first (the ISO 3166-2 subdivision, then its country), else the region's
   local-use list from the language policy (placewise-data `datasets/languages`, carried in each
   pack's manifest), again subdivision first. `local` inside an operator override means the
   policy's list;
4. after the list, for a list that names Chinese in one script (`zh-Hant`, `zh-Hans-SG`), the name
   in the other script: a reader of Traditional Chinese gets Delhi as 德里, the `zh-Hans` name,
   not the Hindi one (`local` never does this: it keeps the policy's script);
5. then the local languages again (as if `local` ended every list), then
6. the stored name.

The settings in `placewise.toml`: `[names]` with `languages = ["local", "en"]` and
`regions = {"IN-TN" = ["ta", "en"]}`; in the environment, `PLACEWISE_NAMES_LANGUAGES=local,en` and
`PLACEWISE_NAMES_REGIONS="IN-TN=ta,en;IN-KA=kn,en"`. Tags are written canonically (`zh_hant_hk` is
`zh-Hant-HK`); a list in a query may also be comma-separated text.

A requested tag matches a display name of the same tag first, then of a more specific tag (`zh`
finds `zh-Hans`, `pt` finds `pt-MO`), then of a less specific one (`zh-Hant-HK` finds `zh-Hant`);
ties go to the table's order (location pack first, then names packs in opening order). `und`
names are never matched by a tag. A place's own region is the one the build gave the feature (the
country or subdivision it lies in, `names/region`).

The same resolution names the Places of a `Result` and its label: with default settings a point in
Tokyo (35.69, 139.70) is labelled "東京都, 日本", with `languages=["en"]` "Tokyo, Japan". It runs in
the Rust engine (`placewise_engine::names`); Python, the server and wasm pass the settings through.

### A point's languages

A lookup resolves the list once, at the point, and names every part of its answer in that order
(placewise-data decision 0068, proposed): `local` stands for the languages of the region of the
point's admin 1 (else of its country), and each Place (country, admin 1, city, locality, the
nearby places, the label's parts) takes the first display name along the point's list, the list's
English fallbacks and the point's local languages. A place with no name in any of them falls back
as before, along its own region's order, then to its stored name. So a label is in one language
where the names exist: Bengaluru is "ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, ಭಾರತ", not "ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, भारत" (India's
own first language is Hindi); Chennai's India is "இந்தியா", Lugano's Switzerland "Svizzera",
Brussels' Belgium "Belgique". A country is therefore named by where it is seen from, and a
`Result.country.name` agrees with its label. Lookups by area (`lookup_area`) do the same with the
area's uniform admin 1 or country.

Disputed ground is left out: where `Result.disputed` reports an entry (a disputed area, or an
admin 1 or country the worldview tables flag), each Place keeps its own region's languages, as
before. A claimant's admin 1 would otherwise rename places by its language: Stanley would be
"Puerto Argentino" under AR, and Crimea's places and Ukraine itself Russian ("Украина") under
every view. A contested name changes only by a decision (decision 0068 records this exception,
option 3 being the rule without it). `find`, `get` and `suggest`, which have no point, name each
place in its own region's languages, as do the tiles. An explicit list without `local`
(`languages=["en"]`) gives the same answer everywhere, as before.

### Policy cases

Measured over the 2026.12 dry-run packs (every pack built with names, share-alike packs left out),
the label at each point:

| Region | Local languages (policy) | Label by default | With `languages=["en"]` |
|---|---|---|---|
| CN | zh-Hans | 北京市, 中国 | Beijing, China |
| CN-XZ | bo, zh-Hans | ལྷ་ས།, བོད་རང་སྐྱོང་ལྗོངས།, རྒྱ་ནག | Lhasa, Tibet, China |
| HK | zh-Hant-HK, en | Victoria, 中西區, 香港 | Victoria, Central and Western District, Hong Kong |
| MO | zh-Hant-MO, pt | 澳門 | Macau, Macao |
| TW | zh-Hant-TW | 臺北, 臺北市, 台灣 | Taipei, Taipei City, Taiwan |
| BE-VAN / BE-WNA / BE-BRU | nl / fr / fr, nl | Antwerpen, België / Namur, Belgique / Bruxelles, Région de Bruxelles-Capitale, Belgique | Antwerp, Belgium / Namur, Belgium / Brussels, Belgium |
| CH-TI / CH-GR / CH-GE | it / de, rm, it / fr | Lugano, Canton Ticino, Svizzera / Chur, Kanton Graubünden, Schweiz / Genève, canton de Genève, Suisse | Lugano, Ticino / Chur, Graubünden / Geneva; Switzerland |
| CA-QC | fr | Montréal, Québec, Canada | Montreal, Quebec, Canada |
| IN-TN / IN-KA / IN-MH | ta, en / kn, en / mr, en | சென்னை, தமிழ்நாடு, இந்தியா / ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, ಭಾರತ / मुंबई, महाराष्ट्र, भारत | Chennai, Tamil Nadu / Bengaluru, Karnataka / Mumbai, Maharashtra; India |
| JP / KR / RU | ja / ko / ru | 東京都, 日本 / 서울특별시, 대한민국 / Москва, Россия | Tokyo, Japan / Seoul, South Korea / Moscow, Moscow Province, Russia |
| SA / EG / MA | ar | الرياض, منطقة الرياض, المملكة العربية السعودية / القاهرة, محافظة القاهرة, مصر / الدار البيضاء, جهة الدار البيضاء الكبرى, المغرب | Riyadh, Saudi Arabia / Cairo, Egypt / Casablanca, Grand Casablanca, Morocco |

Before 0.3.0 resolved the list at the point, each part took its own region's order, so a label
could mix scripts: "ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, भारत", "Lugano, Canton Ticino, Schweiz", "ལྷ་ས།,
བོད་རང་སྐྱོང་ལྗོངས།, 中国".

Where a source has no name in the local language the stored one stays. India's name in its own
region's order is Hindi, the first language of the policy's national list; seen from a state it is
the state's language where the tables have it.
`tests/e2e/test_e2e_local_names.py` holds the expected strings for each case, by default and with
explicit lists, and an operator override (`names.regions`); the exact strings depend on the
sources' data and are reviewed when a data release changes them.

### Where names come from

The build (`python -m packbuild.localnames`) gathers every candidate name of every feature from
archived, locked inputs only: GeoNames alternateNamesV2, Wikidata labels, aliases and P1448/P1705/
P1813, Natural Earth's `name_*` columns, Unicode CLDR territory and subdivision names, the
national gazetteers (Japan's MLIT N03 and Japan Post's romaji, Korea's legal-dong codes, Taiwan's
MOI romanisations) and each pack's own stored names. Per feature and language it picks the display
name by the proposed ranking (placewise-data `research/names-coverage.md`, pending approval):

1. a curated row of placewise-data `datasets/names` (`overrides.json`, `admin1.json`); a row whose
   call is contested cites its decision record, and plain fixes cite rule 2c of decision 0001;
2. a national gazetteer, for administrative units and settlements;
3. countries and admin-1: CLDR approved > Wikidata label > Natural Earth > GeoNames preferred >
   CLDR provisional, but in English Natural Earth's name before Wikidata's label (decision 0001
   rule 3: CLDR, else Natural Earth's `name_en`, as the world pack takes it: not where two units
   of a country share it, East and West Tobago's "Tobago", nor where it is the country's name);
   other places: the national packs' own names > Wikidata label > GeoNames > Natural Earth;
4. NGA GNS (registered, not archived: no names from it yet);
5. Wikidata's formal names (P1448) are aliases only, never display names;
6. a city's former English name by placewise-data's `datasets/names/aliases.json` ("Mysore",
   "Gurgaon", "Pondicherry") is never the one shown, whichever source still labels the city with
   it: it is searched, as kind `former`. A name that file suppresses ("Sealdah" for Kolkata) is
   dropped.

Names from GeoNames and Wikidata reach a feature through its links: the GeoNames id or Wikidata
item it stores, or one found from its codes (`packbuild.localnames.links`). The national packs'
municipalities and localities mostly store neither: StatCan's subdivisions, CGNDB's places, India's
cities and neighbourhoods, and the Census Bureau's places. Such a feature takes the links of the one
world city or town (`world/cities`, `world-towns/towns`) that has its name, in the same country and
within 25 km (`qid<-name+near`). A world place that two features of one layer would take, such as
a parish and a village of one name, goes to neither. Without this step, the place a lookup answers
had no names but its pack's own: Montréal (`statcan:2466023`) had no English name, and Lucknow and
Bengaluru (India's cities layer) had no Hindi or Kannada name, although `world/cities` has all
three. Over 2026.11.1 the step links 18,511 features. In the names tables, 2,191 of StatCan's and
CGNDB's features gain an English name and 2,011 a French one. 207 Census places gain a local name
(among them Puerto Rico's Spanish names), and 253 of India's cities and neighbourhoods gain theirs.
No display name that a feature had before changes. Weighted by population, StatCan's subdivisions
(admin 3) now name 72.0% of Canadians in a local language and 71.8% in English, up from 0%. The
world's locality shares stay at 79.8% and 74.7%: they count a cell when any locality layer
covering it has a name, so `world/cities` already counted Lucknow and Bengaluru.

A link can be wrong: GeoNames links Kolkata to its neighbourhood Sealdah, Trento to the Roman
Tridentum and Santos to its metropolitan region. A feature drops the Wikidata names of a linked item
when the item's English label resembles none of the feature's display names, and, of three or more languages in
which another source names the feature too, fewer than a quarter agree
(`packbuild.localnames.checks.other_labels`).

StatCan's and CGNDB's names state no language (`und`). In Canada such an official name is the place's
name in every language that has no form of its own: Montréal, Trois-Rivières and Saguenay in French
and in English, Toronto in both. The coverage and names reports count it so
(`packbuild.languages.ONE_NAME_COUNTRIES`, #33). Where English has its own form, English shows that
one (Montreal, Quebec City), and French and the default show the official name; both are searchable.

A feature's region, which decides its local languages, is the first-level unit its point lies in.
Where that point finds no unit of the feature's country, the province or state its pack states
stands in. A box's centre can lie in a river, at sea or across a border: Montréal's subdivision
had Canada's order (English first) instead of Quebec's, so once it had an English name, that was
its local name. 755 features of 2026.11.1 change region, mostly Quebec's and New Brunswick's
coastal places. The stated unit is not used everywhere, because the India pack states some former
ISO codes (IN-OR for IN-OD).

A Wikidata item a feature reaches through another source (GeoNames' link or P1566, an airport or
FIPS code, a place found by name) must name it: when none of the item's names, in any language,
resembles one of the feature's names from its other sources (equal, a word in common, one inside the
other, or nearly the same spelling), its names are dropped. The check drops 219 features' items in
the 2026.12 build: GeoNames links Blagoveshchensk (Bashkortostan) to Nizhnekamsk, Raška to a hamlet,
dozens of Philippine towns to government agencies ("Board of Investments" for Japitan), Hunucmá to a
person. A feature that is the item (its own stored id) keeps them; an item several features of a
layer reach, with names of their own that differ, stays only with those it names (the Leeward
Islands lost the Windward Islands' item, Malabon Caloocan's). In the same way CLDR's names of a
subdivision code join a unit only if CLDR's English name is, or nearly is, one of the unit's names
from its other sources: Natural Earth codes Central Darfur SD-DE (East Darfur's) and shifts some 30
Ugandan districts' codes by one, and CLDR calls UA-26 "Prykarpattia" (35 units); those units keep
Natural Earth's names. Natural Earth's pseudo-units that carry their sovereign's ISO code
(Clipperton Island, Baikonur, the Coral Sea Islands ...) are keyed by their own id, so they keep
Natural Earth's names and not the sovereign's (decision 0001 rule 2b). A Natural Earth populated
place a city or town reaches (through its GeoNames id, its Wikidata item or its name nearby) gives
its names only if its English name resembles one of the feature's names from its other sources, as
written or romanised by the English fallback's schemes (天水 is Tianshui): otherwise the populated
place is another, and none of its names are taken. In the 2026.12 build that is 31 places (50
features with their world-towns outlines; `matches.json`, `other_places_ne`): Natural Earth gives
Gorna Oryahovitsa "Veliko Tarnovo", Kirtipur "Lalitpur", Ha'il "Saudi Arabia", Al Mansurah
"sharkia", Coquimbo "Atlético Morelia", Kuta "Denpasar". A name GeoNames lists for the place itself
counts as its own: Tongshan keeps "Xuzhou", which GeoNames gives it as an alternate name.
deviations.md, "English names in 0.3.0", lists what these change.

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
GeoNames place is 2 km away across the border), and those checks keep GeoNames' link there. Of
the 373 world features where the two disagree, 14 change. Delhi's local name is दिल्ली again, not
पुरानी दिल्ली, for `world/cities` and India's city alike; Busia keeps its own item and names. The
other 359 keep GeoNames' link, most because Natural Earth's items have no archived labels (a new
Wikidata fetch, locked in `sources.lock.json`, would let them be judged).

English display names of countries are CLDR `en`'s default, with " & " as " and " and a leading
"St. " as "Saint " (decision 0001), unless an override replaces them. Excluded aliases
(decision 0054: characterising epithets such as "Red China") are dropped, as is any alias matching
the characterising-terms pattern; every other name is kept as an alias and searched.

A location pack keeps the feature's local languages and English; every other language goes to a
names pack (`<target>-names-<language>[-<scope>]`) that `require`s its location pack. The planner
(`python -m packbuild.planner`) groups names packs under the release asset budget from the
measured sizes, and the resolver (`placewise data plan --languages ...`) adds the names packs for
the languages and regions asked for.

### Curated names

Overrides and exclusions live in placewise-data `datasets/names/overrides.json` (each row with the
rule of decision 0001 it applies, its rationale and its decision) and contested calls in the
decision register (`decisions/*.pkl`). The build records each cited decision's status in the
pack's manifest (`names.decisions`). Every decision is still `proposed`: packs built with them are
local builds, and the release tooling refuses to publish a pack citing an unapproved decision.

### Searching every name

Forward search finds a place by any of its names in the open packs, in every script. Keys are made
with the multilingual key form (`docs/search.md`, "Keys"): NFKC, full case folding (which folds
full-width Latin too), and Han variant folding (Traditional and Simplified, and Japanese shinjitai
forms, folded to one form) for matching only; the name shown is never changed.

### English fallback

A place with no English name (no `en` or `en-*` display name) and shown in a script other than
Latin gets one **English fallback**: a name tagged `en` of kind `transliteration`, which is never a
display name, never `name_en` and never a label's English. It answers a request for English only
when no language of the caller's list has a display name, before the local languages again:
Sansha (CN) is "三沙市" by default and "Sansha" with `languages=["en"]`, and "三沙市" with
`languages=["en", "zh-Hans"]`. `Place.names` lists it with its kind and source, so it can always
be told from a real English name. A place shown in Latin script (a Brazilian village, a French
commune) has no fallback: its own name answers.

The fallback is, first found (placewise-data decisions 0056-0065, proposed):

1. the place's source romanisation: its GeoNames main name when that is in Latin script (mostly
   the BGN/PCGN or national system), GeoNames' pinyin, a national romanisation (Japan Post's
   romaji, Taiwan MOI's list); source kept (`pack:world`, `geonames`, `japanpost-ken-all-rome` ...);
2. the build's romanisation by the region's scheme, source `romanized:<scheme>`: Hanyu Pinyin in
   China (`hanyu-pinyin`, generic apart: "Sansha Shi") and Taiwan (`hanyu-pinyin-tw`, generic in
   English: "Xinying District"); Cyrillic by the name's language (Russian `bgn-pcgn-ru`, Ukrainian
   `ua-national-2010` first of all, Bulgarian `bg-streamlined`, Serbian `sr-latin`, Macedonian
   `mk-ungegn-1977`); Korean in South Korea (`rr-2000`); kana-only Japanese (`ja-romaji-2025`).
   Arabic script, Thai, Hebrew, Greek, Indic scripts, Japanese with kanji, Korean in North Korea
   and Chinese in Hong Kong and Macao have no computed scheme: the source's romanisation or none.

Which scheme a region takes is a contested call: each is a proposed record in placewise-data's
register, and the build cites them in the names tables' decisions like any other. Before the
fallback, the names build links more places to Wikidata by name and place
(`packbuild.localnames.english.nearby`: the item carrying one of the place's names, in its country,
within 10 km for a city, of a settlement or administrative class, and the only such item), so a
real English name is found where one exists. Every data release reports the remaining gap
(placewise-data `coverage/computed/<version>.json`, `english_names`): features and their people
with an English name, a source romanisation, the build's romanisation, a Latin-script name only,
or nothing.

## How each name was found

`Result.matches` says, for every place field (`country`, `admin1`, `admin2`, `city`, `locality`,
`sublocality`, `borough`, `postal`), how its place relates to the point, so an app needn't parse
`sources`:

| `Match.relation` | Meaning | `distance_km` | Rules (`sources`) |
|---|---|---|---|
| `within` | the place's outline holds the point | 0.0 | `polygon`, `state`, `name`, `worldview` |
| `near` | a fallback chosen by distance or score: the nearest well-known town, a metro's principal city, a postal city, a GeoNames or CGNDB place standing for a rural subdivision, the polygon beside a shore gap | great-circle km to the place's point; to its bounding box where it has none or was taken across a shore gap (within the 1 km margin that is the distance to the polygon) | `score`, `metro`, `postal`, `inside`, `nearest` ... |
| `offshore` | a country or state whose territorial sea (12 nmi) holds the point | km to its box | `offshore` |

`distance_km` is None where it can't be known (a box holding the point but not the outline).
`r.city_within`, `r.locality_within` and `r.city_km` are shortcuts: at the CN Tower the city is
Toronto, `within`, 0 km; on the Alberta prairie it is the nearest town, `near`, tens of km away.
`r.certain` is True when the country and admin1 both hold the point (neither `offshore` nor a
`near` fallback); forward search's `Entity.context_certain` also flags points near a coarse border
(`docs/search.md`, "How sure the context is").
A field an override rule filled with another place has no match; a renamed place keeps its own.
The card (`print(r)`) adds "· 21 km away, not inside" to such lines.

## Borders and islands

The country comes from Natural Earth's 1:10m polygons, which are drawn to about a kilometre: its
Canada takes in downtown Niagara Falls, New York, its Bangladesh the Petrapole checkpoint, and it
has no Treasure Island in San Francisco Bay. Where a country pack is open, its first-level units
decide instead (the compiled engine's `borders.rs`, crates/placewise-engine):

- a point inside a US state (Census cartographic boundary, 1:500k), a Canadian province (StatCan
  cartographic boundary) or an Indian state (the India pack's) that belongs to another country than
  Natural Earth's takes that country, with `sources["country"]` the unit layer's
  (`"usa/states:polygon"`) and `matches["country"]` `within`; admin1 and the lower levels follow
  from that country's pack as anywhere else;
- the US and Canadian units are clipped to the shoreline, so a point inside one where Natural Earth
  has no country (an island it leaves out) is on land: the country is the unit's, and the sea
  around it is `near`, not "On San Francisco Bay". India's states, unions of PIN-code areas that
  take in lagoons, only correct land borders;
- where Natural Earth's own country's pack also holds the point (two packs' borders overlapping
  by metres), or the point is less than 50 m inside the unit (within the unit's own
  generalisation: the brink of the Horseshoe Falls), Natural Earth's answer stands; where two other
  packs both hold it, the unit the point lies deeper inside wins;
- disputed areas are left exactly as before (`docs/worldviews.md`): no correction inside a
  worldviews area, and none from units only India's view gives India (`india_view_only`).

## Regions

`regions` lists every region containing the point, smallest first by area: the pack's curated
`regions` layer (Greater Toronto Area, San Francisco Bay Area, Delhi NCR; they may overlap) and
the statistical metro areas beside them (US CBSA and CSA, Canada's CMA or CA), which name every
metro, curated or not. Fort Erie: St. Catharines - Niagara (CMA), Greater Golden Horseshoe.
Pearson: Toronto (CMA), Greater Toronto Area, GTHA, Greater Golden Horseshoe. The roll-up rules
below always read the CBSA and CMA, whichever region comes first.

The rules live in `crates/placewise-engine`, `naming/` (one module per country, pure rules in `rules.rs`) and
their thresholds in `placewise.constants.naming`. They are starting points, tuned against the
public places in `tests/e2e/test_e2e_golden.py` and `tests/e2e/test_e2e_naming.py`.

## Where the rules apply

A country pack names a point only when the world pack places the point in that country (after
the worldview order, `docs/worldviews.md`) and its admin1 isn't coded for another country; everywhere else, and with no
country pack installed, the answer is the world one: `locality` and `city` are both the GeoNames
city score (`crates/placewise-engine`, `cities.rs`), with no sublocality. So a US county that spills across
the Niagara River never names a point on the Canadian side.

**Town and city outlines** (the optional `world-towns` pack, `crates/placewise-engine`, `naming/towns.rs`).
Outside the US, Canada and India (whose packs win, and which the pack leaves out), a point inside
one of its GHS-SMOD outlines (an urban centre or a town, cut at the borders, named after the most
populous GeoNames place inside: packbuild/README.md, "World-towns pack") in the outline's own
country (as the worldview reports it) takes its names from it:

- `locality`: the city score's place when that place is in the same outline (Puteaux, inside
  Paris' outline), else the outline's place (a village whose own outline the score passed over
  for the bigger town nearby);
- `city`: the outline's place, unless the locality doesn't roll up into it (`rolls_up`, the
  roll-up rule of the country packs: 100,000+ people, or not ten times smaller), so Yokohama
  stays Yokohama inside the Tokyo-Yokohama outline.

A field the outline names comes from `world-towns/towns:polygon` (`matches`: within); the others
keep the score's. Outside the outlines, and without the pack, the answer is the city score's.

Census and StatCan shapes are clipped to the shoreline. A point within `SHORE_KM` (1 km) of a
shape but in none (a pier, Horseshoe Falls) takes the nearest one, with rule `nearest`.

## United States (Census Bureau pack)

- **admin1**: the county's state (`usa/counties:state`), finer than Natural Earth's line.
- **locality**: the census place (incorporated place or CDP) containing the point, corrected
  inside a metropolitan area by the **postal city**: the city USPS addresses the point's ZIP Code
  to (the ZCTA's `postal_city`, matched to a census place as `postal_place`; see the US pack;
  the usa pack's `postal_cities` carries it, so this works without `usa-zip`), used only when that place's boundary is within `POSTAL_CITY_KM` (20 km) of the point.
  - An incorporated place is always itself (Emeryville stays Emeryville, Brooklyn's ZIP Codes
    don't make New York "Brooklyn").
  - A CDP takes its postal city when that is an incorporated place: the Strip and Harry Reid
    Airport (Paradise), South Point (Enterprise) and Dadeland (Kendall) are Las Vegas, Las Vegas
    and Miami. The CDP becomes the sublocality.
  - Unless the CDP's name extends the postal city's name (`rules.extends`): East Los Angeles
    (ZIP Code city Los Angeles) stays East Los Angeles, with Los Angeles as its city. Its name
    already says where it is, and it is a place people name.
  - A postal city that is another CDP replaces only a CDP of fewer than `CDP_KEEP_POPULATION`
    (5,000) people (the design's "CDP of 5,000+ people stays"): The Woodlands (121,000, addressed
    Spring) and Tysons (addressed McLean) stay. Arlington VA, Bethesda, Columbia MD, Reston and
    Stanford are their own postal cities and stay.
  - Unincorporated land (no census place) takes its postal city: SFO is San Francisco (94128),
    MSP is Minneapolis, Mount Rushmore Keystone, the Kennedy Space Center visitor complex Merritt
    Island. With no postal city (no ZCTA, a name that is no census place such as Universal City,
    or outside a metro) it has no locality.
  - Outside metropolitan areas (micropolitan areas and rural counties) the census place stands:
    a ZIP Code there names a post office that can be a town 30 km away.
- **city**: the locality; for a CDP that keeps its name, its incorporated postal city (East Los
  Angeles -> Los Angeles). With no locality, the metro's largest principal city in the point's
  state (OMB delineation list 2, `cbsa.principal_cities`) when its boundary is within
  `METRO_CITY_KM` (25 km; Universal Studios Hollywood -> Los Angeles), else the GeoNames score. An
  incorporated place is always its own city (Emeryville stays Emeryville; the design page's
  "metro principal city" roll-up for small incorporated cities is not applied).
- **sublocality**: the nearest GeoNames place within `SUBLOCALITY_KM` (2 km) whose point lies in
  the same census place and isn't named like the locality, city or borough.
- **borough**: New York City's five counties (Kings -> Brooklyn). **admin2**: the county.
  **postal**: the ZCTA. **regions**: curated, CBSA and CSA (see Regions).

## Canada (StatCan pack)

- **admin1**: the census subdivision's province (`can/csd:state`).
- **locality**: the census subdivision (CSD), so amalgamated cities come out whole (Rouge Park
  and Scarborough are in Toronto; Pearson is in Mississauga). Rural CSDs (townships, rural
  municipalities, parishes: `CSD_RURAL`) and unorganised ones (improvement districts, unorganised
  territory: `CSD_UNORGANIZED`) are named by the nearest CGNDB settlement inside them within
  `CGNDB_LOCALITY_KM` (4 km; hamlets, communities, villages: `CGNDB_LOCALITY_TERMS`), which names
  Lake Louise (Improvement District No. 9), else by
  the nearest GeoNames place inside them within `RURAL_PLACE_KM` (8 km); failing both, a rural
  CSD is named itself and an unorganised one not at all. A CGNDB place has no population, so it is
  its own city.
- **city**: the locality when it has `CITY_KEEP_POPULATION` (100k) people or is named in its CMA
  (Kitchener, Cambridge, Waterloo); otherwise the CMA's first city in the same province when that
  one is `CITY_ROLL_UP_RATIO` (10) times bigger: Pickering (99k) -> Toronto, Fort Erie stays (St.
  Catharines is only 4x bigger). A CMA split by a provincial border (Ottawa - Gatineau) has one
  feature per province, and each part's first city is the first one named in that province.
- **sublocality**: where the locality is the CSD itself, a CGNDB neighbourhood or community
  inside it (`CGNDB_SUBLOCALITY_TERMS`: urban communities, neighbourhoods, communities, boroughs,
  former villages), not named like the locality or city: each reaches `CGNDB_SUBLOCALITY_KM` from
  its point by its map scale (4 km for names shown from 1:700,000, such as Scarborough, Kanata,
  Etobicoke; 2.5 km from 1:250,000; 1.5 km for a street's few blocks: Malton, Port Credit,
  Yorkville), and the point takes the one it is deepest inside (distance over reach). Failing
  that, the nearest GeoNames place as in the US (Rouge). **admin2**: the census division (from
  the CSDUID). **postal**: the FSA. **regions**: curated, and the CMA or CA.

## India (India pack)

The India pack's `states` and `districts` are unions of PIN code areas as the India Post directory
files them (packbuild/README.md, India pack). Packs up to 2026.11.1 keyed them, and their `cities`
and `neighbourhoods`, to the Local Government Directory (LGD), whose licence placewise no longer
accepts; the rules below still use `cities` and `neighbourhoods` where a pack has them. A pack built
before the states falls back to the PIN areas alone.

- **admin1**: the `states` feature's state (`ind/states:polygon`; ISO 3166-2:IN after 2023, mapped
  to the world pack's older codes such as IN-OR for Odisha). Gurugram is in Haryana even where
  Natural Earth's coarse line says Delhi, and the city score, which halves cities of another
  admin1, then picks Gurugram. Without `states`: the PIN area's state (`ind/pincodes:state`).
- **admin2**: the district, with the name in use (Gurugram, Mysuru, Chhatrapati Sambhajinagar);
  India Post's directory still files 56 newer districts (Andhra Pradesh's of 2022, Ladakh's of
  2024) under the ones they came from.
- **locality** and **city**: the world rules' GeoNames score (packs since 2026.12 have no
  `cities`). In packs that have it, the `cities` feature, an urban local body drawn as its PIN
  areas (Bengaluru as the former BBMP area, Delhi's reunified corporation, New Delhi's NDMC, Navi
  Mumbai); a point in no city polygon takes the GeoNames score.
- **sublocality**: in packs that have them, the nearest `neighbourhoods` point of the point's city
  within 1.5 km, one of its own PIN area first (a post office's name: "Koramangala S.O" -> Koramangala; institutions such
  as courts and colleges are left out); else the PIN area's post office name before its type word
  ("Whitefield S.O" -> Whitefield, "Gandhi Bazar SO Amritsar" -> Gandhi Bazar), unless it is the
  city's own name.
- **postal**: the PIN code area.
- **India Post office names.** India Post names each PIN area and office for the office with its
  type after it, spelled many ways: "Koramangala S.O", "Kotuvalli SO", "Chinchvan B. O.",
  "Hetimpur S O", "Swaraj Dweep SO.", "Vidyanagar S.O(Ballari)", "Kalimpong MDG", "Mavdi NDTSO",
  "Goalpara Head Post Office". Wherever placewise names a place of the PIN areas or the post offices
  (a lookup's sublocality, a search result and its alternates, the search index), it uses one rule,
  `office_area_name` (Python `placewise.engine.naming.rules`, Rust `naming::rules`): drop
  bracketed words (a district, "(Khorda)", or the office reported to, "Mahua (Ambah So)B.O"), then
  keep the words before the first type after the first word. Types are
  `placewise.constants.naming.OFFICE_SUFFIXES`, compared in upper case with dots removed: sub,
  branch, head and general post office (SO, BO, HO, PO, GPO, HPO), the north-east's Mukhya Dak Ghar
  (MDG), mail delivery offices (MDO), departmental and non-delivery (town) offices (DSO, NDSO, NDBO,
  NDTSO, ND TSO), EBO, the forms with the letters apart ("S O") and the spelled-out ones ("Sub Post
  Office"). Words after the type (the town an office reports to, "Gandhi Bazar SO Amritsar") go;
  a name that is only a type stays as it is. A search result keeps the office's own name as an
  alias, and its id keeps it too (`indiapost:560034:Koramangala S.O`). The block or sector words
  before the type stay: "Koramangala VI Bk S.O" is the neighbourhood Koramangala VI Bk.
- Features flagged `india_view_only` (PIN areas and units on ground only India's view puts in
  India) answer only when the IN worldview decided the country (docs/worldviews.md).

## Airports

`Result.airport` is the airport the point is at or near, from OurAirports (large and medium
airports, and small ones with scheduled service), with its distance and bearing. Without airport
footprints, two rules stand in for "the airport here" (constants in `placewise.constants.lookup`):

1. **At.** The point is `at` an airport within a radius that follows the airport's OurAirports
   size: 2.5 km of a large airport's reference point, 1 km of a medium one's, 0.5 km of a small
   one's. Any airport counts, with or without scheduled service (a point on Begumpet's apron is at
   BPM). The 1 km keeps the downtown blocks beside a city airport out: Toronto's Harbourfront is
   1.6 km from Billy Bishop (YTZ), near it, not at it.
2. **Near.** Otherwise it is the airport you would fly from: among airports with scheduled service
   (`near.airport_scheduled = true`) in reach (`near.airport_large`, 40 km, for large airports;
   `near.airport`, 10 km, for the others), the smallest distance times a size weight (large 1,
   medium 3, small 6). A large airport wins unless a smaller one is three times nearer: from
   Hyderabad's centre HYD (22 km), not Begumpet (no scheduled service); from Hillsdale in San Mateo
   SFO (11 km), not San Carlos (5 km); from the CN Tower Billy Bishop (1.8 km), not Pearson
   (23 km). Belmont, 2.3 km from San Carlos, gets San Carlos.

`near.airport_scheduled = false` lets any airport be near; `near.airport = 0` leaves only large
airports. An override `tune` rule for the kind `airport` with `near_km` sets every airport's reach.
Packs built without OurAirports' `type` read every airport as medium, without `scheduled` as
served. Airport outlines (OSM aeroway areas, or boxes from runway ends) would replace the radius;
they are a future data item.

## Time zones

`Result.tz` is the IANA zone of the point: on land and within the territorial sea (12 nmi), from
the zones the packs give their admin units (`crates/placewise-engine`, `timezones.rs`), else the nearest
city's. Farther out at sea it is the nautical zone of the longitude, 15-degree bands centred on
multiples of 15 degrees (UTC-10 from 157.5 W to 142.5 W), named as tzdb's fixed zones with their
inverted sign (`Etc/GMT+10` for UTC-10, `Etc/GMT` for UTC), and `sources["tz"]` is
`"nautical:longitude"` so a caller can tell it from a land zone. Ships and aircraft keep other
times in practice; this is the zone a local date at sea is usually computed in.

## Batches

`lookup_many` takes any number of points. Exactly repeated points are looked up once; the
distinct ones run through the steps in passes of at most 10,000 points with `near` (50,000
without), so the per-point working arrays stay bounded however big the batch
(`crates/placewise`, `points.rs`). Measured with all 14 packs on
points near cities, after the indexes were built: a 100,000-point batch with `near` peaked 1.1 GB
above its starting memory in one pass and 0.16 GB (the Results themselves) in passes, and ran
faster (2,950 points/s instead of 1,900). What remains is the indexes the parks, water, notable
and postal packs build on first use, per region a batch touches (about 1.5 GB for all of them),
which no batch size changes; `near=False` skips most of them.

## Labels

`label.style = "locality"` (the default) gives "<locality>, <admin1>, <country>", falling back to
the city ("San Francisco, California, United States" at SFO); `"city"` leads with the city.
Consecutive repeats drop ("New York, United States"), and so does an admin 1 named as the country is
in English: one that is the whole country (Antarctica's) may have no name in the label's language
where the country has ("南极洲", not "Antarctica, 南极洲"). `label.template` can use `{sublocality}`,
`{locality}`, `{city}`, `{borough}`, `{admin2}`, `{admin3}`, `{postal}`, `{region}`, `{admin1}`, `{country}`,
`{within}`, `{airport}` and `{water}`; `{{` and `}}` write braces, and a name no field has
writes nothing. Only these placeholders: Python's format conversions, specs, attributes and
indexes (`{city!r}`, `{city:>20}`, `{city.upper}`, `{region[0]}`) are refused when the settings
are made (the compiled engine composes the label).

Rules on top of that, in order:

1. **Parks.** Inside a national or state-level park (tier 1 or 2, docs/parks.md) the park says more
   than the state and country, so the label is "<locality>, <park>" ("Yosemite Valley, Yosemite
   National Park", "Lake Louise, Banff National Park"). Without a locality the city leads only
   when its point lies in the park's box (the GeoNames place "Yosemite Valley"), else the park
   stands alone ("Yosemite National Park" in the backcountry): a city found 30 km away would name
   a town outside the park. With `label.style = "city"` the city leads instead. The park is the
   most significant one the point is in (`within[0]`). National forests and grasslands don't
   count: their administrative boundaries take in whole towns (South Lake Tahoe lies in the Lake
   Tahoe Basin Management Unit). Turn the rule off with `label.parks = false`; a template ignores it.
2. **Water.** On a sea or lake the label names the water ("On Lake Tahoe"; "Over Lake Ontario" given an altitude,
   docs/water.md), park or not.
3. **Offshore.** Far from land: "Offshore, 15 km S of Toronto". Country names are the ISO short names ("United States"); Natural
Earth's longer form stays in `country.aliases`.

## Known gaps

- Outside the US, Canada and India the admin1 is Natural Earth's unit. Its level isn't always
  ISO 3166-2's first level: France's departments (Seine-et-Marne) and Italy's provinces (Milan)
  stand where the regions (Île-de-France, Lombardy) are the first level, and the UK and Ireland
  have counties. World packs built after 2026.11.1 carry each unit's `region` and `region_code`
  (Natural Earth's; for France and Italy the ISO region, FR-IDF, IT-25), so a later placewise can
  answer the region as admin1 with the department as admin2. Those packs also take Natural
  Earth's English names (North Holland, North Rhine-Westphalia, Basra) with a curated list of
  corrections (placewise-data `datasets/names/admin1.json`), keeping the local name
  (`name_local`) for search; the 2026.11.1 pack has the local names, and Natural Earth's typo
  "Seien-et-Marne".
- **The words of a label are English** in every language: "On ...", "Over ...", "Offshore, 15 km S of
  ...", "15 km NW of ..." and the compass points. Only the places' names follow `languages`
  ("On the Sea of Japan (East Sea), 330 km NW of 日本"). An application that needs the phrase in
  another language builds it from `Result.water` and `Result.near`, not from the label.
- A label repeats a place that two levels name differently: "Macau, Macao" (the city by its sources'
  English name, the territory as decision 0006 has it), "Taipei, Taipei City, Taiwan" (the city and
  the special municipality) and "Hong Kong, Central and Western District, Hong Kong". Repeats drop
  only by equal names: "City" or "Province" can't be dropped by rule (Jilin City is not Jilin).
- "London, Westminster, United Kingdom": the UK's admin 1 is the borough or county (the first
  point), so a London label names the borough and not England.
- US postal cities are ZIP Code Business Patterns' and GeoNames' names, not USPS's own file
  (copyrighted and sold per copy), and a ZCTA is only an approximation of a ZIP Code. A postal
  name that is no census place (Universal City, Yosemite National Park, Brooklyn) is never a
  locality. Hawaii's census name "Urban Honolulu" is used as is.
- The East Los Angeles rule is a judgement: CDPs people name in their own right but whose names
  don't extend the postal city (Kendall, White Center) take it (Miami, Seattle) and keep the CDP
  as their sublocality.
- New England towns and other county subdivisions are not in the pack yet: a point in a town with
  no census place has no locality.
- No urban-area test for roll-ups: a whole CMA counts, so a rural CSD at a CMA's edge can roll up.
- India's cities are postal approximations: a big fringe PIN area of a city stays out of it, and
  a satellite city keeps its own name as the city (Salt Lake answers Bidhannagar, not Kolkata).
- Parks, water and notable places are not named yet. India has curated regions only (no
  statistical metro areas).
