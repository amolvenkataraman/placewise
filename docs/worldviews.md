# Worldviews

Where borders are disputed, which country a point is in depends on who you ask. placewise answers
**de facto** by default (who administers the ground) and lets the caller, or the operator, choose
another view. Nothing here is an official determination of any territory's status
([DISCLAIMER.md](../DISCLAIMER.md)).

```python
import placewise

r = placewise.lookup(35.9208, 74.3089, worldview="IN")   # Gilgit, in India's view
r.label                                                   # "Gilgit, Ladakh, India"
r.disputed.name, r.disputed.applied_view                  # "Gilgit-Baltistan", "IN"
r.disputed.decision, r.sources["worldview"]               # "0008", "world/worldview:0008"

placewise.lookup(22.2793, 114.1628).country.name          # "Hong Kong"
r = placewise.lookup(22.2793, 114.1628, worldview="CN")
r.label, r.admin1.id, r.admin2.name                       # "Hong Kong, China", "iso:CN-HK", "Central and Western"
```

## Orders

A worldview is an ordered list, read left to right per point (`WorldviewSettings.order`, the
`worldview=` argument, `?worldview=IN,de_facto` on the server):

- `de_facto`: who administers the ground;
- `disputed`: no country if the point is in a disputed area; otherwise the next entry;
- a view code (`IN`, `CN`, `US` ...; ISO alpha-3 such as `IND` works too): that view's answer.

The default order is `de_facto`; the operator chooses no names. A view the tables don't have warns
once (`UserWarning`) with the list of views they have, and is skipped. With the operator's lock
(`[worldview] lock = true`), per-call and per-request orders are ignored (or refused with
`conflict = "reject"`); `Disputed.locked` says so.

The views are Natural Earth's 31 points of view (AR BD BR CN DE EG ES FR GB GR ID IL IN IT JP KO MA
NL NP PK PL PS PT RU SA SE TR TW UA US VN), the view codes of placewise-data's decision register.

**No UN or World Bank view.** Natural Earth also has `UN` and `WB` columns, but they are empty:
every row is its own country, so a "UN view" would only repeat de facto under another name and
claim a position the UN never took. They are dropped from 0.3.0 for good (the maintainer's
decision; revisit if asked): the decision register has no such views, the worldview tables carry
none, so `Worldviews.available`, the warning listing the views a pack has and the Sandbox's view
switcher never list them; settings and server requests asking for `UN` or `WB` are refused
(`ValueError`, HTTP 400) rather than silently answered de facto
(`placewise.constants.worldviews.DROPPED_VIEWS`); and the golden corpus no longer asks them.

## Where the answers come from: the worldview tables

What each view answers is data, not code: placewise-data's **worldview dataset**
(`datasets/worldviews`, CC BY 4.0, placewise-data#8), compiled into **worldview tables**
(docs/pack-format.md, "Worldview tables"). Every entry names the record of placewise-data's
decision register (`decisions/`) that governs it.

- A schema-3 world pack carries the tables about its own features (`packbuild.pack3 convert`
  compiles them from the dataset; `--no-worldviews` leaves them out).
- The engine carries a copy compiled into it (`crates/placewise-engine/data/worldviews.pw`, 31 KB;
  `python -m packbuild.worldviews builtin` regenerates it, and an e2e test checks it is the
  dataset's, byte for byte). It answers for packs without tables (schema 2, the Sandbox's). The two
  give the same answers: over the golden corpus (1,326,979 queries), schema-2 packs with the
  built-in tables and `.pw` packs with their own differ in no record.
- A world the built-in tables know nothing of (a synthetic or custom world pack) answers from its
  own Natural Earth columns (`adm0_a3_<view>`), as before, untraced.

The tables say, per feature (a countries row, one of Natural Earth's 99 disputed areas, an admin-1
row) and per view:

| Role | Meaning |
|---|---|
| `country` | the country (a countries row) |
| `suppress` | no country (Bir Tawil; the Southern Patagonian Ice Field) |
| `admin1` | the admin-1: an admin-1 row, a unit only the view has (`iso:CN-HK` Hong Kong, `iso:CN-MO`, `iso:CN-TW`, `iso:RS-KM`, `iso:NP-P7`), or none. A unit named as a country (Taiwan, Hong Kong, Macao under CN) has that country's names in every language, with names tables (台灣, 香港, 澳門 in `zh-Hant`); the others are named in English |
| `demote` | the admin-1 polygon becomes the admin-2 (Kinmen under the views giving China: Fujian / Kinmen) |
| `disputed` | whether the feature is flagged (`Result.disputed`) |
| `claimant` | who claims it |

and, per view, names: of disputed areas (`Disputed.name`) and of water bodies (`Result.water`,
`near`). A feature without entries is itself in every view. A view without entries for a feature
answers as de facto.

**Precedence per point.** The admin-1 row's entries when the tables have some (Crimea, the
occupied oblasts, Kinmen), else the disputed area's (Natural Earth's 99), else the countries row's
(Hong Kong, Taiwan, Kosovo, Northern Cyprus, Somaliland, the pseudo-units). An area's de facto
holder overrides the country polygon (Siachen Glacier answers India; Guantánamo the United States;
Baikonur Kazakhstan). Natural Earth's pseudo-units (`ne:KAS`, `ne:USG` ...) never appear in
answers when the tables answer them.

