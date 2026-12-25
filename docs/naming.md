# Naming: three names per point

One "city" field can't serve both "where in town" and "where in the world", so a lookup's
`Result` carries three names, and the label picks among them:

| Field | Meaning | Examples |
|---|---|---|
| `sublocality` | what a local would add | Mission District, Williamsburg, Rouge, Whitefield |
| `locality` | the municipality you are in, corrected for how people talk | Emeryville, Mississauga, Las Vegas (not Paradise) |
| `city` | what you'd tell someone far away | Toronto for Pickering, San Francisco for SFO |

Beside them: `admin2` (county, census division), `borough` (New York City), `postal` (ZIP Code area,
from the optional `usa-zip` pack; forward sortation area, PIN code area; elsewhere a drawn postcode
area where a pack has one, else the nearest postcode point of the optional `world-postal` pack,
always `near`: `docs/postal.md`) and `regions`
(smallest first). `Result.sources` names the layer and rule behind every field
(`"usa/places:metro"`, `"can/csd:nearest"`). `Place.type` says what sort of unit a region or admin2
is, so callers needn't read id prefixes: a region is `"metro"` or `"micro"` (US core-based
statistical areas), `"combined"` (US combined statistical areas), `"cma"` or `"ca"` (Canadian census
metropolitan areas and agglomerations), `"curated"` (GTA, Bay Area, Delhi NCR), elsewhere the kind its
publisher gives it (`"métropole"`, `"zona metropolitana"`) or `"functional urban area"` for a modelled
metro area; an admin2 is the
US county's legal description in lower case (`"county"`, `"parish"`, `"borough"`, `"census area"`
...), the Canadian census division's type (`"census division"`, `"regional municipality"`,
`"county"`, `"regional district"` ...) or `"district"` in India.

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

Every `Place` has three name fields:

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
   in the other script: a reader of Traditional Chinese gets Delhi as 德里, the `zh-Hans` name, not
   the Hindi one (`local` never does this: it keeps the policy's script);
5. then the local languages again (as if `local` ended every list), then
6. the stored name.

The settings in `placewise.toml`: `[names]` with `languages = ["local", "en"]` and `regions =
{"IN-TN" = ["ta", "en"]}`; in the environment, `PLACEWISE_NAMES_LANGUAGES=local,en` and
`PLACEWISE_NAMES_REGIONS="IN-TN=ta,en;IN-KA=kn,en"`. Tags are written canonically (`zh_hant_hk` is
`zh-Hant-HK`); a list in a query may also be comma-separated text.

A requested tag matches a display name of the same tag first, then of a more specific tag (`zh`
finds `zh-Hans`, `pt` finds `pt-MO`), then of a less specific one (`zh-Hant-HK` finds `zh-Hant`);
ties go to the table's order (location pack first, then names packs in opening order). `und`
names are never matched by a tag. A place's own region is the one the build gave the feature (the
country or subdivision it lies in, `names/region`).

The same resolution names the Places of a `Result` and its label: with default settings a point in
Tokyo (35.69, 139.70) is labelled "日本東京都", with `languages=["en"]` "Tokyo, Japan". It runs in
the Rust engine (`placewise_engine::names`); Python, the server and wasm pass the settings through.

### A point's languages

A lookup resolves the list once, at the point, and names every part of its answer in that order
(placewise-data decision 0068): `local` stands for the languages of the region of the
point's admin 1 (else of its country), and each Place (country, admin 1, city, locality, the nearby
places, the label's parts) takes the first display name along the point's list, the list's English
fallbacks and the point's local languages. A place with no name in any of them falls back
along its own region's order, then to its stored name. So a label is in one language where the names
exist: Bengaluru is "ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, ಭಾರತ", not "ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, भारत" (India's own first
language is Hindi); Chennai's India is "இந்தியா", Lugano's Switzerland "Svizzera", Brussels' Belgium
"Belgique". A country is therefore named by where it is seen from, and a `Result.country.name`
agrees with its label. Lookups by area (`lookup_area`) do the same with the area's uniform admin 1
or country.

