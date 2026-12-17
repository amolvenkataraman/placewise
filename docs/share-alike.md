# Share-alike packs (OpenStreetMap, ODbL): opt-in

placewise's packs are attribution-only by default: every source's only condition is credit (and
notices), so you can use, bundle and redistribute them in anything. Where no attribution-only source
has a country's admin 2 or admin 3, **OpenStreetMap** usually does. Its data is under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/), which is
share-alike, so placewise ships it **in separate `-sa` packs that are used only when you opt in**.
Nothing is ODbL by default.

Decided by the maintainer on 2026-12-16 (placewise-data#10). The analysis behind every line here is
placewise-data's [`research/osm-sa-study.md`](https://github.com/amolvenkataraman/placewise-data/blob/main/research/osm-sa-study.md)
(what OSM adds, and the rule) and [`research/licences/ODbL-1.0.md`](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/ODbL-1.0.md)
("How ODbL applies to placewise"). It is not legal advice.

## Opting in

One setting, the same everywhere, default off:

| Where | How |
|---|---|
| `placewise.toml` | `[data]` `share_alike = true` |
| environment | `PLACEWISE_DATA_SHARE_ALIKE=1` |
| command line | `placewise data share-alike on` (and `off`); `placewise data install --share-alike <pack>` |
| Python | `Geocoder(settings=placewise.load_settings(data_share_alike=True))`, or any of the above |
| npm `placewise` | `openPacks(packs, { shareAlike: true })`, `connect({ shareAlike: true })` |

With it off, placewise never downloads a `-sa` pack (auto mode, `placewise data plan`), refuses to
install one by name, and refuses to open one handed to it (with an error naming the setting), so an
installed `-sa` pack from an earlier opt-in is ignored rather than used. With it on, the store and
the resolver treat `-sa` packs like any other country pack: auto mode fetches the ones your points
need, and `placewise data install chn-sa` works.

## What they add

The rule (moderate): OpenStreetMap at admin level L in country C when no attribution-only source has
or is planned to have L for C, OSM adds at least 50% of C's people and at least 250,000 people at L,
and its units agree with a national reference for at least 90% of people (or, with no reference,
cover at least 90% of C's people themselves). Applied on 2026-12-16 to the 28 countries the study
measured, with COD-AB's CHN, CUB, MAR and TJK signed off:

| Country | OpenStreetMap level | Result field |
|---|---|---|
| China | counties (county-level divisions) | `admin3` (admin 2 stays COD-AB's prefectures) |
| India | districts and tehsils | `admin2` (replacing `ind`'s India Post districts), `admin3` |
| Russia | municipal districts and urban okrugs, the federal cities' okrugs standing in | `admin2` |
| Iran, Algeria, Israel, Jordan, Albania | admin 2 and admin 3 | `admin2`, `admin3` |
| Morocco | communes | `admin3` (admin 2 stays COD-AB's provinces) |
| Hong Kong, Macao, Kosovo, Nicaragua | districts, parishes, municipalities | `admin2` |

Taiwan is not among them (NLSC's townships and villages are attribution-only, in `twn`), nor are the
countries where OpenStreetMap covers too little (the UAE, Georgia, Turkmenistan, Palestine).

Of the world's people, an admin 2 unit answers for 94.5% without them and 98.5% with them; an admin
3 unit for 0.8% and 37.9% (placewise-data `research/osm-sa-study.md`, "Decision"). Their places
have no LGD, state or other official codes, only OpenStreetMap's relation id (`osm:r<id>`).

**India.** The attribution-only `ind` pack's districts are India Post's directory (May 2024), which
files the 56 districts created since under the district they were carved from: a point in one
answers its parent district (46.6 million people, a documented gap,
placewise-data `research/ind-new-districts-profile.md`). `ind-sa` carries OpenStreetMap's whole
current set of Indian districts (never only the 56: a layer that fills only another layer's gaps
would arguably make that layer share-alike too), so with the setting on, every Indian point's
`admin2` is OpenStreetMap's. Without it nothing changes.

**Worldviews.** Answers from `-sa` packs go through the worldview tables like any other: each unit
belongs to the country placewise answers de facto where it lies, and in a disputed area it answers
only while the view reports that country (Crimea's Russian municipal units answer by default and
not under the UA view; OpenStreetMap's units claimed by another country, such as Crimea's Ukrainian
raions in Russia's extract, are left out of the packs).

**In a Result.** `admin3` is a new field (`None` without a `-sa` pack). A field answered from a `-sa`
pack names its layer in `sources` as every field does (`"admin2": "rus-sa/admin2:polygon"`), its
Place's `source` is `openstreetmap`, and the Result's `sources["licence"]` is `ODbL-1.0`.
`placewise.attribution.credits(results)` gives the credit lines a set of answers needs, so an app
can credit OpenStreetMap only when its data was used.

## Your duties when you use them

Duties under the ODbL follow what you *do*, not what you install. In short:

| You | You owe | When |
|---|---|---|
| use placewise privately or inside your organisation (scripts, research, internal services) | nothing | never (ODbL "Publicly" and 4.5(c)) |
| publish a dataset geocoded with placewise (your points with names and ids added) | nothing, as long as it holds names and ids and is not a systematic extraction (the OSMF Geocoding Guideline) | on publication |
| publish maps, charts or other works made from answers | the credit: "© OpenStreetMap contributors" (or the 4.3 notice below), linked to https://www.openstreetmap.org/copyright | on publication |
| run a public server, website or app that answers from a `-sa` pack | the credit, next to the answers or on an about or start-up screen; the pack you run must stay ODbL and be offered (for an unmodified pack, a link to its release asset) | while it is public |
| bundle a `-sa` pack in an app or redistribute it | the ODbL's name and URI and "© OpenStreetMap contributors" in the app's licences screen; offer the pack (a link to the free release asset); if the store wraps the app in DRM, keep an unrestricted copy available (4.7(b)) | on distribution |
| modify a `-sa` pack or merge other data into it, then use it publicly | share-alike on the result, including what you merged in, and offer the modified pack | on public use |

The ODbL 4.3 example notice: *"Contains information from OpenStreetMap, which is made available here
under the Open Database License (ODbL)"*, with links to the licence and to
https://www.openstreetmap.org/copyright.

Two cautions:

- **Don't rebuild the boundaries.** Sweeping a grid of points, or every unit's name, to tabulate the
  units with their points or boxes is a systematic extraction: the table is a Derivative Database of
  OpenStreetMap and must be ODbL. Bulk geocoding your own points is not.
- **App stores are unsettled.** No OSMF guideline or court has said how the ODbL's anti-DRM clause
  (4.7) meets app-store encryption. The usual answer is a public download of the same pack, linked
  from the app. If that matters to you, download `-sa` packs at runtime instead of bundling them
  (then placewise-data conveys the pack, not you; you still owe the credit), or ask a lawyer or the
  OSMF Licensing Working Group (legal@osmfoundation.org).

## How the packs keep the ODbL to themselves

- **Separate files.** OpenStreetMap data never shares a file with non-OSM data: a `-sa` pack holds
  OpenStreetMap's units and placewise's own structure (ids, the ISO country code, the name index),
  nothing from an attribution-only source; no attribution-only pack stores anything derived from a
  `-sa` pack. Packs side by side are a Collective Database (ODbL 4.5(a), the OSMF Collective
  Database Guideline): only the `-sa` pack is ODbL. `packbuild.release` refuses a `-sa` pack with
  any other source, and any other pack with a share-alike one.
- **Whole levels per country** (the Regional Cuts Guideline: a cut is at least a country). A level
  of a country comes from one source; a `-sa` layer never fills only another layer's gaps.
- **Notices in the pack.** Each `-sa` pack's manifest, and its `index-v3.json` entry, carry
  `share_alike`, `licence` (`ODbL-1.0`), `licence_url`, `attribution` ("© OpenStreetMap
  contributors"), the 4.3 `notice` and the `offer`; `ATTRIBUTION.md` and the release notes say the
  same. A `-sa` pack `requires` the world pack and is never a `fallback` of another pack.
- **The offer** (ODbL 4.6). Each `-sa` pack is the whole Derivative Database, free on the release;
  the method is `packbuild/osm/sa.py` at the release's code commit with `sources.lock.json`'s
  extract hashes. The raw extracts are OpenStreetMap's own and are not re-hosted.

Built with `python -m packbuild.osm.sa` (packbuild/README.md, "OpenStreetMap -sa packs").
