# Pack planning and resolution

This page is about **which data goes in which pack** (build side) and **which packs a caller needs**
(store side). The pack format, `requires` and `fallback`, `index-v3.json` and the storage policy are
in [pack-format.md](pack-format.md#schema-3).

Three components, each with one job:

| Component | Decides | Never decides |
|---|---|---|
| **Planner** (`packbuild/planner/`) | pack boundaries, names, `requires`/`fallback`, the asset count | what a user installs |
| **Resolver** (`placewise-store`'s `resolver`; `placewise.store.resolve`, npm `resolvePacks`) | the ordered pack set for a caller's preferences | how a pack is kept on disk |
| **Storage policy** (the store, pack-format.md "Installed form") | compressed or inflated, per pack | which packs |

There are no built-in profiles. The four use cases in [use-cases.md](use-cases.md) are examples of
preferences. The resolver has no list of them, and the planner has no special case for any of them.

## Planner

### Units

The planner's input is a list of **units**. A unit is the smallest piece of data a pack is made of:
one family's data for one region. The planner never splits a unit. It only decides which units
share a pack. Examples:

- `usa`: the US country pack's layers, region `US`;
- `world-postal/DE`: world-postal's rows for Germany, region `DE`;
- `names/world/zh-Hans/HK`: the `zh-Hans` names of `world`'s features in Hong Kong.

Units come in three **classes**, from their `kind`:

| Class | Kinds | Grouped by (a **family**) |
|---|---|---|
| location | `base`, `admin`, `country`, `postal`, `parks`, `water`, `notable`, `towns` | (kind, name suffix, share-alike) |
| names | `names` | (target pack, language, share-alike) |
| worldview | `worldview` (official-boundary views) | (target pack, view, share-alike) |

Sparse worldview tables (`worldview/assign`, `worldview/names`) live inside location packs and are
not units of their own. Only official-boundary views, whose layers replace the base's, are
worldview units.

### Input: the measurements

The input is `measurements.json`, schema 1. `python -m packbuild.planner estimate` makes it from
built packs and the units other builders measured
([packbuild/docs/release.md](../packbuild/docs/release.md#the-steps)).

```json
{
  "schema": 1,
  "version": "2027.01",
  "policy": {"budget": 800, "names": {"own": 262144, "pool": 4194304}},
  "units": [
    {"id": "usa", "kind": "country", "region": "US", "bytes": 41229613, "installed_bytes": 71557578,
     "features": 61234, "fallback": ["world"], "sources": ["uscensus"], "provenance": "derived"},
    {"id": "usa-zip", "kind": "postal", "family": "zip", "region": "US", "bytes": 36377385,
     "installed_bytes": 54394038, "requires": ["usa"], "provenance": "derived"},
    {"id": "names/world/zh-Hans/HK", "kind": "names", "region": "HK", "language": "zh-Hans",
     "target": "world", "layers": ["cities", "admin1"], "features": 3900, "bytes": 54600,
     "installed_bytes": 109200, "provenance": "measured"}
  ]
}
```

| Field | Meaning |
|---|---|
| `id` | unique; `requires`, `fallback` and `target` refer to units by id |
| `kind`, `family` | the class and the family. `family` is a location unit's pack-name suffix (`parks`, `zip`). It is empty only for `country` and `base` |
| `region` | `*`, ISO 3166-1 alpha-2 or ISO 3166-2. Where the unit sits in the region tree |
| `bytes`, `installed_bytes` | compressed (published) and inflated size. Sizes drive every decision |
| `features` | features, or names entries for a names unit |
| `language`, `target`, `layers` | names units: the BCP-47 tag, the location unit whose features they name, and which layers |
| `worldview`, `target` | worldview units: the view and the location unit it replaces layers of |
| `languages`, `worldviews` | what a location unit carries (republished in the index) |
| `requires`, `fallback` | unit ids. The planner maps them to packs |
| `share_alike` | the unit's data is share-alike: it only goes in `-sa` packs |
| `bbox` | south, west, north, east. The union becomes the pack's `bbox` |
| `provenance` | `measured`, `derived` (computed from another measurement) or `placeholder` (a guess). Reports total bytes per provenance |

### Policy

Two thresholds per class, plus the budget:

| Class | `own` | `pool` |
|---|---|---|
| location | 2 MiB | 32 MiB |
| names | 256 KiB | 4 MiB |
| worldview | 256 KiB | 4 MiB |

- **`own`**: a unit at least this big gets a pack of its own. Smaller units are pooled. It sits well
  above a pack's fixed costs: one release asset, and a `head_bytes` read of about 80–160 KB for a
  range reader. Pooling smaller units keeps that overhead below about 10%.
- **`pool`**: the most a pooled pack holds. It bounds the waste, meaning how much a caller who
  wants one small unit downloads for its pool-mates. For location data that is a fifth of UC2's
  150 MB regional install. For names it is small, because names packs come in addition to a
  location pack.
- **`budget`**: 800 release assets. Everything published counts: each schema-3 pack,
  `index-v3.json`, the frozen `index.json` pointer, `SHA256SUMS`, the build manifest,
  `ATTRIBUTION.md`, `DISCLAIMER.md` and the plan file (`extra_assets`). `packbuild.release --plan`
  writes all of them, and refuses packs or an asset count that aren't its plan's. The attestations
  are not assets: placewise-data's attest workflow stores them in GitHub's attestations API (the
  plan file says so, `assets.attestations`). There are no schema-2 archives: `index.json` is frozen
  at data 2026.11.1 and every release carries the same pointer to it (`packbuild.frozen`).
- **`max_asset_bytes`**: GitHub's 2 GiB per asset. A unit past it fails the plan.

The thresholds are build settings. A data release may override them in `policy`. They are tuned
against measurements, never per use case.

### Regional groupings

Small units are pooled along a **region tree**:

```
world (*) → UN M49 region → smallest M49 subregion → country → ISO 3166-2 subdivision
```

It is built from `placewise.constants.countries.groups` (M49 membership): for example `world →
europe → western-europe → LU`, and `world → americas → caribbean → JM`. Codes that no M49 group
lists (`AQ`, `XK`) hang directly off the world. A subdivision hangs off its country. Grouping by M49
subregion keeps a pool's members near each other on the ground. That way a pool is what a traveller
or a regional app is likely to want anyway.

### Boundaries

**Location families** are planned one at a time. Each family is (kind, family suffix,
share-alike), so parks pool only with parks, and share-alike data pools only with share-alike data.

1. Visit the tree depth-first, children in code order.
2. At each node, a unit of at least `own` bytes becomes **a pack of its own**. Smaller units join
   the node's **pool**, together with what the node's children passed up.
3. When a node's pool reaches `own`, it is emitted there. Otherwise it is passed to the parent. At
   the root, whatever is left is emitted.
4. An emitted pool is packed **first-fit decreasing** into bins of at most `pool` bytes. Ties break
   by unit id, and each bin is one pack. (Names and worldview pools are binned differently; see
   below.)

So large countries get their own packs (`usa`, `can`, `ind`). Small ones pool in the lowest group
where they add up (`western-europe`, `caribbean`). The few that never add up end in one world pool
(`world-country`). No pack is more than `pool` bytes unless it is a single unit (or a names or
worldview pool kept from the previous plan, below).

**Names and worldview families** are planned after the location packs exist, because they are
keyed by the **pack** that holds their target unit: (target pack, language, share-alike). That gives
every names pack exactly one location pack to `require`. A names pack never pulls a second location
pack into an install, and the resolver can add it only where its location pack is already chosen.
Per family:

1. **Thin** (total < `own`): set aside, see step 4.
2. **One pool or less** (total ≤ `pool`): one pack, whole. A caller who wants `de` names for one
   country gets every country's `de` names in the same location pack. The language over the whole
   target is at most 4 MiB, which beats several packs of a few hundred KB.
3. **Bigger**: split along the tree as for location families, so a large language gets regional
   packs (`world-names-en-western-europe`).
4. **Thin families** of one target are pooled together as whole families. Each family is an item at
   its units' lowest common node, and the same algorithm is run over those items. Thin languages
   spoken in one subregion share a pack there (`world-names-misc-polynesia`), and scattered ones
   share a world pool (`world-names-misc`). A thin family alone in its pool keeps its language
   name.

### Names

| Pack | Name |
|---|---|
| location, one unit or a pool | `<scope>[-<family>][-sa]`: `usa`, `usa-zip`, `western-europe`, `europe-parks`, `world-water` |
| location pool at the world with no family | `world-<kind>`: `world-country` |
| names | `<target>-names-<language>[-<scope>][-sa]`: `world-names-de`, `ind-names-ta`, `world-names-en-western-europe` |
| names, several languages | `<target>-names-misc[-<scope>]` |
| worldview | `<target>-view-<view>[-<scope>]`, several views `<target>-views[-<scope>]` |

- `<scope>` is the lowest tree node that holds all of a pack's units: `*` is `world`, a country its
  lower-case alpha-3 code, `US-CA` is `usa-ca`, and a group its M49 name.
- A names or worldview pack shows its scope only when it is narrower than its target's. So the
  names of `world` in Hong Kong only are `world-names-zh-hans-hkg`.
- Bins that would share a name are numbered `-1`, `-2` in the order of their first unit id.
- Names are deterministic but not promised stable across releases: a country that grows past `own`
  leaves its pool. Callers ask for preferences and the resolver finds the packs. Nobody needs to pin
  pack names. They stay `NAME_PATTERN`-portable, and a clash is an error.

### Dependencies

- `requires`: the union of the units' `requires`, mapped to packs, plus the target pack for names
  and worldview packs, minus the pack itself. A cycle fails the plan.
- `fallback`: the units' `fallback`, mapped to packs, in first-seen order, minus the pack itself and
  its `requires`. A country pack falls back to `world`. `world-admin` names nothing.
- `targets`: layer → pack for names packs, as in the manifest.
- Order: dependencies first (Kahn's algorithm). Ties break by class (location, worldview, names),
  then world-wide before regional, then name.

### Budget

The asset count is packs + `extra_assets`. Over `budget`, the plan **fails** (`BudgetError`, and
`python -m packbuild.planner plan` exits 1). It never trims data to fit. The message names the
families with the most packs and the smallest threshold scaling (2×, 4×, … 64×) that would fit.
Raising the thresholds is a reviewed policy change in the measurements, never automatic.
`packbuild.release` applies the same 800 to what it publishes, and refuses a release over it before
writing anything.

### Output: the plan file

`plan-<version>.json` is published with the release, alongside `plan-<version>.md`, a summary for
review. Per pack it gives:

- what the writer needs: `units`;
- what `index-v3.json` republishes: `kind`, `covers`, `bbox`, `languages`, `worldviews`,
  `requires`, `fallback`, `targets`, `size_bytes`, `installed_bytes`;
- `provenance`, the bytes per provenance;
- the totals under `assets`: `count`, `budget`, `packs` and the other assets.

The writer builds one `.pw` per planned pack from its units. Its measured sizes replace the
planned ones in the index. `python -m packbuild.planner compare plan-<version>.json DIR [--class
names] [--tolerance 0.05]` checks the plan against the packs written in `DIR`: per class, the
planned and written totals and the largest error, then every pack whose written size is more than
the tolerance from its planned size. It exits 1 if any is.

### The 2026.12 plan

286 of 800 release assets: 279 packs and 7 other files, 729 MB to download in all.

- The big packs stand alone: `usa`, `can`, `ind`, `usa-parks`, `usa-zip`, `world-water`,
  `world-notable`.
- Counties or districts of the other countries make 22 packs of 2.3 to 6.4 MB: ten countries alone,
  eleven regional pools, and a `world-country` pool of 37 small countries.
- Postcodes split the same way into `jpn-postal`, `western-europe-postal`, ... and `world-postal`.
- 229 are names packs (236 MB): one per major language over `world`, pools of the thin ones
  (`world-names-misc-1`), and the same for the other location packs. How their units are measured is
  in [packbuild/docs/names.md](../packbuild/docs/names.md#measuring-names-packs).

## Resolver

### Contract

```
resolve(index, preferences, installed = {}, allow_replace = true) -> Resolution | ResolveError
```

The resolver is **pure**: no I/O, no clock, no randomness, and no hash-map order in its output. The
same inputs give the same `Resolution`, byte for byte, on every platform. It is
`placewise_store::resolver` (`resolve`, and `resolve_json` over JSON documents), which uses
`BTreeMap`/`BTreeSet`, sorts every list, and breaks ties by name. `tests/store/resolve/` is its
acceptance suite, run through the Python binding.

**Inputs**

| Input | Type | Meaning |
|---|---|---|
| `index` | the `index-v3.json` document | one release: its `version` and per pack the `version` it was published in (that release or an earlier one), `kind`, `covers`, `bbox`, `languages`, `worldviews`, `requires`, `fallback`, sizes |
| `languages` | BCP-47 tags and `local`, in preference order | default `["local"]` |
| `regions` | `*`, ISO 3166-1 alpha-2, ISO 3166-2, or a bbox (south, west, north, east; west > east crosses 180°) | default none: world-wide packs only |
| `worldviews` | view codes | default `["de_facto"]` |
| `kinds` | location kinds (`base`, `admin`, `country`, `postal`, `parks`, `water`, `notable`, `towns`) | default `["base", "country"]`. `names` and `worldview` are refused: they follow from languages and worldviews |
| `region_languages` | the operator's per-region overrides (`IN-TN → ta, en`) | their names are needed too |
| `share_alike` | opt in to share-alike (`-sa`, ODbL) packs (`data.share_alike`) | default false: no `-sa` pack is chosen, required or listed as optional, as if the index lacked them |
| `installed` | pack name → version on disk | |
| `allow_replace` | false for a store that may not download (locked mode) | |

`Preferences.make` validates the inputs and puts them in canonical order: codes upper-cased,
duplicates dropped, regions, views and kinds sorted. Languages keep the caller's order, because it
is their naming preference, but the pack set does not depend on it.

**Output**

| Field | Meaning |
|---|---|
| `version` | the release |
| `packs` | the needed set, dependencies first. Per pack: `name`, `kind`, `size_bytes`, `installed_bytes`, `head_bytes`, `action` (`download`, `keep`, `replace`) and `reasons` |
| `optional` | fallbacks not in the set, with what they back up, plus their own `requires` |
| `gaps` | what was asked for and no pack provides: (`what`, `value`, `region`, `note` saying what answers instead) |
| `stale` | installed packs outside the set, at another version than the release lists them at (or than the release's, for a pack it doesn't list) |
| `download_bytes`, `installed_bytes` | totals of `packs`: download excludes `keep` |

Every pack carries both sizes and `head_bytes`. A full install, an inflated install and a range
reader each find their cost there. The storage policy picks the form.

### Algorithm

1. **Parse the index.** Every entry is at the index's version or an earlier one, the release it was
   published in (a pack that didn't change is listed again, not published again); one of a later
   release is refused (`ResolveError`). Every `requires` and `fallback` must name a listed pack.
2. **Location packs.** For each wanted kind:
   - a world-wide pack of that kind (`covers: ["*"]`) is always chosen;
   - a regional pack is chosen when it **touches** a wanted region. Two codes touch when they are
     equal or one is a subdivision of the other (`IN` and `IN-TN`). A bbox touches a pack whose
     bbox intersects it, antimeridian included. A regional pack without a bbox can't be matched to
     one, and that is an error, not a silent miss. Region `*` touches everything.

   A (kind, region) that nothing of that kind touches is a **gap**. Its note names the world-wide
   packs that answer instead (`country` for `FR` → `world`).

   Without `share_alike`, share-alike packs (named `-sa`, or `share_alike: true` in their entry)
   are dropped from the index first, so nothing below sees them.
3. **`requires`, transitively.** Each pack added this way gets the reason `required by <pack>`.
4. **Worldview packs.** A pack of kind `worldview` is chosen for a non-`de_facto` view it carries
   that touches a region, but only when all its `requires` are already chosen.
5. **Names packs.** The wishes are each requested tag (not `local`) over each region, or over `*`
   without regions, plus each operator override whose scope touches a region. A names pack answers
   a wish when one of its tags matches and it touches the region. Tags match when they are equal or
   one is a more specific form of the other, case-insensitive: `zh` takes `zh-Hans`, `pt-BR` takes
   `pt`.

   It is chosen only when its `requires` (its target location pack) are already chosen. Names packs
   add to an install and never pull location packs in. A names pack skipped for that reason is a
   gap that names the missing pack.

   `local` needs no names pack: location packs carry the local names and English.
6. **`requires` again**, for what steps 4 and 5 added.
7. **Fallbacks.** A chosen pack's `fallback` that isn't chosen is listed in `optional` with
   `fallback of <pack>`, and its `requires` with it. The caller decides whether to install them.
8. **View and language gaps.** A requested view no chosen pack carries is a gap: answers follow de
   facto there. So is a requested language that no chosen pack has: names fall back to local and
   English.
9. **Order.** Dependencies first, ties by class, then world-wide before regional, then name, as in
   the planner.
10. **Versions.** A chosen pack installed at the version the index lists it at is `keep`, even when
    that is an earlier release's: a version names one published file, and the store checks its
    SHA-256 against the entry when it installs it and before it keeps it. Installed at another
    version it is `replace`. Installed packs outside the set at another version than the index lists
    them at are `stale`. With `allow_replace = false`, any `replace` or `stale` raises
    `MixedVersionError`. A locked store can't mix sets: packs of several releases are one set only
    when one index lists them so.

### Missing packs, mixed versions, worldviews

- **Missing packs**: an index whose `requires` or `fallback` names an unlisted pack is refused, so
  the index is inconsistent. A region or language with no pack is not an error. It becomes a gap,
  and the answer comes from the fallbacks, which the gap's note names. Location and names data
  degrade the same way the engine already does: the world pack answers where no country pack does,
  and local or English names answer where no names pack does.
- **Mixed versions**: an index lists packs of its release and earlier ones, never later ones
  (step 1); an installed set is the one the index lists, refused when the store may not replace
  packs (step 10). With `allow_replace`, the store replaces the `replace` packs and removes or
  updates the `stale` ones before opening the set
  ([pack-format.md](pack-format.md#sets-of-several-releases)).
- **Worldviews**: sparse view tables travel inside location packs and need nothing extra. Only an
  official-boundary view pack is resolved, and only on top of the base it requires. A view nobody
  carries is a gap, answered de facto.

### Surfaces

All of them call the one Rust function, over the same JSON:

- **Python**: `placewise.store.resolve.resolve(index, Preferences.make(...), installed)` returns the
  `Resolution` dataclasses; `resolve_json` returns the JSON. `Store.resolve(preferences)` resolves
  against the store's index (`index-v3.json`; its offline cache keeps `bbox`, `languages` and
  `worldviews` for this) and what's installed, with `allow_replace` false in locked mode.
- **CLI**: `placewise data plan --regions … --languages … --worldviews … --kinds … [--bbox S,W,N,E]`
  prints the `Resolution`: packs in order with action, size and reasons, the totals, optional
  fallbacks, gaps and stale packs. Each option repeats or takes a comma-separated list (`--region`
  and the other singular forms work too). `placewise data install` with the same options installs
  `packs` in order, skipping those already at the release's version. Share-alike packs follow
  `data.share_alike`.
- **npm**: `resolvePacks(index, preferences, installed, { allowReplace })` returns the same JSON,
  and throws a `ResolveError` (`mixedVersion` set for mixed releases) where Python raises.
- **Rust**: `Index::resolve` for an app that already holds the store's parsed index.

### Auto mode

A `Geocoder` whose packs come from the store asks for the packs a batch of points or a search needs
before it runs (`Store.fetch_for`; `placewise_store::ondemand::needed` chooses). Over an
`index-v3.json` that is this resolver, with these preferences:

| Preference | Auto mode's value |
|---|---|
| `regions` | the countries the points are in (and, under a worldview, their claimants'), or the search's |
| `kinds` | `data.auto_packs`, a search's own kinds, and always `base`, which names packs need as a target |
| `languages`, `region_languages` | the query's `languages=`, else `names.languages`; `names.regions` |
| `share_alike` | `data.share_alike` |

What isn't installed from `packs` is fetched, in order. So:

- **Regions and pools.** Japan's postcodes come from `jpn-postal`, Nauru's from the `world-postal`
  pool, Germany's admin 2 from `western-europe`, because their `covers` say so. No list of names is
  consulted. A country nothing covers fetches nothing: the world pack answers.
- **Names.** `names` isn't a kind of `data.auto_packs`: asking for a language is asking for its
  names packs, for the world pack and the kinds being fetched. With the default `["local"]` there
  are none.
- **Fallbacks** stay optional and are never fetched. In a release they name the world pack, which
  is always there.
- **One release.** The release in use is the set of the world pack that is open: the index whose
  world entry is that version, or whose own release is. `data.pin` names a release; each pack is
  then held at the version that release's index lists (a pack it lists from an earlier release
  stays at that release's version), else at the pin itself. Caching an `index-v3.json` keeps its
  set in the data directory as `sets/<release>.json`, so a newer index replacing the cache doesn't
  move the pin. The reader opens the pinned release's set. When
  the index offers another release than the one in use or pinned, nothing is fetched, and one log
  line says to run `placewise data update`. A pack left at another version than the set in use
  lists is fetched at that one. If a refresh reads only the older `index.json` of a release that
  has an `index-v3.json`, the index already known stays.
- **Failures.** A pack that can't be installed is logged once, left out, and not tried again by
  that `Store`. Offline, a lookup goes on with what is installed.
- **Cost.** The choice is kept while the index, the settings and the packs folder's modification
  time stay the same. With nothing left to fetch, a lookup costs one `stat`. While other countries'
  packs are still missing, it also tests its points against those countries' bounding boxes, and
  resolves nothing unless a point is in one of them.

A release with only an `index.json` is planned as before, from the packs named in
`constants.lookup.OPTIONAL_PACKS` (`placewise_store::resolve::plan`).

A `Geocoder` made from the store opens the world pack, the installed packs it knows by name, and
then the installed schema-3 packs of the world pack's release by their manifests
(`Store.regional`): location packs of a kind it answers from, and names packs whose targets are
installed. `world-admin` is never opened beside `world`.

**Cross-client equality.** `tests/store/resolve/resolve-matrix.json` records 261 cases: 252
preference sets (every language list with every region list, codes, bboxes and the antimeridian
included, under four kind lists, with worldviews, operator overrides, share-alike, installed sets
and `allow_replace` turning over) and 9 refusals. The Python test rewrites it and compares, the
Rust test (`resolver/tests.rs`) and npm's (`web/core/test/resolve.test.mjs`) check every case
against it, so all three agree case by case.