Disputed ground is left out: where `Result.disputed` reports an entry (a disputed area, or an admin
1 or country the worldview tables flag), each Place keeps its own region's languages. A claimant's
admin 1 would otherwise rename places by its language: Stanley would be "Puerto Argentino" under AR,
and Crimea's places and Ukraine itself Russian ("Украина") under every view. `find`, `get` and
`suggest`, which have no point, name each place in its own region's languages, as do the tiles. An
explicit list without `local` (`languages=["en"]`) gives the same answer everywhere.

### Policy cases

The label at one point of each region, over data 2026.12 with every names pack installed:

| Region | Local languages (policy) | Label by default | With `languages=["en"]` |
|---|---|---|---|
| CN | zh-Hans | 中国北京市 | Beijing, China |
| CN-XZ | bo, zh-Hans | ལྷ་ས།, བོད་རང་སྐྱོང་ལྗོངས།, རྒྱ་ནག | Lhasa, Tibet, China |
| HK | zh-Hant-HK, en | Victoria, 中西區, 香港 | Victoria, Central and Western District, Hong Kong |
| MO | zh-Hant-MO, pt | 澳門 | Macau, Macao |
| TW | zh-Hant-TW | 台灣臺北市臺北 | Taipei, Taipei City, Taiwan |
| BE-VAN / BE-WNA / BE-BRU | nl / fr / fr, nl | Antwerpen, België / Namur, Belgique / Bruxelles, Région de Bruxelles-Capitale, Belgique | Antwerp, Belgium / Namur, Belgium / Brussels, Belgium |
| CH-TI / CH-GR / CH-GE | it / de, rm, it / fr | Lugano, Canton Ticino, Svizzera / Chur, Kanton Graubünden, Schweiz / Genève, canton de Genève, Suisse | Lugano, Ticino / Chur, Graubünden / Geneva; Switzerland |
| CA-QC | fr | Montréal, Québec, Canada | Montreal, Quebec, Canada |
| IN-TN / IN-KA / IN-MH | ta, en / kn, en / mr, en | சென்னை, தமிழ்நாடு, இந்தியா / ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, ಭಾರತ / मुंबई, महाराष्ट्र, भारत | Chennai, Tamil Nadu / Bengaluru, Karnataka / Mumbai, Maharashtra; India |
| JP / KR / RU | ja / ko / ru | 日本東京都 / 서울특별시, 대한민국 / Москва, Россия | Tokyo, Japan / Seoul, South Korea / Moscow, Moscow Province, Russia |
| SA / EG / MA | ar | الرياض, منطقة الرياض, المملكة العربية السعودية / القاهرة, محافظة القاهرة, مصر / الدار البيضاء, جهة الدار البيضاء الكبرى, المغرب | Riyadh, Saudi Arabia / Cairo, Egypt / Casablanca, Grand Casablanca, Morocco |

Where a source has no name in the local language the stored one stays. India's name in its own
region's order is Hindi, the first language of the policy's national list; seen from a state it is
the state's language where the tables have it. `tests/e2e/test_e2e_local_names.py` holds the
expected strings for each case, by default and with explicit lists, and an operator override
(`names.regions`); the exact strings depend on the sources' data and are reviewed when a data
release changes them.

### Where names come from

The build gathers every candidate name of every feature from archived, locked sources: GeoNames,
Wikidata, Natural Earth, Unicode CLDR, the national gazetteers of Japan, Korea and Taiwan, and each
pack's own names. Per feature and language it picks the display name in this order
(placewise-data decision 0001):

1. a curated row of placewise-data `datasets/names` (below);
2. a national gazetteer, for administrative units and settlements;
3. countries and admin-1: CLDR approved > Wikidata label > Natural Earth > GeoNames preferred > CLDR
   provisional, but in English Natural Earth's name before Wikidata's label; other places: the
   national packs' own names > Wikidata label > GeoNames > Natural Earth.

Wikidata's formal names (P1448) and every name not picked are kept as aliases and searched, but for
characterising epithets such as "Red China", which are dropped (decision 0054). A city's former
English name in placewise-data's `datasets/names/aliases.json` ("Mysore", "Gurgaon", "Pondicherry")
is searched, as kind `former`, and never shown, whichever source still labels the city with it. A
name that file suppresses ("Sealdah" for Kolkata) is dropped.

