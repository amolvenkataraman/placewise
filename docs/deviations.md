# Deviations from the NumPy engine

placewise 0.2.0 replaces the NumPy engine of 0.1.x with the Rust core (epic #19, Phase 1). It was
accepted by a one-off comparison (#9). A difference in answers or API is accepted when it has a
written reason, and the comparison need not come out empty. This page lists every class of
difference with its reason and the decision taken. 0.2.x releases log each deviation they
introduce here, in the same form. `CHANGELOG.md` lists the API changes with their migrations.

## How the comparison was made

- **Corpus.** The golden corpus (#2, `python -m placewise.tools.golden`) holds 1,326,079 queries
  over the 14 packs of data 2026.11.1: the end-to-end points, points on and near the packs' edges,
  70,000 border points, 1,000 points in disputed areas under every worldview, every search query
  and type-ahead prefix of `tests/e2e/search_quality_cases.json` (2,930 records), and 1,000,000
  points uniform on the sphere.
- **NumPy side.** The corpus as the NumPy engine answered it at 3a5d59f
  (`golden-3a5d59f.jsonl.gz`). That is 0.1.0a2 (355baa5) plus the fixes and features merged before
  the Rust work began. Those changes are listed in the changelog, not here.
- **Rust side.** The same queries answered at this page's commit (`golden run`), then
  `golden diff` against the NumPy corpus with `golden/approved-deviations.json`.
- **Result.** 17,720 of 1,326,079 records (1.34%) differ. Every difference falls in an approved
  class below, and none is unapproved. 17,577 of those records differ only in the last bits of a
  distance (under 0.6 mm). The search part (2,930 records) differs in 3 type-ahead answers. This
  issue's memory work changed no answer: 0 of 1,326,079 records differ from master before it.
- **Store.** The pack store has no corpus. It was compared by its tests, which the Rust store
  passes unchanged, and by the index format.

### Counts per field

The fields that differ most, out of 1,326,079 records:

| Field | Records | Class |
|---|---|---|
| `near[].distance_km` | 18,108 values | 1 |
| `water.distance_km` | 858 | 1 |
| `disputed.claimants[]` | 102 | 3 |
| `label` | 77 | 3, 4, 6 |
| `admin1.*` (id, name, box, codes) | 69 | 3, 6 |
| `sources.tz`, `tz` | 66, 60 | 3, 6 |
| `matches.country.*`, `matches.admin1.*` | 64 | 3 |
| `country.*` | 58 | 3, 6 |
| `admin2.*` | 34 | 3, 6 |
| `postal.*` | 31 | 3, 6 |
| `error` (an exception, now an answer) | 25 | 6 |
| `near[].bearing_deg`, `water.bearing_deg` | 19, 19 | 2 |
| search `[]` (find, suggest entries) | 3 queries | 8 |

## Deviation classes

| # | Class | Where | Records | Decision |
|---|---|---|---|---|
| 1 | Last bits of distances | lookup | 17,577 | accepted |
| 2 | Last bits of bearings | lookup | 19 | accepted |
| 3 | Points exactly on an edge | lookup | 87 (21 points) | accepted |
| 4 | Offshore reference found just inside 370.4 km | lookup | 9 | accepted (bug fix) |
| 5 | Order of two coinciding park borders | lookup | 1 | accepted |
| 6 | Islands beyond every admin1's waters answer | lookup | 25 | accepted (bug fix) |
| 7 | Label templates: only `{field}` | lookup settings | not in the corpus | accepted, API change |
| 8 | Typo suggestions tied at the edit pool | search | 3 | accepted |
| 9 | `mirrors` in `index.json` | store | not in the corpus | accepted, additive |
| 10 | Python internals of the engine, search and store | API | not in the corpus | accepted |

### 1. Last bits of distances (#5)

- **What.** `*_km` values differ in their last bits: 18,108 near and 858 water distances in 17,577
  records, by at most 0.58 mm. Example: `lookup e2e (43.6387, -79.3817)`, `near[0].distance_km`
  0.12950128304535793 → 0.12950128223198218.
- **Why.** The algorithms are the same: great-circle arcs between unit vectors, and
  `geocoordinates`' haversine. The transcendentals now go through `libm`, which rounds differently
  from `np.linalg.norm`, `np.cross` and `arcsin`. Relative differences exceed 1e-9 only below a
  metre, where a unit vector's rounding (about 0.6 µm on the Earth) is a larger share.
- **Decision.** Accepted (approved `within` 1e-6 km). The Rust value is the same bit for bit on
  every platform; CI's `bits` job checks a digest of it.

### 2. Last bits of bearings (#5)

- **What.** `*bearing_deg` differs by at most 2e-4° in 19 records. Example:
  `lookup_many borders (63.5389389, -162.5290797)`, `water.bearing_deg` 0.024556843179714384 →
  0.024556843129244013.
- **Why.** Near-zero bearings change in their last bits, for the reason in class 1. In 2 records
  the nearest point of a coast moves by about 0.5 m: a vertex and the foot of the next edge are
  within 0.2 µm of each other in distance, and the last bits pick one. At 200 km that turns the
  bearing by 1.7e-4°.
- **Decision.** Accepted (approved `within` 2e-4°).

### 3. Points exactly on an edge (#4)

- **What.** 21 points, 87 records with their worldviews, change their country, admin1, admin2,
  postal code or disputed area. Each lies 0 e7 units from a shared or coastal edge of a deciding
  layer: world countries, admin1 and worldviews; the ind, usa and can packs' units. Example:
  `lookup_many borders (-30.97221, -70.3245727)`, an admin1 border in Chile.
- **Why.** The NumPy reader tested containment in floating point, where the crossing's rounding
  picked either side, both or neither. The Rust reader rounds the query to e7, as the vertices
  are, and applies the even-odd rule exactly. An edge counts when `min(lat) <= lat < max(lat)` and
  its crossing lies strictly east. So a point on a shared edge belongs to exactly one neighbour:
  the one east of a north-south edge, or north of an east-west one. On a coastline it is outside
  when the land lies west or south (`docs/pack-format.md`).
- **Decision.** Accepted. The answer is now defined and the same on every platform.

### 4. The offshore reference just inside 200 nautical miles (#5, a bug fix)

- **What.** 9 ocean points gain the far-offshore reference, for example
  `(-9.6466094, 94.5959277)`: "On the Indian Ocean" becomes "On the Indian Ocean, 368 km NW of
  Australian Indian Ocean Territories".
- **Why.** The nearest country within `WATER_SEARCH_KM` (370.4 km) lies 367.5 to 369.5 km away.
  NumPy's `nearest_boundary(max_km=370.4)` returned nothing for these points, yet found the same
  borders at the same distances with no limit: its pruning dropped borders just inside the limit.
  The Rust tree measures exactly.
- **Decision.** Accepted, as a bug fix.

### 5. Two coinciding park borders (#5)

- **What.** At `(56.7346712, -158.3378789)` the two nearby parks swap places. They are Aniakchak
  National Preserve's NPS outline and its PAD-US unit, both 4.52571345 km away and 3e-11 km apart.
- **Why.** Their order is decided by the distances' last bits (class 1).
- **Decision.** Accepted.

### 6. Islands beyond every admin1's territorial waters (#29, a bug fix)

- **What.** 25 border points in the Aleutians, the Dry Tortugas, the islands of Maine, Nova
  Scotia, Nunavut and the Northwest Territories. Each lies beyond the territorial waters of every
  Natural Earth admin1 outline, where only the usa or can pack's county or subdivision names the
  admin1. Example: `(54.6279514, -162.3621963)`.
- **Why.** The NumPy engine raised `KeyError: ''` for these lookups. The Rust engine takes the
  admin1 from the country pack's rule (`usa/counties:state`, `can/csd:state`).
- **Decision.** Accepted, as a bug fix. The corpus records the old exception as `error`.

### 7. Label templates (#6)

- **What.** `label.template` (`LabelSettings(template=...)`) takes only the documented `{field}`
  placeholders, plus `{{` and `}}`. Python format extras that were never documented, such as
  `{city!r}`, `{city:>20}`, attributes and indexes, now raise `ValueError` when the settings are
  made. Before, they were passed to `str.format`.
- **Why.** The compiled engine composes labels (`results/label.rs`) with the same rule on every
  platform, and later in wasm (#17), where Python's format mini-language doesn't exist.
- **Decision.** Accepted, as an API change (changelog). The corpus runs the default settings, so
  no record changes. `docs/naming.md` documents the rule, and `tests/engine/test_labels.py` tests
  it.

### 8. Typo suggestions tied at the edit pool (#7)

- **What.** 3 type-ahead answers change: `Peel Regio`, `York Regio` and `LAX airpor`. No `find`
  answer changes, and search quality stays the same (364 queries, top-1 99.7%, top-3 100%).
- **Why.** Fuzzy lookup measures the edit distance of the 64 keys that share the most trigrams
  with the query. For these texts, 36 to 120 keys tie at the 64th place. NumPy's `argpartition`
  kept an arbitrary subset of them; the Rust index keeps the lowest key numbers. So for
  'peel regio' the second suggestion, Plzeňský (alias Plzeň Region), is no longer measured.
- **Decision.** Accepted. Ties are now broken the same way on every platform (`docs/search.md`,
  "Ties").

### 9. `mirrors` in `index.json` (#8)

- **What.** A data index may carry an optional top-level `mirrors` list of base URLs. 0.2.0 tries
  each pack at the index's own URL, then at the same relative path on each index mirror, then on
  each mirror in the caller's `data.mirrors`. It installs from the first copy whose bytes match
  the size and SHA-256 that the index records. 0.1.x reads the same index and ignores the key.
- **Why.** Packs can be copied to other hosts (#18) without trusting them: the index pins the
  bytes. The store's network code stays in Python (urllib), and the crate has none.
- **Decision.** Accepted. The key is additive, so index schema 1 stays.

### 10. Python internals of the engine, search and store

- **What.** Modules and names that were never public (outside the packages' `__all__`; see
  `docs/code-structure.md`, "Public API") are gone or changed. These include the engine's
  `Cities` and `Timezones`, `RowIndex`, the naming rules' `cma_cities`, `csd_kind` and
  `same_name`, the store's `sha256_file` and `safe_extract`, and the name index's NumPy matcher.
  Constants that tuned the NumPy code are gone too (`constants.packs.POINT_CELL_*`, `REFINE_*`,
  most of `constants.store`).
- **Why.** The Rust crates do that work now.
- **Decision.** Accepted. The public changes are in the changelog.

## The pack resolver in Rust (#21): none in the corpus

The resolver chooses packs; it answers no lookup or search, so the golden corpus doesn't reach it
and no engine, search or pack-reading code changed. Its port was compared with the Python reference
it replaces instead: 46,341 resolutions over three real indexes and the test index, **0
differences** in packs, order, sizes, actions, reasons, optional packs, gaps, stale packs and
refusal messages. The inputs the reference crashed on or took loosely, which the port refuses, are
listed in [pack-planning.md](pack-planning.md#differences-from-the-python-reference).

## Pack schema 3 (#10): none

Schema 3 changes the pack layout, not the answers. The same corpus (1,326,079 queries, data
2026.11.1, code of #10) was answered over the 14 packs as schema-2 directories and as the `.pw`
files `packbuild.pack3` converts them to: **0 differences**, with no approved deviations. The same
holds over `world` 2026.11.1 with `ind-2026.12`. Rows are reordered in schema 3, so every tie
schema 2 broke by row order (first match among overlapping polygons, equal distances to points,
nearest borders, the order of every-match answers) is broken by each layer's `priority`, the old
row order ([pack-format.md](pack-format.md#spatial-order)).

## Worldview 2.0 (#20)

0.3.0 answers worldviews from the worldview tables, compiled from placewise-data's worldview
dataset, instead of Natural Earth's columns and the curated tables of
`placewise.constants.worldviews` ([worldviews.md](worldviews.md)). The answers change where the
register's (proposed) decisions differ from Natural Earth and from 0.2's tables, and every
contested answer now names its decision. These are deliberate changes, not regressions; each is
approved in `golden/approved-deviations.json` by field class, narrowed to the decisions governing
the answers (`"decisions"`) and the views queried (`"views"`), or, where no decision is traced, by
point or search text.

- **Corpus.** The 1,326,979 queries of data 2026.11.1 (as for schema 3), answered at 9a640a5 and
  at this change over the 14 schema-2 packs (the built-in tables): **118,127 records differ**, all
  approved. The same queries over `.pw` world and world-water packs carrying their own tables
  differ from the schema-2 answers in **0 records**. CI's corpus (72,179 queries): 19,814 differ, all
  approved.
- **Per class** (records; a record may fall in several):

| Class | Records | Decisions |
|---|---|---|
| Trace only: `sources["worldview"]` added, nothing else changes | 45,008 | every one; most 0051 (whole-country view claims: mainland China under TW) |
| Newly flagged `disputed` (every Natural Earth disputed area, India's included, 0003; the occupied oblasts) | 34,505 | 0003 with 0007, 0012, 0014, 0019, 0023, 0025, 0026, 0049 ... |
| `disputed.views` / `claimants` / `administered_by` from the tables | 17,207 / 1,109 / 1,177 | 0015, 0016, 0017, 0021, 0028, 0032, 0049 |
| `disputed.name`: the dataset's names (Falkland Islands, Southern Kuril Islands, Senkaku Islands ...), per view (Malvinas Islands, Diaoyu Islands, Takeshima ...); the subdivision deciding (Sevastopol, Kinmen); IN: Azad Kashmir | 14,630 | 0004, 0009, 0014, 0024, 0029-0032 |
| `admin1`: per view from the tables (Hong Kong, Macau, Taiwan under CN; Kosovo-Metohija; Fujian for Kinmen; none where a view gives a claimant no admin-1), Natural Earth's placeholder admin-1 of pseudo-units dropped | 14,517 | 0004-0019, 0021, 0024, 0026-0032, 0049-0051 |
| Water names: dual by default (Sea of Japan (East Sea), Persian Gulf (Arabian Gulf)), per view (East Sea, Gulf of America, Lake America) | 2,388 | 0033-0036 |
| `near` only: the same names nearby; pseudo-units nearby now their holder (Scarborough Shoal: China; Serranilla, Bajo Nuevo: Colombia) | 1,580 | 0032, 0033-0036, 0049 |
| `country` | 1,438 | 0049 (Guantánamo, Baikonur, Serranilla, Bajo Nuevo, Southern Patagonian Ice Field), 0017 (US: Western Sahara Morocco), 0026 (Bir Tawil: none), 0032 (Spratly Islands: none; Scarborough Shoal: China), 0016, 0021, 0014, 0028, 0015 |
| `admin2`: the demoted admin-1 (Hong Kong's district under CN, Kinmen under the views giving China) | 25 | 0004, 0005 |
| Search: Scarborough Shoal's results carry China | 13 | 0032 |

- **Not changed by design.** A point in Hong Kong keeps Hong Kong's cities: the countries a view
  gives a unit count as its own for choosing the city only for Natural Earth's pseudo-units
  (Northern Cyprus's cities are filed under CY), not for countries with their own code.
- **Decision.** Accepted, pending the register: every decision the tables apply is proposed, and
  the release gate refuses to publish them until approved ([worldviews.md](worldviews.md#the-release-gate)).

## Worldview fixes (after #20)

The follow-up to Worldview 2.0: Matsu and Wuqiu drawn from the `twn` pack (`packbuild.offshore_islands`),
`iso:TW-LIE` in the worldview tables, and the demoted county as the admin-2 under the views giving
China before an admin-2 pack's township ([worldviews.md](worldviews.md#matsu-and-kinmen)).

- **Corpus.** The 1,326,079 queries of data 2026.11.1, answered over the 36 packs of the admin-2
  work (#25: the 2026.11.1 packs, the 2026.12 admin-2 and country packs, `twn` among them) with a
  2026.12 world pack: at master (7a6bb93) with the world built without `--twn-pack`, and at this
  change with it. **3,570 records differ**, all approved in `golden/approved-deviations.json`
  (issue #20, by point, and by text for the type-ahead):

| Class | Records | |
|---|---|---|
| Taiwan's bounding box reaches Matsu and Wuqiu (26.385 N, 118.138 E; was 25.287 N, 118.280 E), Kinmen's reaches Wuqiu, wherever Taiwan or Kinmen is answered or nearby; nothing else changes | 3,367 | 862 points |
| On Matsu or Wuqiu: Taiwan / Lienchiang (Kinmen), the township, the Taiwanese city, Asia/Taipei, `disputed` (0004), instead of China / Fujian on the East China Sea | 94 | |
| Under the views giving China: Fujian with the county as the admin-2 (Kinmen was Jincheng Township from the `twn` pack; Matsu had none) | 48 | |
| At sea nearby: Taiwan the nearest country, the water body's distance; distances to Taiwan from the Paracels under TW | 57 | |
| Type-ahead `T`, `Ta`, `Chi`: Taiwan's entity has the larger box and radius | 4 | |

- **Over the 2026.11.1 packs alone** (CI's e2e job) nothing changes: the 2026.11 world pack draws no
  Matsu, and no admin-2 pack is installed; the quick-link expectations differ only in Matsu's entry
  name ([worldviews.md](worldviews.md#per-view-expectations)).
- **Decision.** Accepted: 0004 decides Matsu with Kinmen; the answers follow once a world pack
  draws it. 0004 stays proposed.

## The TW view revised (0051, 2026-12-16)

The maintainer's direction of 2026-12-16 (placewise-data 0051, still proposed): the TW view is de
facto outside Taiwan, and names China "People's Republic of China"
([worldviews.md](worldviews.md#the-tw-view)). UN and WB are no longer asked.

- **Corpus.** 1,322,911 queries of data 2026.11.1 (the default plan, 4,068 fewer than before: the UN
  and WB views are not asked), over the 2026.11.1 packs: at master (79b6cea, with placewise-data
  main's worldview dataset) and at this change. **509 records differ, all under TW**, approved in
  `golden/approved-deviations.json` by field for the decisions governing them and the TW view, one
  by its point (issue #19):

| Class | Records | Decisions |
|---|---|---|
| Mainland China: China, named People's Republic of China, Asia/Shanghai, the Chinese city and postal code (was Taiwan, Asia/Taipei) | 108 | 0051 |
| Arunachal Pradesh and the valleys India holds: India with its district, PIN area and locality, Asia/Kolkata (was Taiwan) | 93 | 0012 |
| Crimea and Sevastopol: Russia's time zone, Europe/Simferopol, and no nearest Ukraine (was Ukraine's, Europe/Kyiv) | 80 | 0014 |
| The southern Kuril Islands: Russia, Asia/Sakhalin and the nearest Russian postal code (was Japan) | 79 | 0031 |
| Aksai Chin and the Shaksgam Valley: China, named People's Republic of China, Asia/Urumqi (was Taiwan) | 71 | 0010 |
| Northern Cyprus: itself, without Cyprus's nearest postal code (was Cyprus) | 38 | 0016 |
| Western Sahara west of the berm: Morocco's nearest postal code (was the SADR's, which has none) | 17 | 0017 |
| The Golan Heights and Shebaa Farms: Israel, Asia/Jerusalem (were Syria and Lebanon) | 11 | 0018 |
| Bhutan's northwest valleys and Chumbi: Bhutan, Asia/Thimphu (was Taiwan) | 11 | 0050 |
| At sea off Matsu: the nearest country is China, not Taiwan | 1 | (by point) |

- Records may fall in several classes; the Ilemi Triangle (Kenya) changes nothing the corpus asks.
  Kinmen, Matsu, the Spratlys, the Paracels and the Diaoyutai Islands, and their waters, are
  unchanged. China's names in other languages appear only where a query asks for them (the corpus
  asks English).
- **Decision.** Accepted as the maintainer directed; 0051 stays proposed with its open questions
  (the third-party disputes under TW, languages without a cited official form, the other
  whole-country claims).

## Names in local languages (#14)

0.3.0 resolves `Place.name` from the names tables, local by default, and searches every name
([naming.md](naming.md), [search.md](search.md#every-name)). Packs without names tables answer as
before; packs built with names answer in the local language unless `languages` says otherwise.

- **Without names.** The 1,326,079 queries of data 2026.11.1 over the 14 packs as released (no
  names tables): **0 records differ**, the 2,930 search records included, at the final search
  code.
- **Over the 14 packs converted with `--names`, and the 142 names packs** (default settings,
  `languages = ["local"]`): 1,323,149 lookup records differ, every one only in `name_en` (added),
  and in `name` (538,584) and the label (486,741) where the local name is not the stored one.
  No other field changes. The names that change (in every field that names a place, 1,191,167):

| Class | Names | Examples |
|---|---|---|
| To another script | 880,738 | India to भारत, Russia to Россия, Beijing to 北京市, Chennai to சென்னை |
| Latin respelling | 283,142 | Greenland to Kalaallit Nunaat, Brazil to Brasil, Norway to Norge |
| Case or diacritics only | 27,273 | Mexico to México, Peru to Perú, Romania to România |
| Non-Latin to non-Latin | 14 | Национальный парк "Смоленское Поозерье" to Смоленское Поозерье |

- **Search** (the 2,930 search and type-ahead records). With the location packs alone, **61** top
  answers change (42 a place not listed before, 18 reordered, 1 answered where nothing was); with
  every names pack open as well, **99** (77, 20, 2). Most are type-ahead prefixes of one to four
  letters that a local name now completes ("Ce" Česko, "Bel" Belau, "Kit" Quito by its Quechua
  "Kitu"); with every names pack open, long-tail languages add more ("Poo", the United States in
  Vai; "Koram", Colombia in Kaingang). An installation opens the names packs of
  its languages, not all 142. "San Fransisco" gives San Francisco by its GeoNames record instead of
  its census one.
  The 364 search-quality cases: top-1 0.992 and top-3 0.995 with every names pack (0.997 and 1.000
  without names; the e2e floors are 0.96 and 0.99).
- **Admin 2's flat rank** (the 18 type-ahead answers the admin 2 packs of #25 changed, measured
  over those packs): 13 come back (Vis, Sant, Reg, Rai, Aur, Aura, Gran, Gol, O', O'H, Mad, Ber,
  Sil: BER is Berlin's again, not Bermuda's after Ber in Mali), 5 stay as intended (an exact name
  before a prefix: Time, Sec, Hobo; a one-letter typo of Bongalo for "Bengalo"; Ekurhuleni, 3.8
  million people, for "E" among counties). "Gan" changes too: Gansu's second row pushes the town of
  Gan out of the 64 candidates compared, so GAN gives Hithadhoo first.
- **Decision.** Accepted. Curated names cite decisions that are all proposed, so packs built with
  names are local builds until they are approved ([naming.md](naming.md)).

### Names packs by row (0.3.0)

A names pack whose `search.rows` names the open target is attached by its `search/row` instead of
the join on fid ([pack-format.md](pack-format.md#the-targets-row-in-the-names-pack)). The golden
search set (the 2,930 search and type-ahead records of data 2026.11.1, the 14 location packs and
the 217 names packs open): **0 records differ** between the code before and the names packs
without rows, the code after and those packs (joined on fid), and the code after and the names
packs with rows.

### Search languages (#14 follow-up)

Search ranks a place matched only by a name in a language outside the query's (the per-query
`languages`, else the setting, else `local`) after every other match ([search.md](search.md#ranking),
languages). Measured over the 2,930 search and type-ahead records of the golden corpus, against
master at b6ab4c6:

- **Packs without names packs** (the 14 packs of 2026.11.1) and **with the admin 2 packs** of #25
  (`new2`: the 14 as schema 3 plus 22 admin 2 packs): **0 records differ**. The admin 2 packs'
  18 type-ahead answers stay as above, and "Gan" with them (GAN, the airport, then its city:
  Gansu's second row, an admin 2 pack's provinces, pushes the town of Gan out of the 64
  candidates compared for namesakes). Comparing every place found by the whole text beyond the 64
  changed 11 answers over the 14 packs (PAR, Paris's code, after Par in Cornwall: "Par" gave
  Paraguay), and counting each (kind, name) once 42, so the cutoff stays.
- **With every names pack open** (the 156 packs of `work14/s3`, `languages = ["local"]`):
  **720** of 2,930 records differ; no `find` changes its first answer.

| Class | Records | Examples |
|---|---|---|
| First answer: a foreign name's place gives way to a place by its own name or code | 27 (suggest) | "Poo" Pune, not the United States (Vai); "Koram" Koramangala, not Colombia (Kaingang); "Itha" Ithaca, not Italy; "Pear" Pearland, not Peru; "Kit" near Vancouver Kitsilano, not the United States |
| Lower in the list: foreign matches after the rest | 620 (561 suggest, 59 find) | "Ber", "Aust", "Kit" keep their first three |
| Same places, other fields (`score`, `alternates`) | 73 (55 suggest, 18 find) | Anchorage, Mumbai, Winnipeg |
- **Search-quality floors** (364 cases, `tests/e2e/test_e2e_search_quality.py`'s cases over every
  pack in the folder):

| Packs | top-1 | top-3 |
|---|---|---|
| 14 packs, no names | 0.997 | 1.000 |
| every names pack open, before | 0.992 | 0.995 |
| every names pack open, after | 0.992 | 0.995 |
| final names build, location packs only (14) | 0.995 | 0.997 |
| final names build, every names pack open (14 + 217) | 0.995 | 0.997 |

  The three misses with names are the same before and after: "Manali", "San Fransisco" and
  "Monteal". The final names build (the national places linked to their world cities, `tables5`,
  and the 217 names packs planned from it; measured at d03ecd0) misses two with every names pack
  open or none: "Manali" (Manali in Tamil Nadu first, by its local name மணலி) and "San
  Fransisco" (San Francisco by its GeoNames record, not the census one the case names). "Monteal"
  now finds Montréal, whose national record has its English name. Location packs built with
  names tables answer in local names, so they score below the 2026.11.1 packs as released (0.997
  and 1.000, which have no names tables).
  Neither is a fault of the ranking (#43). "San Fransisco" finds the right city: GeoNames lists the
  misspelling as a name of its own San Francisco, and an exact name is found before the fuzzy match
  that reaches the census record, so the case now takes either record. "Manali" scores the same with
  and without local names (0.543 against 0.447): the suburb of Chennai has four times the people, and
  no pack says which town is better known, so the case stays a known miss.
- **Decision.** Accepted: what changes is what the rule says.

### Names reach the national packs' places

A national pack's municipality or locality now takes the links of the world city it is, and the
province or state the pack states stands in where the feature's point finds no unit of its country
([naming.md](naming.md#where-names-come-from)). Measured over the 2,930 search records and the
9,612 e2e lookups, with every pack and names pack rebuilt from the new names table, against the
#14 build (`work14/s3`). 4,009 of 12,542 records differ, and every difference adds a name:

| Class | Records | Examples |
|---|---|---|
| Lookup: `name_en` added | 1,728 | Toronto, Vancouver, Montréal (`statcan:` subdivisions) |
| Lookup: the local name, in another script | 1,112 | Bengaluru to ಬೆಂಗಳೂರು, Lucknow to लखनऊ, Srinagar to سری نگر |
| Lookup: a sublocality's or admin 2's name only | 111 | Halifax's sublocality, Greater Mumbai |
| Search: the top answer's local name | 184 | "Delhi", "Ahmedabad", "Kochi", "Iqaluit" |
| Search: the top answer is the national record of the same place | 18 | "Quebec City" gives `statcan:2423027`, "Torono" `statcan:3520005` |
| Search: the top 3 change | 38 | "Pittsburgh", "Saskatoon" |
| Search: lower ranks change | 110 | "New York", "Chicago": a Census place and its GeoNames twin merge |
| Search: the same places, other fields | 708 | `name_en`, alternates, boxes |

With the location packs alone, Montréal is "Montréal" (local) and "Montreal" (`languages=["en"]`,
`name_en`), Bengaluru ಬೆಂಗಳೂರು and Lucknow लखनऊ. Linking added 8 names packs (150, 133.2 MB of
names sections, from 142 and 123.8 MB): `can-names-misc` and `usa-names-*`. Natural Earth's link
then corrects GeoNames' where both name the place ("Delhi" was Old Delhi, `पुरानी दिल्ली`); see
naming.md. Decision: accepted.

## English names in 0.3.0 (data changes)

0.3.0's names tables change the English name of 24,089 of the 2026.11.1 packs' features. Measured
per feature, not per query: `python -m packbuild.localnames english-diff` names every feature of
every layer with Places through the engine, with `languages=["en"]`, over the 14 packs converted
to schema 3 with this commit's names table (placewise-data with decision 0001's audit of
2026-12-17), against the name release 2026.11.1 answers (its stored name). Each difference is
classed by the source of its new name. The full list, one row per feature with both names and
the new name's tag, kind, source and class, is placewise-data `research/english-names-0.3.0.tsv`.

Every difference follows the naming policy: CLDR `en` with the overrides for countries and
admin-1 (decision 0001), the ranking for the rest (naming.md, "Where names come from"), and the
English fallback (0056-0065):

| Class | Features | Rule | Examples |
|---|---|---|---|
| `english` | 14,381 | Wikidata's (13,751) or GeoNames' (630) English name, where the release had another, mostly local | Bosporus to Bosporus Strait, Bathurst Inlet to Kiluhiqtuq (Wikidata's label), airports' full names |
| `spelling` | 6,699 | the same name but for marks, case, apostrophes or punctuation | Muzaffarābād to Muzaffarabad, Gulf St Vincent to Gulf St. Vincent, M'Clure to M’Clure |
| `local` | 1,505 | no English name: the local name answers (resolution order) | Pilsen to Plzeň, Sorel-Tracy to Sorel |
| `cldr` | 989 | CLDR `en`, normalised (0001 rules 1, 3) | Lisboa to Lisbon, Wien to Vienna, Xizang to Tibet; Sao Tome and Principe to São Tomé and Príncipe, United States Virgin Islands to U.S. Virgin Islands, Saint Helena to Saint Helena, Ascension and Tristan da Cunha (CLDR 49's default) |
| `gazetteer` | 257 | Taiwan's MOI romanisations, Japan's MLIT N03 | Hsinchu to Hsinchu County |
| `fallback` | 133 | the English fallback's romanisation | Dovhopillya to Dovhopillia (`ua-national-2010`) |
| `naturalearth` | 109 | Natural Earth's English name (0001 rules 2b, 3) | Karlovarský to Karlovy Vary, Posavina to Posavina Canton |
| `curated` | 9 | an override or admin1.json row (0001 rules 2, 6) | Turkish Republic of Northern Cyprus to Northern Cyprus (0016), Wake Island to Spratly Islands (Natural Earth's error), Sea of Japan to Sea of Japan (East Sea) (0033), Distrito Federal to Mexico City |
| `pack` | 7 | the pack's own name, cleaned | a zero-width space dropped from two PAD-US names |

### Regressions found and fixed

The first build of the list held 24,505 differences, some of them against the policy. Fixed in the
names build and in placewise-data's curated rows; 417 features got the release's name back and 98
another one:

- **Pseudo-units named after their sovereign** (6). Natural Earth's Clipperton Island, Baikonur,
  Brazilian Island, Coral Sea Islands, Ashmore and Cartier Islands and Australian Indian Ocean
  Territories carry their sovereign's `iso2`, and the build keyed countries by it, so they took
  "France", "Kazakhstan" ... in every language. Countries are now keyed by their own `iso:` id
  (0001 rule 2b), and Natural Earth's countries are joined by `ADM0_A3` too.
- **Admin-1 English names from Wikidata before Natural Earth** (163, 112 of them back to the
  release's). Rule 3 says CLDR, else
  Natural Earth's `name_en`; the build ranked Wikidata's label above it ("Lima Department",
  "Prilep Municipality"). English now ranks Natural Earth first, with the world pack's guard (not
  a `name_en` two units of a country share, nor the country's name). Six of Natural Earth's names
  needed rows in `datasets/names/admin1.json`: Astana ("Nur-Sultan"), Saint George's and Saint
  Georges (both "Saint George"), Gaza Strip ("Gaza"), Eastern and Western Tobago (both "Tobago"),
  and Central Darfur (below).
- **CLDR names of another unit's code** (35). CLDR names a subdivision by its code; Natural Earth
  gives some units the wrong one. Central Darfur is coded SD-DE (East Darfur's), Posavina BA-SRP,
  and some 30 Ugandan districts carry their neighbour's code (Mityana's polygon was "Lyantonde").
  CLDR's `en` also calls UA-26 "Prykarpattia" and UA-68 "Khmelnychchyna", regions rather than
  the oblasts. CLDR's names now join a unit only if CLDR's English name is, or nearly is, one of
  its names from the other sources.
- **Wikidata items of another place** (219 features of the packs, whatever their English name).
  GeoNames links Blagoveshchensk
  (Bashkortostan) to Nizhnekamsk, dozens of Philippine towns to government agencies, Hunucmá to a
  person; Natural Earth gives the Leeward Islands the Windward Islands' item and Malabon
  Caloocan's. A linked item must now name the feature (naming.md).
- **The ocean halves** (4). Natural Earth links the North and South Atlantic and Pacific to the
  whole ocean's item: "On the Pacific Ocean" for a point in the South Pacific, 太平洋 in Chinese.
  Each half is now linked to its own item (placewise-data decision 0067: open-ocean names follow
  IHO S-23, which divides both oceans at the equator), so its names are the half's in every
  language ("North Pacific Ocean", as 2026.11.1 answered; 北太平洋); the whole ocean's English name
  stays an alias. The labels of the items linked since the build's Wikidata labels were archived
  (these four and 2,817 features of packs new in 2026.12) are a second locked lookup,
  `labels-more`.
- **Romanisations left in Cyrillic** (210 fallbacks, 138 of them back to the release's name).
  The Ukrainian scheme lacked `е`: "Zеlеnyi Hai" with two Cyrillic letters. A GeoNames name tagged pinyin but written in Han (巴蒂法 for Batifa,
  Iraq) was taken as a romanisation. Every scheme's alphabet is now tested to come out Latin.
- **Natural Earth `name_en` errors in admin-1 names** (34, found by the 2026.12 dry run's golden
  review of the 1,196 admin-1 units whose English name changed). Values cut off ("Plzeň-",
  "Kam", "of Bougainville", "Nacional"), cut to a word that no longer tells the unit apart
  ("North" for North Lebanon, "Ash Sharqiyah" for Ash Sharqiyah South), or naming another place
  (the UNDOF zone "Western al-Samadania", Bocas del Toro "comarca Ngäbe-Buglé", Genova
  "Liguria", Zasavska "Zagorje ob Savi", Prizren "Plužine", Khujand for Sughd). Rows in
  `datasets/names/admin1.json` (rule 2c) give 25 of them the release's name back and 9 a correct
  English one (Plzeň, Kampong Speu, Bougainville, Genoa, Sughd, City of London ...). The four
  contested Ukrainian units (Crimea, Luhans'k, Donets'k, Zaporizhzhya) keep the release's names,
  citing decision 0014: a contested name changes only by a decision.
- **Natural Earth populated places of another place** (31 places, 50 features with their
  world-towns outlines). Natural Earth's Veliko Tarnovo carries Gorna Oryahovitsa's GeoNames id,
  its Lalitpur Kirtipur's, its "Saudi Arabia" Ha'il's. A populated place now gives its names only
  if its English name resembles one of the feature's own (naming.md).

### Following the policy, flagged for the maintainer

- Côte d’Ivoire keeps CLDR's U+2019 until [0042] is approved (rule 1 folds it only then).
- CLDR 49 spells India's subdivisions under their 2023 codes with ISO's macrons: Chhattīsgarh,
  Telangāna, Uttarākhand, Dādra and Nagar Haveli and Damān and Diu. An override would be rule 2c.
- CLDR 49's default for SH is the whole territory, "Saint Helena, Ascension and Tristan da
  Cunha" (short form "St. Helena"); CV stays "Cape Verde" (0001's open question).
- Wikidata's English labels follow its editors: Nunavut's Inuktitut names (Kiluhiqtuq for
  Bathurst Inlet, Tasiujaq for Eclipse Sound), "Eskimo Lakes" for Husky Lakes.
- A GeoNames town linked to the county or district around it takes the unit's name (Xinyuan to
  Künes County, Shuangliao to Zhengjiatun); the names agree in the local script, so the check
  above keeps the link.

Decision: accepted as 0.3.0 data changes, under decision 0001 (proposed; its 2026-12-17 audit
records the fixes).

[0042]: https://github.com/amolvenkataraman/placewise-data/blob/main/decisions/0042-cote-d-ivoire.pkl

## `near=False` drops the water beside a point (#11)

With `near=False`, `Result.near` no longer lists the lakes, seas and rivers beside a point on land.
The engine skips those searches, which were the costliest per-point work left to `near=False`. A
point on the sea keeps its offshore-country entry. The water a point is on (`water`) and every
label are unchanged. The maintainer decided this on 2026-12-16, for UC1 (docs/use-cases.md,
"UC1 budgets").

- **Corpus.** The 1,326,079 queries of data 2026.11.1 (14 packs, inflated), at master (da580ea) and
  on this change. **120 records differ**, all `lookup_many` e2e queries with `near=False`. They lose
  123 water entries from `near`: 38 rivers, 25 seas, 21 bays, 20 lakes, 11 oceans, 4 channels, a
  gulf, a lagoon, a reservoir, a strait and one without a type. Examples: the Rhine at 0.24 km from
  (50.9375, 6.9603), San Francisco Bay at 4.3 km from (37.6155, -122.39). They are approved in
  `golden/approved-deviations.json` by field `near[]*` on `lookup_many` with `"near": false` (a
  filter added to the diff for it). Every other field and every query with `near` is unchanged.
  The speed-ups of the same work (border distances measured with cheaper bounds, one coast search
  per point at sea, the point-in-polygon bands at 4 bytes an edge, string tables read in place)
  change no answer.
- **Decision.** Accepted.

## Coordinate maths in geocoordinates (0.3.0, #44)

`placewise.geo`'s maths moves from NumPy to the geocoordinates crate, one family at a time. Each is
compared with `python -m placewise.tools.geodiff` over the 28,711 questions of
`golden/geo-before.jsonl.gz` (the answers at 6b6f861). `golden/geo-deviations.json` lists every class
of difference with its bound and an example, and who approved it: **a class nobody has approved blocks
the release** (`python -m placewise.tools.release`). The answers are now the same bits on every platform; NumPy's sines were each machine's own.

### Headings, destinations, points along and beside a path

| Change | Where |
|---|---|
| **`along_track` is signed**: negative when the closest point is behind point 1. It was never negative, so ahead and behind could not be told apart | `along_track` |
| A latitude beyond 90 degrees, or a NaN, answers NaN, as `haversine` does. It was a number without meaning | all but `equirectangular` |
| Points 1 and 2 in one place or exactly opposite fix no path: NaN | `cross_track`, `along_track` |
| One place written two ways (180 and -180, a pole at two longitudes) has heading 0, as the same numbers twice always had. It was the heading of rounding noise | `initial_bearing`, `final_bearing` (180) |
| From a pole, a heading is measured from the meridian of the longitude given, as `initial_bearing` measures it | `destination` |
| Between exactly opposite points one great circle is followed. The answer used to stay at an end | `along` |
| Up to 26 m lost within a millimetre of opposite, and 1 cm beside a pole, are right now | `midpoint`, `along_track`, `destination` |
| Rounding, under a micrometre | all |

### UTM, UPS and MGRS

| Change | Where |
|---|---|
| **UPS stops at the polar caps** (84 N, 80 S), where it is the standard grid. Elsewhere is a ValueError; it was computed anywhere, as GeographicLib does | `to_ups`, `from_ups`, `from_mgrs` (`YUB17770380`) |
| **MGRS references stop at 1 m**, 5 digits per axis. Up to 11 were read | `from_mgrs` |
| **A forced zone reaches 30 degrees** from its central meridian. Farther is a ValueError | `to_utm`, `from_utm` |
| A NaN or a latitude beyond 90 is a ValueError that names the point. It gave NaN, an IndexError or a zone of -1537228672809129271. In an array, one such point refuses the call, as `to_utm` already did for a polar one | all |
| A northing across the equator or the pole from its hemisphere is a ValueError | `from_utm` |
| A square that its zone cuts gives the centre of the part inside, which reads back as the same square | `from_mgrs` (`1NAA`) |
| A square outside its zone altogether is refused (`32XNJ`: Svalbard has no 32X) | `from_mgrs` |
| Error wording | `to_mgrs`, `from_mgrs` |
| Rounding, under 10 nanometres | all |

### ECEF, Web Mercator, tiles, geohashes and Plus Codes

| Change | Where |
|---|---|
| **Geohashes are 1 to 12 characters, zooms 0 to 30.** Beyond is a ValueError | `geohash_*`, `tile*`, `quadkey` |
| A latitude beyond 90 or a NaN is NaN where the answer is numbers, a ValueError where it is a code or a tile. Both gave garbage | all; Plus Codes clip latitude, as their specification has it |
| 180 is the place -180 is, and 181 is -179: their geohash, tile and map position. 181 was drawn off the map or in its last column | `geohash_encode`, `tile`, `to_web_mercator` |
| A tile that doesn't exist is a ValueError. It had bounds off the Earth and another tile's quadkey | `tile_bounds`, `quadkey` |
| Metres off the square map are NaN | `from_web_mercator` |
| A code shortens across the antimeridian too, and never to a bare `+`, which nothing can recover | `plus_codes.shorten` |
| A cell's edges are the decimals they stand for (21.246, not 21.245999999999995) | `plus_codes.decode` |
| A code naming no place on the globe is not valid, and spaces around a code are ignored | `plus_codes.is_valid`, `is_full`, `is_short` |
| Arrays of two dimensions keep their shape. They came back flat | `geohash_encode` |
| Error wording | all |
| Rounding, under 35 nanometres | ECEF, east-north-up, `aer`, Web Mercator |

### What stays in placewise

`geo.parse` reads map-site links and labelled text, which geocoordinates doesn't, and search asks
it about every query, where geocoordinates would read the airport codes BLR and YUL as map
references. It was already one Rust parser for every client. Over 1,716 texts (coordinates and the
searches of `search_quality_cases.json`) the two read 1,694 the same. `format_*`, `from_exif`,
`from_e7`, `validate`, `convert` and `compass` are text and tables, and use no sines. Polygons,
polylines and the sun are out of geocoordinates' scope.

### Lookups

**Lookups** change in one place: exactly at the South Pole the nearest airport is on the point itself
(NZSP, 0 km), and its heading is 0 (N) instead of rounding noise. That is 1,433 of the 1,323,319
golden queries, all at latitude -90; every other answer is the same.

## Postcodes near borders (0.3.0, #40)

The engine read the 8 postcode points nearest to a point and took the first of the point's own
country. Near a border all 8 can be the neighbour's, and the point then had no postcode. It now reads
on until it meets its country's nearest code within reach, which is what docs/postal.md says.

- **What differs.** 331 of the 1,323,319 golden queries gain a postcode, all along borders (Russia,
  Germany, Belarus, Brazil, Morocco near Ceuta ...). No postcode changes to
  another and none is lost; no other field differs.
- **Decision.** Approved by a maintainer (2026-12-19).

## Cities of Western Sahara (0.3.0, #35)

A city must be of the point's country. GeoNames codes every city of Western Sahara `EH`, so where a
view answers Morocco (the default view does, for the part Morocco administers: placewise-data
decision 0017) no point had a city. `EH` is an ISO 3166-1 code of disputed ground, not of a state, so
its cities now count as that ground's under every view (`consts::TERRITORY_CODES`). No other
claimant's cities do: on Woody Island that would name Vietnam's "Hoàng Sa" for "Sansha".

- **What differs.** 712 of the 1,323,319 golden queries, all in Western Sahara: 708 gain their city
  and locality (a point in Laayoune reads "Laayoune, Laâyoune - Boujdour - Sakia El Hamra, Morocco"),
  and 4 get the city that scores best, El Aargub, instead of the only one coded `MA`, Imlili. The city
  leaves `near`. Countries and regions don't change.
- **Decision.** Approved by a maintainer (2026-12-19).

## Postcodes of territories (0.3.0, #45)

French Guiana, Guadeloupe, Martinique, Réunion and Mayotte are answered as France, Svalbard as Norway,
Christmas Island and the Cocos Islands as Australia. GeoNames lists their postcodes under the
territory's own ISO code (GF, GP, MQ, RE, YT, SJ, CX, CC), so a lookup for France's found none.

- **What differs.** 622 of 1,326,079 golden queries gain a postcode (Cayenne reads 97300). None
  changes or loses one, and no other field differs.
- **Decision.** Approved by a maintainer (2026-12-19).

## Text that is no coordinate (0.3.0, #46)

`geo.parse` skipped the words of a text and read its digits: "SW1A 1AA" was (1, 1), "LONDON 1 2" was
(1, 2) and the Plus Code 87M2JJR7+2V was (87.03, 7.03).

- **What differs.** Text with a word a coordinate doesn't have raises `ValueError`. Hemisphere letters,
  `lat`, `lon`, `deg` and the like, `geo:` URIs and map links read as before.
- **Decision.** Approved by a maintainer (2026-12-19).

## Longitude 180 (0.3.0, #48)

- **What.** A lookup at longitude 180 answers as one at -180. They are one meridian but gave two
  answers at each of the ten latitudes tried: at 66.5° N "Offshore, 44 km NW of Эгвекинот" at 180
  and Chukotka at -180; at 52° N the time zones America/Anchorage and America/Adak. The result
  keeps the longitude asked for. No other longitude is touched.
- **Why.** The packs' outlines run from -180 to 180, and a point exactly on their eastern edge was
  outside them all. Area lookups already read 180 as -180 (`docs/area-lookup.md`).
- **Decision.** Approved by a maintainer (2026-12-20).

## Cities of a merged territory, Abyei and Scarborough Shoal, and cities before states (0.3.0, #48)

- **What.** Measured over CI's golden sample (71,519 queries on data 2026.11.1) against master
  before this work: 420 differ, all of them approved in `golden/approved-deviations.json`.
  - Where a view answers a territory as part of another country, its cities are its own (placewise-data
    0055): under `worldview="CN"` the New Territories answer Fanling, not Shenzhen, and Hong Kong,
    Macao and Taipei are found by their towns' outlines.
  - Abyei (0027) and Scarborough Shoal (0032) are in no country and flagged as disputed; Abyei is
    Sudan's under RU and CN, the shoal China's (Hainan) under CN.
  - A state found only by an alias or a former name comes after a city of that name
    ([search.md](search.md#ranking)): "Mysore", "Queens" (County Laois) and "Man" (Manitoba) of the
    2,930 searches.
- **Type-ahead over data 2026.12.** Five of the first answers kept for the admin 2 packs of #25
  ("Names in local languages (#14)" above) change with that release's names, the code being the
  same: "Sant" Santiago (it was San Miguel de Tucumán, by its airport's code), "O'" and "O'H" the
  O'Hare station (O'Higgins Park, Santiago), "Bengalo" Bengaluru (Bongalo, Saint Lucia) and "Gan"
  Gansu (Hithadhoo, by its airport's code).
- **Decision.** The worldview answers are approved decisions (0027, 0032, 0055). The search changes
  are for a maintainer to confirm.

## NumPy

- **Removed.** The NumPy engine: its containment, distances, point index and border correction,
  time zones, cities, naming, nearby, results and search (#4 to #8), and the store's archive and
  hashing code. In #9 the Python side also stopped decoding packs itself. Strings, points and
  boxes are read through the compiled reader. The name index's lookups go to the compiled search,
  and the last engine helpers were removed with their duplicate tests.
- **Kept as a required dependency.** Public APIs take and return arrays:
  - every `placewise.geo` function broadcasts over arrays;
  - `Track` and the `placewise.tracks`, `io` and `privacy` functions are array-based;
  - `lookup_many` takes arrays;
  - a pack layer's `column`, `lat`, `lon`, `bboxes`, `query` and `nearest` return them.

  The compiled module also takes NumPy arrays without copying them (`rust-numpy`). A NumPy-free
  core for `lookup` and `find` would need a second, list-based binding surface. That would help
  phones and the browser (UC2, UC4), whose packages have no NumPy, so it is proposed for 0.2.x and
  not part of this release.
- **packbuild and the pack writer** (`write_pack`, `_names/postings.py`, `_geometry/`) keep NumPy.
  They are build-time code.

## Speed and memory

`benchmarks/bench.py`, one thread, data 2026.11.1, Python 3.12, on a shared AMD Ryzen 7 7800X3D
(16 threads, 91 GB). Other jobs ran at the same time, with load averages of 6 to 11 noted in each
run's log. The world-only column is the bench run with only the world pack in its directory. Peak
RSS is the process's high-water mark at the end, after the 100k-point batches and the searches.

Columns: 0.1.0a2 from PyPI (the NumPy engine); master just before #6 (efa4ab5: Rust reading,
maths and search, the NumPy lookup); master after #8 (0f78a73: everything in Rust, before #9); and
0.2.0 (this release).

| All 14 packs | 0.1.0a2 | before #6 | after #8 | 0.2.0 |
|---|---|---|---|---|
| First lookup in a fresh process | 6.65 s | 1.44 s | 1.80 s | 1.39 s |
| Warm-up (first lookup of each sample set) | 22.5 s | 3.65 s | 3.50 s | 2.77 s |
| Single lookup, median / p95 / p99 | 5.55 / 8.91 / 12.1 ms | 1.11 / 1.51 / 1.76 ms | 0.45 / 0.57 / 0.70 ms | 0.47 / 0.62 / 0.74 ms |
| Batch, points near cities | 1,777 /s | 9,954 /s | 10,188 /s | 9,693 /s |
| Batch, near cities, `near=False` | 16,614 /s | 18,368 /s | 20,162 /s | 17,710 /s |
| Batch, uniform on the globe | 8,967 /s | 15,855 /s | 17,591 /s | 15,588 /s |
| Batch, usa, can and ind | 1,416 /s | 8,523 /s | 9,655 /s | 8,710 /s |
| `find`, median / p95 | 1.60 / 9.52 ms | 0.67 / 2.50 ms | 0.69 / 2.16 ms | 0.71 / 2.22 ms |
| `suggest`, median / p95 | 4.39 / 18.3 ms | 1.56 / 3.98 ms | 1.53 / 3.69 ms | 1.68 / 3.65 ms |
| Peak RSS | 6,068 MB | 2,851 MB | 3,301 MB | **2,528 MB** |
| Anonymous memory at the end | 3,916 MB | 2,207 MB | 2,625 MB | 1,877 MB |

| World pack only | 0.1.0a2 | before #6 | after #8 | 0.2.0 |
|---|---|---|---|---|
| First lookup | 0.33 s | 0.13 s | 0.12 s | 0.06 s |
| Single lookup, median / p95 | 1.49 / 2.36 ms | 0.45 / 0.60 ms | 0.037 / 0.062 ms | 0.039 / 0.058 ms |
| Batch, uniform on the globe | 50,330 /s | 37,649 /s | 45,917 /s | 41,950 /s |
| Batch, near cities | 22,004 /s | 29,835 /s | 23,886 /s | 32,227 /s |
| Peak RSS | 907 MB | 507 MB | 572 MB | **467 MB** |

The batch rates move by about 10% between runs on this shared machine, so the differences between
the last three columns are within noise; memory and first lookups are not. Earlier runs of the
same code gave 1.56 to 1.66 s for the first lookup before #6, and 1.87 to 1.90 s after #8.

Against the budgets of `docs/use-cases.md` (all 14 packs unless noted):

| Budget | Target | 0.2.0 | |
|---|---|---|---|
| UC1 throughput, all fields | ≥ 50,000 points/s per core | 9,700 to 15,600 | not met (0.3.0) |
| UC1 throughput, `near=False` | ≥ 500,000 points/s per core | 17,700 to 22,300 | not met (0.3.0) |
| UC1 a batch of any size in ≤ 2 GB | 2 GB | 2.5 GB peak after 100k-point batches | not met; 0.6 GB nearer |
| UC2 first lookup after opening (world pack only) | ≤ 150 ms | 60 ms | met on a desktop |
| UC2 memory, world-admin + one country | ≤ 100 MB | 467 MB with the world pack | not met (needs #16) |
| UC3 cold start to first answer | ≤ 1 s | 1.39 s (0.06 s world only) | not met |
| UC3 single lookup | p50 ≤ 2 ms, p99 ≤ 20 ms | 0.47 / 0.74 ms | met |
| UC3 resident memory, all packs | ≤ 1 GB | 2.5 GB | not met |
| UC4 (wasm) | | not built yet (#17) | |

The budgets are 0.3.0's targets (epic #19); 0.2.0 is the same engine, ported. The large remaining
gaps (throughput, memory) are the prebuilt indexes and memory-mapped packs of the pack format v3
work, not the port.

## The memory regression of #6, and its fix

#6 raised peak memory with every pack from 2.85 GB to 3.30 GB, and the first lookup from 1.56 s
to 1.90 s. #9 found two causes, both in Rust: the strings the Python side still decoded were a
small part (about 70 MB).

- **The engine decoded a layer's whole string table once per string field it read**, as a `String`
  per string. That came to 350 to 430 MB over all packs (world-postal alone has 913,000 strings). Each layer's table is now decoded once into one buffer with one offset per
  string, and each field keeps only its codes.
- **Distances to borders kept every vertex of a layer** (24 bytes each, as a unit vector) in one
  tree, built on the first question about any feature. The country packs' rules ask about one
  feature per point. Each feature's tree is now built the first time a distance to it is asked.
  Questions about every feature read a layer tree that holds only the features' caps, and descend
  into a feature's own tree when its cap could hold an answer. With every pack, 1,054 MB of these
  trees were built by 20,000 populated and 20,000 uniform points, and the process held 2,286 MB
  after them; with the trees per feature it holds 1,653 MB, and 489 MB instead of 1,233 MB after
  the first lookup.
- **Python** read `strings.bin` into memory per layer and converted whole point layers to float64
  to make a few Places. It now reads single rows through the compiled reader: Python's own
  allocations fell from 121 to 56 MB.

The first lookup is faster for the same reason: it builds only the trees of the features near the
point. Of the remaining 1.4 s with every pack, about a third is the park names folded in Python for
the engine (`engine/_nearby/parks.py`; in the engine itself since 0.3.0), and most of the rest is the layer trees of the water and
park layers, which `near` asks about every feature of; with `near=False` the first lookup takes
0.83 s. Both move to build time with the prebuilt indexes of pack format v3 (0.3.0).