**`disputed`.** Every Natural Earth disputed area is flagged in every view, whoever holds it
(0003); an admin-1 the tables flag is too (Russian-occupied Donetsk, Luhansk, Zaporizhzhia,
Kherson; Crimea and Sevastopol). `Disputed` carries the name in the applied view, the claimants,
who administers it (`None` for nobody), the view applied, each view's country (`views`), each
view's name (`names`, `de_facto` the default) and `decision`, the register's id governing it. A
view's claim on a whole country is no dispute (Barbados, which Natural Earth's AR column gives to
Uruguay, is Barbados and not flagged, 0051), though the answer is still traced
(`sources["worldview"]`).

**Water names.** Contested water bodies are dual-named by default ("Sea of Japan (East Sea)",
"Persian Gulf (Arabian Gulf)", 0033, 0034); under a view with its own name, that name, the others
kept as aliases ("East Sea" under KO, "Gulf of America" under US, 0035). The view whose names
apply is the first of the order the tables know (`de_facto` first: the defaults).

**A view's names in its own languages.** Where the view's government names the place in its own
language (its first, `datasets/languages/world.json`), the tables carry that name too, citing the
decision of the English one (placewise-data `datasets/worldviews/names.json`, `languages`):
동해 under KO (0033), 日本海 under JP, الخليج العربي under SA, PS, EG and MA (0034), 藏南 under
CN (0012), 钓鱼岛 under CN and 釣魚臺列嶼 under TW (0029), 竹島 (0030) and 北方領土 (0031) under JP,
the Spratly and Paracel Islands under CN, TW and VN and 黄岩岛 under CN (0032), Islas Malvinas
under AR (0024). Each cites its government's own page. The water body's Place and the disputed
area's name (`Disputed.name`) follow the query's languages over them like any other name
(docs/naming.md): 동해 under KO with `languages=["ko"]`, 藏南 under CN with `["zh-Hans"]` or the
default `local` there, the view's English name for any other language ("East Sea" under KO with
`["ja"]`). Only the languages asked for match, not the local languages again: a view's name
written for its government is not the place's local name. Views whose government has no other
name keep the English one in every language ("Gulf of America" under US with `["es"]`, as the US
government's Spanish pages are not cited).

**Tracing.** `Result.sources["worldview"]` is `"<pack>/worldview:<decision>"` whenever the tables
decided anything about the answer (the feature deciding the country and admin-1, or the water body
the point is on); `Disputed.decision` names it for a flagged point. Every contested string an
answer carries comes from an entry naming its decision; the release gate below refuses tables
whose decisions are not approved.

## The TW view

Revised at the maintainer's direction on 2026-12-16 (placewise-data decision 0051, proposed):
**the TW view is de facto outside Taiwan.** Natural Earth's TW column reads the Republic of China's
constitutional claim and so put all of mainland China, Aksai Chin and the areas China claims from
India and Bhutan in Taiwan; placewise answers them as who holds the ground. A point in Beijing under
TW is China / Beijing, not flagged, as by default.

- **Kept as Taiwan's** (the places the ROC holds or presses its claim to in practice, as the dataset
  had them; the maintainer endorsed keeping the ROC's claims on 2026-12-17, 0051 still formally
  proposed until the freeze): Taiwan itself with Penghu, Kinmen (`iso:TW-KIN`), Matsu (`iso:TW-LIE`) and Pratas; the
  Spratly Islands and the Paracel Islands, Taiwan / Kaohsiung, named Nansha and Xisha Islands
  (0032); the Diaoyutai Islands, Taiwan / Yilan (0029); and their waters (0052: the South China
  Sea's overlapping claims, the Senkaku waters).
- **Now de facto under TW** (each recorded with Natural Earth's code, `ne`, and decision 0051):
  mainland China (was Taiwan); Aksai Chin and the Shaksgam Valley (China, were Taiwan); Arunachal
  Pradesh, Demchok and the Samdu, Tirpani and Bara Hotii valleys (India, were Taiwan); Bhutan's
  northwest valleys and the Chumbi salient (Bhutan, were Taiwan). The rule covers third-party
  disputes as well, which Natural Earth's TW column gave to a claimant: Crimea and Sevastopol
  (Russia, were Ukraine), the Golan Heights and Shebaa Farms (Israel, were Syria and Lebanon), the
  part of Western Sahara west of the berm (Morocco, was the SADR), Northern Cyprus (itself, was
  Cyprus), the Ilemi Triangle (Kenya, was South Sudan) and the southern Kuril Islands (Russia, were
  Japan). 0051 asks the maintainer whether those third-party disputes should keep Natural Earth's
  column instead.
- **China's name.** Under TW the country is named by its official long form, "People's Republic
  of China", not "China", in every language a citable official form exists for: the forms the PRC
  registered with the UN (UNGEGN's dashboard, "UN terms") and Wikidata's official name (P1448,
  Q148, archived), without the article. China's admin-1 units keep their names.

  | Tag | Name | Source |
  |---|---|---|
  | `en` | People's Republic of China | UN, Wikidata |
  | `zh-Hant` | 中華人民共和國 | Wikidata |
  | `zh-Hans` | 中华人民共和国 | UN, Wikidata |
  | `ar` | جمهورية الصين الشعبية | UN |
  | `es` | República Popular China | UN, Wikidata |
  | `fr` | République populaire de Chine | UN, Wikidata |
  | `ru` | Китайская Народная Республика | UN, Wikidata |
  | `id` | Republik Rakyat Tiongkok | Wikidata |
  | `it` | Repubblica Popolare Cinese | Wikidata |
  | `nan-Latn-tailo` | Tiong-huâ-jîn-bîn-kiōng-hô-kok | Wikidata |
  | `pt` | República Popular da China | Wikidata |
  | `sr`, `sr-Cyrl` | Народна Република Кина | Wikidata |
  | `uk` | Китайська Народна Республіка | Wikidata |
  | `vi` | Cộng hòa Nhân dân Trung Hoa | Wikidata |

  The name follows the query's languages like any other (docs/naming.md): it replaces the
  countries layer's display name of the same tag and of that tag's regions (`zh-Hant-TW`,
  `en-GB`), not another script's (`sr-Latn` stays "Kina"). `Place.name`, `name_en`, `names` (the
  view's names first, kind `official`, source `worldview`) and the label carry it:

  ```python
  placewise.lookup(39.9042, 116.4074, worldview="TW", languages=["en"]).label          # "Beijing, People's Republic of China"
  placewise.lookup(39.9042, 116.4074, worldview="TW", languages=["zh-Hant"]).label     # "北京市, 中華人民共和國"
  ```

  The other languages placewise names China in (440 tags, `de`, `ja` and `ko` among them) have no
  cited official form and keep their usual name; 0051 asks the maintainer whether to add another
  source. Without names tables (schema-2 packs) the country is named in English. The view whose
  names apply is the first of the order the tables know, as for water bodies.

## What the tables change from 0.2

The register's proposed calls, applied (golden diff: [deviations.md](deviations.md#worldview-20-20)):

- India's disputed areas are flagged like everyone's (0003): Jammu and Kashmir, Arunachal
  Pradesh, Siachen Glacier, Demchok, Kalapani, Junagadh ...; the IN view has no
  "Pakistan-occupied Kashmir" (0009: a characterising term, 0001 rule 7).
- Hong Kong and Macau under CN are China's admin-1 units Hong Kong and Macau (0005, 0006), Hong
  Kong's district the admin-2; Taiwan under the views giving China is `iso:CN-TW`, Kinmen Fujian
  with Kinmen as the admin-2 (0004). A view that merges a whole country or territory into another
  moves its country and admin-1 only (0055): the city and the locality are what the
  default view answers (postal codes follow the country reported, [postal.md](postal.md)), so Sheung Shui under CN is "Fanling, Hong Kong, China", not Shenzhen's. The
  engine reads this from the tables (the view's entry for the whole unit), for Kosovo under the
  views giving it to Serbia as for Hong Kong.
- Crimea stays Russia de facto, flagged (0014); the occupied oblasts stay Ukraine, flagged, and
  Russia's under RU with no admin-1.
- Natural Earth's abbreviations give way to the dataset's names (Falkland Islands, Spratly Islands,
  Southern Kuril Islands, Senkaku Islands; per view: Malvinas Islands under AR, Diaoyu Islands
  under CN, Takeshima under JP, Nansha and Truong Sa Islands).
- Natural Earth's pseudo-units answer as who holds the ground (0049): Guantánamo the United States,
  Baikonur Kazakhstan, Serranilla and Bajo Nuevo Colombia, Abyei and Scarborough Shoal
  nobody (0027, 0032: no country, flagged; China's under CN, as China / Hainan, and Abyei Sudan's
  under RU and CN), the Spratly Islands nobody de facto.
- Views the register gives otherwise than Natural Earth: US: Western Sahara Morocco (0017); IL:
  Somaliland its own country (0021); GB: Kosovo (0015); the views giving a disputed area to a
  claimant give it no admin-1 unless the dataset names one.

## India's view with the India pack

With the India pack installed, PIN areas give the state in India's view too (they follow India's
official boundary). The pack cuts PIN areas, and its states and districts, along Natural Earth's de
facto borders; the pieces flagged `india_view_only` (ground only India's view puts in India:
Gilgit-Baltistan, the part of Kashmir Pakistan administers, Aksai Chin, the Shaksgam valley) answer
only when the IN view decided the country. Units the dataset answers as India de facto (Siachen
Glacier) are not cut.

## The dataset and its checks

`packbuild.worldviews` reads and checks the dataset:

    uv run python -m packbuild.worldviews check                       # structure, register
    uv run python -m packbuild.worldviews check --world-pack DIR --water-pack DIR   # pack ids, NE columns
    uv run python -m packbuild.worldviews builtin                     # regenerate the built-in tables
    uv run python -m packbuild.worldviews gate                        # may placewise be released?

`check` fails on a view code the register doesn't list, a decision id it doesn't hold (or a record
that doesn't pin the file citing it), and an id the packs don't carry. With Natural Earth's files
(the raw archive's, `$PACKBUILD_ARCHIVE`, or `--natural-earth COUNTRIES_SHP DISPUTED_SHP`) it also
fails on an `ne_name` that is not Natural Earth's own name of its row
(`packbuild.worldviews.ne_names`: `NAME`, `NAME_LONG`, `ADMIN` ...; `NAME_EN` only where it shares a
word with them, since it called the Spratly Islands unit `PGA` "Wake Island"; an area's
`BRK_NAME`).

## The release gate

A release refuses worldview tables applying a decision that is not approved (or expired, or unknown
to the register), and tables compiled from other dataset files than the register's checkout
(`packbuild.decisions.table_problems`): a schema-3 pack's in a pack release (`packbuild.release
--pw`), and the built-in tables in a package release (`python -m packbuild.worldviews gate`, a job
the wheels workflow's `publish` needs). Every decision the tables apply is proposed today, so both
refuse until they are approved.

## Matsu and Kinmen

Natural Earth draws Kinmen (`iso:TW-KIN`, without Wuqiu) but no Matsu land at all. The world
build takes both from a built `twn` pack, NLSC's county outlines (`packbuild.offshore_islands`,
`python -m packbuild.world --twn-pack <twn .pw>`): Lienchiang becomes Taiwan's admin-1 `iso:TW-LIE`
(and part of Taiwan's countries polygon), and Kinmen gains the islands Natural Earth lacks. The
build refuses an outline inside another country's polygon. The dataset lists `iso:TW-LIE` as it
lists Kinmen (0004): de facto Taiwan / Lienchiang; under the views giving China, China / Fujian
with Lienchiang (Kinmen) as the admin-2. Under such a view the demoted county is the admin-2
before an admin-2 pack's or the `twn` pack's township; de facto, the township is.

## Per-view expectations

`tests/e2e/worldview_quicklinks.json` holds, for every Sandbox quick-link point (62), what each
view answers, and both `tests/e2e/test_e2e_worldview_quicklinks.py` (CI's e2e job) and the
Sandbox's quick-link spec (CI's `sandbox-quicklinks` job) check it. Per point:

- `answers`: each view's country and its name, admin-1, admin-2, disputed name and decision, water
  name, worldview decision and English label (the de facto answer, and per view only what
  differs); every contested answer names a decision;
- `decisions`: per view, every decision of placewise-data's register the answer rests on (the
  worldview rule, the disputed area's, and the records of the names it shows), so each expectation
  that depends on a proposed decision is tied to its id; the e2e job checks them against
  placewise-data's main and that each is in the register;
- `names`: the names shown in the languages of the view's government and of the answering country
  (`datasets/languages/world.json`), for de facto and the views that differ. They need the names
  packs (data 2026.12), so they are checked only with `E2E_NAMES_PACKS_DIR`, not
  in CI.

A point two kinds of world pack answer differently has an entry for each: data 2026.12's under its
name, an older one's beside it. Matsu has Lienchiang since 2026.12 ("... (world without
iso:TW-LIE)" before); elsewhere the English label does, as the older packs store one name per place
("... (world without names tables)").

### Traceability of contested strings

Every contested string the engine can emit traces to a decision record of placewise-data's
register: `python -m packbuild.worldviews trace` (CI's e2e job, over placewise-data's main) lists
the view-specific names, dual water names, contested assignments, the TW/CN renames, label
overrides and the names and aliases of contested places in the other name files, placewise's
override rules and its country table, each with the decision it cites, and fails on any citing
none or an id the register lacks (`--list` prints them all; `packbuild/worldviews/trace.py` says
what counts as contested). It never invents a decision: an untraced string is for the maintainer,
with a proposed record drafted where one is plainly missing (as 0066, the country table's aliases,
was).

`tests/e2e/test_e2e_china_family.py` holds the China family's boundaries (#24): points on both
sides of Shenzhen-Hong Kong and Zhuhai-Macao, Xiamen and Kinmen, Fuzhou and Matsu, Taipei and
Beijing, each with its default and CN answer (country, admin-1, label), over the world pack alone
and with the `chn`, `hkg` and `twn` packs. Under TW each answers as the default view does, with
China named "People's Republic of China" (中華人民共和國 with `languages=["zh-Hant"]`, over a world
pack with names tables); Aksai Chin and Shaksgam answer China under TW, flagged (0010). The ROC's
claims TW keeps (0051) answer Taiwan under TW: Woody Island (Paracels) and Taiping Island
(Spratlys) Taiwan / Kaohsiung, named Xisha and Nansha Islands (0032), and Uotsuri Taiwan / Yilan,
named the Diaoyutai Islands (0029); not Taiwan by default or under CN. Under CN, Taiwan's, Hong
Kong's and Macao's admin-1 unit carries the place's names (`zh-Hant`, `zh-Hans`, `en`). The
city and locality of a point there are the default view's (0055, below): Sheung Shui is "Fanling,
Hong Kong, China".

## Known gaps

- **Matsu before data 2026.12.** Natural Earth 1:10m draws no Matsu islands (Lienchiang County),
  so over the 2026.11 world pack they answer China from the mainland's territorial waters. From
  data 2026.12 the world pack draws them (below), and they answer as 0004 decides.
- **Maritime areas.** The dataset's 29 sea and island disputes with their Marine Regions EEZ
  polygons (0052) are not yet a pack layer; a point at sea answers its water body and the nearest
  country, as before.
- **Search.** The names of a view are labels; search by them (aliases per view) is #14's.