Canada's official names state no language. Where English or French has no form of its own the
official name stands for both: Montréal and Trois-Rivières in French, Toronto in both. Where English
has one, English shows it (Montreal, Quebec City); both are searchable.

A location pack keeps the feature's local languages and English; every other language is in a names
pack (`<target>-names-<language>`) that requires its location pack. How names are linked to features
and checked is in [packbuild/docs/names.md](../packbuild/docs/names.md).

### Curated names

Overrides and exclusions live in placewise-data `datasets/names/overrides.json` (each row with the
rule of decision 0001 it applies, its rationale and its decision) and contested calls in the
decision register (`decisions/*.pkl`). The build records each cited decision's status in the pack's
manifest (`names.decisions`). The release tooling refuses to publish a pack citing a decision that
is not approved.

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

The fallback is, first found (placewise-data decisions 0056-0065):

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

Before the fallback, the names build links more places to Wikidata by name and place
(`packbuild.localnames.english.nearby`: the item carrying one of the place's names, in its country,
within 10 km for a city, of a settlement or administrative class, and the only such item), so a real
English name is found where one exists. Every data release reports the remaining gap (placewise-data
`coverage/computed/<version>.json`, `english_names`): features and their people with an English
name, a source romanisation, the build's romanisation, a Latin-script name only, or nothing.

## How each name was found

`Result.matches` says, for every place field (`country`, `admin1`, `admin2`, `city`, `locality`,
`sublocality`, `borough`, `postal`), how its place relates to the point, so an app needn't parse
`sources`:

| `Match.relation` | Meaning | `distance_km` | Rules (`sources`) |
|---|---|---|---|
| `within` | the place's outline holds the point | 0.0 | `polygon`, `state`, `name`, `worldview`, `derived` |
| `near` | a fallback chosen by distance or score: the nearest well-known town, a metro's principal city, a postal city, a GeoNames or CGNDB place standing for a rural subdivision, the polygon beside a shore gap | great-circle km to the place's point; to its bounding box where it has none or was taken across a shore gap (within the 1 km margin that is the distance to the polygon) | `score`, `metro`, `postal`, `inside`, `nearest` ... |
| `offshore` | a country or state whose territorial sea (12 nmi) holds the point | km to its box | `offshore` |

`Match.derived` is True (and in the JSON only then) where the outline was drawn from open addresses
and places because its country publishes none: near its edge the answer may be the neighbouring
town's. The source's rule is then `derived`
(`"xyz-towns/municipalities:derived"`), also for a point `near` such an outline.

`distance_km` is None where it can't be known (a box holding the point but not the outline).
`r.city_within`, `r.locality_within` and `r.city_km` are shortcuts: at the CN Tower the city is
Toronto, `within`, 0 km; on the Alberta prairie it is the nearest town, `near`, tens of km away.
`r.certain` is True when the country and admin1 both hold the point (neither `offshore` nor a `near`
fallback); forward search's `Entity.context_certain` also flags points near a coarse border
(`docs/search.md`, "How sure the context is"). A field an override rule filled with another place
has no match; a renamed place keeps its own. The card (`print(r)`) adds "· 21 km away, not inside"
to such lines, and "· approximate border" where the match is `derived`.

## Borders and islands

The country comes from the world pack's polygons: Natural Earth's at 1:10m, whose land borders lie a
kilometre or two off, corrected by the countries' own published lines, except on contested ground and
where two of them disagree (packbuild/docs/packs.md, "Land borders"). Packs up to 2026.12.1 are not corrected: there Bad
Säckingen, Germany, answers Switzerland, downtown Niagara Falls, New York, is in Canada and the
Petrapole checkpoint, India, in Bangladesh. Natural Earth also has no Treasure Island in San Francisco
Bay. Where a country pack is open, its first-level units decide instead (the compiled engine's
`borders.rs`, crates/placewise-engine):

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

