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
Natural Earth's `UN` and `WB` columns are not views of the register and are no longer offered.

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
| `admin1` | the admin-1: an admin-1 row, a unit only the view has (`iso:CN-HK` Hong Kong, `iso:CN-MO`, `iso:CN-TW`, `iso:RS-KM`, `iso:NP-P7`), or none |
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
view's claim on a whole country is no dispute (Beijing under TW: China, not flagged), though the
answer is still traced (`sources["worldview"]`).

**Water names.** Contested water bodies are dual-named by default ("Sea of Japan (East Sea)",
"Persian Gulf (Arabian Gulf)", 0033, 0034); under a view with its own name, that name, the others
kept as aliases ("East Sea" under KO, "Gulf of America" under US, 0035). The view whose names
apply is the first of the order the tables know (`de_facto` first: the defaults).

**Tracing.** `Result.sources["worldview"]` is `"<pack>/worldview:<decision>"` whenever the tables
decided anything about the answer (the feature deciding the country and admin-1, or the water body
the point is on); `Disputed.decision` names it for a flagged point. Every contested string an
answer carries comes from an entry naming its decision; the release gate below refuses tables
whose decisions are not approved.

## What the tables change from 0.2

The register's proposed calls, applied (golden diff: [deviations.md](deviations.md#worldview-20-20)):

- India's disputed areas are flagged like everyone's (0003): Jammu and Kashmir, Arunachal
  Pradesh, Siachen Glacier, Demchok, Kalapani, Junagadh ...; the IN view has no
  "Pakistan-occupied Kashmir" (0009: a characterising term, 0001 rule 7).
- Hong Kong and Macau under CN are China's admin-1 units Hong Kong and Macau (0005, 0006), Hong
  Kong's district the admin-2; Taiwan under the views giving China is `iso:CN-TW`, Kinmen Fujian
  with Kinmen as the admin-2 (0004).
- Crimea stays Russia de facto, flagged (0014); the occupied oblasts stay Ukraine, flagged, and
  Russia's under RU with no admin-1.
- Natural Earth's abbreviations give way to the dataset's names (Falkland Islands, Spratly Islands,
  Southern Kuril Islands, Senkaku Islands; per view: Malvinas Islands under AR, Diaoyu Islands
  under CN, Takeshima under JP, Nansha and Truong Sa Islands).
- Natural Earth's pseudo-units answer as who holds the ground (0049): Guantánamo the United States,
  Baikonur Kazakhstan, Serranilla and Bajo Nuevo Colombia, Scarborough Shoal China, the Spratly
  Islands nobody de facto.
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

`tests/e2e/test_e2e_worldview_quicklinks.py` holds, for every Sandbox quick-link point (62), each
view's country, admin-1, admin-2, disputed name and decision, and water name
(`worldview_quicklinks.json`: the de facto answer, and per view only what differs), and checks that
every contested answer names a decision. Matsu has an entry per kind of world pack: with
Lienchiang (data 2026.12) and without it (2026.11, which CI's e2e job uses).

## Known gaps

- **Matsu before data 2026.12.** Natural Earth 1:10m draws no Matsu islands (Lienchiang County),
  so over the 2026.11 world pack they answer China from the mainland's territorial waters. From
  data 2026.12 the world pack draws them (below), and they answer as 0004 decides.
- **Maritime areas.** The dataset's 29 sea and island disputes with their Marine Regions EEZ
  polygons (0052) are not yet a pack layer; a point at sea answers its water body and the nearest
  country, as before.
- **Search.** The names of a view are labels; search by them (aliases per view) is #14's.