Elsewhere an official municipal unit does this for islands only: [Municipal units](#municipal-units).

### Official states

Natural Earth's state lines are as coarse as its borders: they put Tuzla in Kocaeli rather than
İstanbul, and most of Gwangju in South Jeolla. Where a pack holds a country's official states (a
`states` layer, `docs/pack-format.md`, "Official states"), they decide the `admin1` of a point in that
country (`crates/placewise-engine`, `states.rs`), as the US, Canada and India packs' own units do:

- **The place is the world pack's** where the unit has its id (`iso:TR-34`), so it keeps its id, codes
  and names in every language. A unit the world pack doesn't have, a province made since, answers
  itself, in the languages of its country. `sources["admin1"]` names the units either way
  (`"tur-states/states:polygon"`).
- **Off the shore** the units are clipped to, the nearest within `SHORE_KM` answers (rule `nearest`), but
  only where that is another state than the world pack's. Where the world pack's state no longer
  exists (Kenya's provinces, ended in 2013) and the units say they replaced it, the nearest within
  `REPLACED_KM` answers instead: Natural Earth's borders run kilometres outside some countries' own.
- **The country never moves.** A national file's idea of its own border is one side's, so its states
  answer only where the point is in that country already.
- **Disputed ground is left as it was**: no unit answers in a worldviews area, for an admin1 the
  worldview tables have entries about, or over the admin1 a view gives.
- The city score's factor for cities of another admin1 reads the official states too, for the point and
  the city.
- An outline drawn from other data (`method` `derived`) is never read as a state.

## Regions

`regions` lists every region containing the point, smallest first by area: the pack's curated
`regions` layer (Greater Toronto Area, San Francisco Bay Area, Delhi NCR; they may overlap) and
the statistical metro areas beside them (US CBSA and CSA, Canada's CMA or CA), which name every
metro, curated or not. Fort Erie: St. Catharines - Niagara (CMA), Greater Golden Horseshoe.
Pearson: Toronto (CMA), Greater Toronto Area, GTHA, Greater Golden Horseshoe. The roll-up rules
below always read the CBSA and CMA, whichever region comes first.

In other countries they come from two optional packs, `world-metro` and `world-regions`, by the country
that holds the point on de facto ground (a contested point gets none):

- **An official metro area** is one the country's own list or law names, under its published name:
  "Métropole de Lyon", "Àrea Metropolitana de Barcelona". Its rule is `polygon`.
- **A modelled one** is the European Commission's functional urban area (GHS-FUA, 2015: a city with
  the places most people would commute from). Nobody declared it. Its type is "functional urban
  area", its rule `derived` (`"world-metro/metros:derived"`) and `Match.derived` is True. It answers
  only where no official area holds its city, so just outside an official border there may be none:
  Versailles is not in the Métropole du Grand Paris.
- **A curated region** (Kansai, Isan, Alsace) is a union of official units with a cited definition.

How they are made: `packbuild/docs/metros.md`.

The rules live in `crates/placewise-engine`, `naming/` (one module per country, pure rules in
`rules.rs`) and their thresholds in `placewise.constants.naming`. They are starting points, tuned
against the public places in `tests/e2e/test_e2e_golden.py` and `tests/e2e/test_e2e_naming.py`.

## Where the rules apply

A country pack names a point only when the world pack places the point in that country (after the
worldview order, `docs/worldviews.md`) and its admin1 isn't coded for another country; everywhere
else, and with no country pack installed, the answer is the world one: `locality` and `city` are
both the GeoNames city score (`crates/placewise-engine`, `cities.rs`), with no sublocality. So a US
county that spills across the Niagara River never names a point on the Canadian side.

### Municipal units

Where a pack holds a country's municipalities, the town is the one whose borders hold the point,
whatever the city score or a `world-towns` outline says (`crates/placewise-engine`,
`naming/municipal.rs`). Its units are the rows of an `admin2`, `admin3` or `admin4` layer marked
`municipal`, or any row of a `municipalities` layer: the towns drawn from open addresses and places
where no borders are published (columns: `docs/pack-format.md`, "Municipal units and postcode areas").

- **Which units.** As for admin2: only those of the country the point lies in on de facto ground, and
  in a disputed area only while the view reports that holder's whole country.
- **Which of several.** An official unit beats a derived one, then the finer level wins (`admin4`,
  `admin3`, `admin2`), then the first listed in the layer. A share-alike pack's units come first
  within a level: the user opted in.
- **Off the coast.** A point in no unit takes the nearest within `SHORE_KM`, in the same order
  (rule `nearest`, `matches` near, with the km to the unit's border). A unit that is no municipality
  and holds the point stops the snap in its layer: that ground is in no town, and the world answer
  stands. A drawn unit reaches only points by water: outside every country's outline, within
  `SHORE_KM` of the border of one country only, or on a lake. Inland, drawn towns don't cover the
  country, so a gap between two of them keeps the world answer.
- **`locality`** is the world pack's place the unit names in `geonames`, so a town keeps its id,
  point, population and names in every language; without one it is the unit itself (kind `locality`,
  its own id and names).
- **`city`** is the place `city_geonames` names (a ward of Tokyo: Tokyo), else the unit of any pack
  `city_unit` names (Badung for Kuta: the world pack has no city Badung), else the locality. It takes
  the unit's match, so a point in the ward is `within` the city.
- **`sublocality`** is the smaller place people name inside the town: Göreme in Nevşehir, Arashiyama
  in Kyoto, Murano in Venice. The town is the municipality you are in, so it stays the `locality`;
  the smaller place is what a local would add, as in the US and Canada. It is a GeoNames place whose
  own point lies in the same unit: the place the point answers without the unit (its world-towns
  outline's, else the city score's) within `SUBLOCALITY_SCORED_KM` (6 km), else the nearest within
  `SUBLOCALITY_KM` (2 km). It is never the town or city itself under another spelling, language or
  type word ("Mandaluyong" in Mandaluyong City), nor the town of another unit, whose GeoNames point
  lies over the border. With none, the field is empty. It is a point, not an outline: `matches` says
  `near`, with the km to it. Its source is `world/cities:score` for the former, which also leads the
  [label](#labels), and `world/cities:inside` for the nearest.
- **A town with its own government inside another unit** (Pattaya, in Bang Lamung district) can be
  listed in the unit's `own_towns`. Where the point answers it without the unit, the unit says
  nothing; `admin2` or `admin3` still names the district.
- **Names.** A linked town has the world pack's names in every language. Where the unit's
  `town_names` says that its names, in all or some languages, are the town's official ones, those
  come first ("Buca", not GeoNames' "Buca district"), as a national pack's own names do ([Where
  names come from](#where-names-come-from)); curated names still win, and a name that is only the
  town's without its accents ("Nevsehir") is left out. They hold wherever the place is named:
  lookups, `get`, `find`.
- **`sources`** name the unit's layer for both (`"jpn/admin3:polygon"`), also where the place is the
  world pack's. A drawn unit's rule is `derived`, and `Match.derived` is True. Where such units were
  measured, `Match.accuracy` is how often they were right, in percent, also where the place is the
  world pack's; the unit's own Place has it in `codes["accuracy"]`, in lookups and from `get()`.
- **`near`** leaves out the town and city the answer names, and the notable cities inside the unit.
- **Islands the world pack doesn't draw.** An official municipal unit that holds a point outside every
  country polygon is land of its country (Phi Phi and Koh Tao answered "Offshore"): `country` is
  `within`, with the unit's layer as its source, and `admin1` is the one holding most of the unit's
  outline (`near`). Not for a drawn unit, nor where another country is the nearest within the
  territorial sea, units of two countries hold the point, or a disputed area lies within the
  territorial sea's 12 nautical miles (`crates/placewise-engine`, `islands.rs`).
- An `admin4` layer only names the town. `admin2` and `admin3` keep answering their own fields.

The US and Canada packs' rules keep every point they name. India's keep a city they found by its
outline; where they had only the city score, a municipal unit answers.

### Town and city outlines

These name a point no municipal unit names (the optional `world-towns` pack,
`crates/placewise-engine`, `naming/towns.rs`). Outside the US, Canada and India (whose packs win, and which the pack leaves
out), a point inside one of its GHS-SMOD outlines (an urban centre or a town, cut at the borders,
named after the most populous GeoNames place inside: packbuild/docs/packs.md, "World-towns pack") in
the outline's own country (as the worldview reports it) takes its names from it:

- `locality`: the city score's place when that place is in the same outline (Puteaux, inside
  Paris' outline), else the outline's place (a village whose own outline the score passed over
  for the bigger town nearby);
- `city`: the outline's place, unless the locality doesn't roll up into it (`rolls_up`, the
  roll-up rule of the country packs: 100,000+ people, or not ten times smaller), so Yokohama
  stays Yokohama inside the Tokyo-Yokohama outline.

A field the outline names comes from `world-towns/towns:polygon` (`matches`: within); the others
keep the score's. Outside the outlines, and without the pack, the answer is the city score's.

### Shorelines

Census and StatCan shapes are clipped to the shoreline. A point within `SHORE_KM` (1 km) of a
shape but in none (a pier, Horseshoe Falls) takes the nearest one, with rule `nearest`.

## United States (Census Bureau pack)

- **admin1**: the county's state (`usa/counties:state`), finer than Natural Earth's line.
- **locality**: the census place (incorporated place or CDP) containing the point, corrected inside
  a metropolitan area by the **postal city**: the city USPS addresses the point's ZIP Code to (the
  ZCTA's `postal_city`, matched to a census place as `postal_place`; see the US pack; the usa pack's
  `postal_cities` carries it, so this works without `usa-zip`), used only when that place's boundary
  is within `POSTAL_CITY_KM` (20 km) of the point.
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
- **locality**: the census subdivision (CSD), so amalgamated cities come out whole (Rouge Park and
  Scarborough are in Toronto; Pearson is in Mississauga). Rural CSDs (townships, rural
  municipalities, parishes: `CSD_RURAL`) and unorganised ones (improvement districts, unorganised
  territory: `CSD_UNORGANIZED`) are named by the nearest CGNDB settlement inside them within
  `CGNDB_LOCALITY_KM` (4 km; hamlets, communities, villages: `CGNDB_LOCALITY_TERMS`), which names
  Lake Louise (Improvement District No. 9), else by the nearest GeoNames place inside them within
  `RURAL_PLACE_KM` (8 km); failing both, a rural CSD is named itself and an unorganised one not at
  all. A CGNDB place has no population, so it is its own city.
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
files them (packbuild/docs/packs.md, "India pack"). Packs up to 2026.11.1 keyed them, and their
`cities` and `neighbourhoods`, to the Local Government Directory (LGD), whose licence placewise no
longer accepts; the rules below still use `cities` and `neighbourhoods` where a pack has them. A
pack built before the states falls back to the PIN areas alone.

- **admin1**: the `states` feature's state (`ind/states:polygon`; ISO 3166-2:IN after 2023, mapped
  to the world pack's older codes such as IN-OR for Odisha). Gurugram is in Haryana even where
  Natural Earth's coarse line says Delhi, and the city score, which halves cities of another
  admin1, then picks Gurugram. Without `states`: the PIN area's state (`ind/pincodes:state`).
- **admin2**: the district, with the name in use (Gurugram, Mysuru, Chhatrapati Sambhajinagar);
  India Post's directory still files 56 newer districts (Andhra Pradesh's of 2022, Ladakh's of
  2024) under the ones they came from.
- **locality** and **city**: the municipal unit holding the point where a pack has one, else the
  world rules' GeoNames score (packs since 2026.12 have no `cities`). In packs that have it, the `cities` feature, an urban local body drawn as its PIN
  areas (Bengaluru as the former BBMP area, Delhi's reunified corporation, New Delhi's NDMC, Navi
  Mumbai); a point in no city polygon takes the GeoNames score.
- **sublocality**: in packs that have them, the nearest `neighbourhoods` point of the point's city
  within 1.5 km, one of its own PIN area first (a post office's name: "Koramangala S.O" ->
  Koramangala; institutions such as courts and colleges are left out); else the PIN area's post
  office name before its type word ("Whitefield S.O" -> Whitefield, "Gandhi Bazar SO Amritsar" ->
  Gandhi Bazar), unless it is the city's own name.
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

`Result.tz` is the IANA zone of the point: on land and within the territorial sea (12 nmi), from the
zones the packs give their admin units (`crates/placewise-engine`, `timezones.rs`), else the nearest
city's. Farther out at sea it is the nautical zone of the longitude, 15-degree bands centred on
multiples of 15 degrees (UTC-10 from 157.5 W to 142.5 W), named as tzdb's fixed zones with their
inverted sign (`Etc/GMT+10` for UTC-10, `Etc/GMT` for UTC), and `sources["tz"]` is
`"nautical:longitude"` so a caller can tell it from a land zone. Ships and aircraft keep other times
in practice; this is the zone a local date at sea is usually computed in.

## Batches

`lookup_many` takes any number of points. Exactly repeated points are looked up once; the distinct
ones run through the steps in passes of at most 10,000 points with `near` (50,000 without), so the
per-point working arrays stay bounded however big the batch (`crates/placewise`, `points.rs`).
Measured with all 14 packs on points near cities, after the indexes were built: a 100,000-point
batch with `near` peaked 1.1 GB above its starting memory in one pass and 0.16 GB (the Results
themselves) in passes, and ran faster (2,950 points/s instead of 1,900). What remains is the indexes
the parks, water, notable and postal packs build on first use, per region a batch touches (about 1.5
GB for all of them), which no batch size changes; `near=False` skips most of them.

The distinct points run in map order (along a Z-order curve) and each Result goes back to its
point's place in the batch. Neighbours then run one after another, so a compressed pack decodes each
frame while the features in it are being tested, instead of once more for every later point that
needs it after the frame cache let it go. On 10,000 points near US and Canada cities with the
2026.12.1 packs, a cold batch with `near` went from 605 to 1,180 points/s and the next batch of new
points from 1,300 to 2,460; usa-zip had decoded each of its frames 7.6 times, now 0.9 (most once,
some never).

## Labels

`label.style = "locality"` (the default) gives "<locality>, <admin1>, <country>", falling back to
the city ("San Francisco, California, United States" at SFO); `"city"` leads with the city.
In a [municipal unit](#municipal-units) the sublocality comes before the locality where it is the
place the point answers without the unit (`sources["sublocality"]` ends in `:score`): "Göreme,
Nevşehir, Türkiye". Any other sublocality is only in its field, as in the US and Canada.
Where the unit is only a part of its city, the city comes after it, since it is the name most people
write: "Sumur Bandung, Bandung, Jawa Barat, Indonesia". It is left out where the locality, the state
or the country has the same name ("Hoàn Kiếm, Hà Nội, Việt Nam", 日本東京都渋谷区). A name with more words
is another place's ("Kaduwela, Colombo, Colombo District, Sri Lanka"). A label never has the smaller
place, the town and the city together. Beside a city that is a town the smaller place is left out
("Serdivan, Adapazarı, Sakarya", without the village Kazımpaşa); beside one that is only a unit
(`city_unit`, a regency) the town is ("Gili Trawangan, Lombok Utara, Nusa Tenggara Barat", without
the district Pemenang). What people write in addresses decided both; each name stays in its field.
Answers that no municipal unit decided never add the city.
Consecutive repeats drop ("New York, United States"), and so does an admin 1 named as the country is
in English: one that is the whole country (Antarctica's) may have no name in the label's language
where the country has ("南极洲", not "Antarctica, 南极洲"). `label.template` can use `{sublocality}`,
`{locality}`, `{city}`, `{borough}`, `{admin2}`, `{admin3}`, `{postal}`, `{region}`, `{admin1}`,
`{country}`, `{within}`, `{airport}` and `{water}`; `{{` and `}}` write braces, and a name no field
has writes nothing. Only these placeholders: Python's format conversions, specs, attributes and
indexes (`{city!r}`, `{city:>20}`, `{city.upper}`, `{region[0]}`) are refused when the settings are
made (the compiled engine composes the label).

Rules on top of that, in order:

1. **Parks.** Inside a national or state-level park (tier 1 or 2, docs/parks.md) the park says more
   than the state and country, so the label is "<locality>, <park>" ("Yosemite Valley, Yosemite
   National Park", "Lake Louise, Banff National Park"); a sublocality that comes before the locality
   leads here too, and a city that follows it is left out. The locality leads only when the point is
   in it or within 5 km of it (`Result.matches`; `parks.LABEL_LOCAL_KM`), else the city does on the
   same terms when its point lies in the park's box, else the park stands alone ("Yosemite National
   Park" in the backcountry, 24 km from Yosemite Valley): a town farther away would name a place the
   point is not in. With `label.style = "city"` the city leads instead. The park is the most
   significant one the point is in (`within[0]`).

   National forests and grasslands (and Europe's nature parks, biosphere reserves and protected
   landscapes) take in whole towns (South Lake Tahoe lies in the Lake Tahoe Basin Management
   Unit), so they name the label only where the point is in no town: in a town or within 5 km of
   one the label is the town's ("South Lake Tahoe, California, United States"), elsewhere
   "<forest>, <admin1>, <country>" ("Eldorado National Forest, California, United States" 18 km
   from Pollock Pines). A national or state park inside the forest comes first. Turn the rule off
   with `label.parks = false`; a template ignores it.
2. **Water.** On a sea or lake the label names the water ("On Lake Tahoe"; "Over Lake Ontario" given
   an altitude, docs/water.md), park or not. Where the water's name is not its English one the label
   is the name alone ("北冰洋", "lac Ontario"): "On the 北冰洋" would be neither language.
   `Result.water.relation` still says on or over.
3. **Offshore.** Far from land: "Offshore, 15 km S of Toronto". Country names are the ISO short
   names ("United States"); Natural Earth's longer form stays in `country.aliases`.

4. **Disputed ground that no country and no place names.** The label is the area's name
   ("Scarborough Shoal"), and `country` stays empty.

### The parts of a label

`Result.label` is one line to show. `Result.label_parts` has the names it is made of, smallest place
first, each with the field it names:

```python
r.label        # "加拿大安大略省多伦多"
r.label_parts  # (LabelPart("locality", "多伦多"), LabelPart("admin1", "安大略省"), LabelPart("country", "加拿大"))
```

An application with its own order or separator reads the parts and never splits the label: no
separator is safe to split on. Packs hold names only, never a joined label. The parts are empty
where no field names the label: "Offshore, 15 km S of Toronto", and a text an override rule sets.

How the line is written depends on the script of its names:

| Names | Order | Between them | Example |
|---|---|---|---|
| All in Chinese characters or kana | largest first | nothing | 日本東京都, 台灣臺北市臺北 |
| Any others, or mixed | smallest first | ", " | Toronto, Ontario, Canada; Victoria, 中西區, 香港 |

That is how addresses are written in China, Taiwan, Hong Kong and Japan (the `fmt` lines of Google's
libaddressinput; the Universal Postal Union's addressing guides). Park labels follow the same rule;
a `label.template` is written as it says.

## Known gaps

- Outside the US, Canada and India the admin1 is Natural Earth's unit, on official borders where a pack
  has them ("Official states"). Its level isn't always
  ISO 3166-2's first level: France's departments (Seine-et-Marne) and Italy's provinces (Milan)
  stand where the regions (Île-de-France, Lombardy) are the first level, and the UK and Ireland
  have counties. World packs since 2026.12 carry each unit's `region` and `region_code`
  (Natural Earth's; for France and Italy the ISO region, FR-IDF, IT-25), so a later placewise can
  answer the region as admin1 with the department as admin2. Those packs also take Natural
  Earth's English names (North Holland, North Rhine-Westphalia, Basra) with a curated list of
  corrections (placewise-data `datasets/names/admin1.json`), keeping the local name
  (`name_local`) for search.
- **The words of a label are English** in every language: "Offshore, 15 km S of ..." and the compass
  points. Only the places' names follow `languages`; on water with a name in another language the
  label is that name alone. An application that needs the phrase in another language builds it from
  `Result.water` and `Result.near`.
- A label repeats a place that two levels name differently: "Macau, Macao" (the city by its sources'
  English name, the territory as decision 0006 has it), "Taipei, Taipei City, Taiwan" and "Hong
  Kong, Central and Western District, Hong Kong". Repeats drop only by equal names: "City" or
  "Province" can't be dropped by rule (Jilin City is not Jilin).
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
- India has curated regions only (no statistical metro areas).
