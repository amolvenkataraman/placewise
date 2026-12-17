# Area lookup

Area lookup (#12) answers for a whole box or polygon. Each field gets the answer it has at every
point of the area, or is reported as straddling it. The answer is proven, not sampled. A field
reported uniform has that answer everywhere in the area. A field that might differ somewhere in
the area, or that the engine can't prove is the same, straddles. The engine never claims a field is
uniform when it isn't.

## Use

Python:

```python
import placewise

a = placewise.lookup_area(45.0, -76.0, 45.1, -75.9)        # south, west, north, east
a.result.country.name          # "Canada": the same at every point of the box
a.straddles                    # ("city", "locality", "postal", ...): fields that may differ
a.uniform                      # True when nothing straddles
a.distances                    # {"airport": (12.4, 31.0), "near.0": (...)}: least and greatest km

placewise.lookup_area(polygon=[(2.2, 48.8), (2.4, 48.8), (2.3, 48.9)])  # [lon, lat] vertices
geo.lookup_area_many([(45, -76, 45.1, -75.9), {"type": "Polygon", "coordinates": [...]}])
```

`lookup_area` and `lookup_area_many` exist on `Geocoder` and at module level. Both take
`worldview`, `near` and `languages` as `lookup` does. A polygon can be given as:

- a lone ring of `(lon, lat)` vertices;
- a list of rings, the first the outer ring and the rest holes;
- a list of polygons;
- a GeoJSON `Polygon`, `MultiPolygon` or `Feature` dict.

`AreaResult` is a `Model`: `to_dict` and `from_dict` round-trip it. In auto mode the packs the
area's corners and centre need are fetched first, as `lookup` fetches a point's.

npm (`placewise`, the wasm engine):

```js
const a = await engine.lookupArea([45.0, -76.0, 45.1, -75.9], { worldview: ["IN", "de_facto"] });
a.result.country;    // the Result, as lookup returns it, with straddling fields null
a.straddles;         // ["city", ...]
a.distances;         // { airport: [12.4, 31.0], ... }, when any
a.at;                // [[lat, lon], ...]: the point looked up in each part of the area
await engine.lookupAreaMany([box, geojsonPolygon]);
```

An area is a 4-number array `[south, west, north, east]` or a GeoJSON Polygon, MultiPolygon or
Feature.

The Sandbox (`placewise sandbox`, [sandbox.md](sandbox.md)) has **Draw box**, **Draw polygon** and
**Area of the view** buttons on the Inspect tab:

- **Draw box**: press and drag on the map.
- **Draw polygon**: click each vertex. Double-click, Enter or a click on the first vertex closes
  the polygon. Backspace removes the last vertex; Escape stops drawing.
- **Area of the view**: looks up the area the map shows.

The inspector shows the uniform fields with their sources and licences, and lists the straddling
fields. The area is kept in the URL as `#area=south,west,north,east` or
`#area=p:lon lat,lon lat,...`.

## The answer

The answer, `AreaResult(result, straddles, distances)`, is built as follows.

- **`result`** is a `Result` made of the uniform fields only.
  - A field is uniform when every point of the area has the same answer for it: the same place,
    in the same relation (within, near, on...). Uniformity is by identity only.
  - A straddling field is empty (`None`, or `()` for regions, within and near). Its source is
    dropped.
  - `sources["worldview"]` is kept only when country, admin1 and water are all uniform. The
    licence source is recomputed from the fields kept.
  - `matches` is empty.
  - `lat` and `lon` are the point looked up in the area's first part.
  - The label is composed from the uniform fields only.
    - At sea it is "On <water>" when the water is uniform, else "Offshore".
    - If every field it would show straddles, the label is empty.
- **`straddles`** lists the fields that are not proven uniform, in `Result` order: country, admin1,
  admin2, admin3, city, locality, sublocality, borough, postal, tz, regions, within, near,
  airport, water, disputed.
- **`distances`** gives a `(least, greatest)` km range for each uniform nearby entry, keyed
  `"airport"`, `"water"` and `"near.<k>"`.
  - The range holds the entry's distance from every point of the area. It is the looked-up
    distance plus or minus the farthest any point of the area lies from the looked-up point, so it
    is wide rather than tight.
  - The entry's own `distance_km` is the range's least value.
  - Bearings and compass points vary over an area, so they are dropped.

## Areas

**Boxes** are given as south, west, north, east in WGS84 degrees.

- Edges are inclusive.
- South must not be greater than north; both must lie within ±90. Boxes may reach the poles.
- West and east must lie within ±180. West > east means the box crosses the antimeridian; the
  engine splits it into two parts there.
- Longitude 180 is treated as −180, as the packs store it.

**Polygons** are given as rings of `[lon, lat]` vertices.

- A ring may be closed or open.
- Each ring needs at least 3 distinct vertices.
- No ring may cross itself or another ring. Rings may not touch.
- Holes must lie inside the outer ring and not inside one another.
- A polygon may not cross the antimeridian: draw a box there, or split the area into two polygons.
- An area may have at most 10,000 vertices in all.

A **MultiPolygon** is one area made of several parts. A field is uniform only if it is uniform in
every part and the parts agree on it.

The **e7 rule** decides what counts as inside: a point is in the area if its coordinates, rounded
to 1e-7 degrees (the packs' grid), are inside or on its edges. Every proof is exact integer
arithmetic on that grid, matching the packs' own point-in-polygon test.

Bad areas raise `ValueError` in Python, or reject the promise in npm. Bad areas include: a box out
of range or with south > north, NaN, a ring that crosses itself, a hole outside its polygon, and a
geometry that isn't a polygon.

## How it is proven

The engine runs the point lookup once per part of the area, at a representative point.

- For a box, the representative point is its centre.
- For a polygon, it is the midpoint of the widest scanline run inside the polygon.

The lookup runs inside an *area probe* (`placewise_pack::probe`). Each position query the pack
readers answer at that point is checked against the whole part:

- **Membership** (which polygon is the point in): no edge of any feature the query consults may
  meet the area. The area is then wholly inside or wholly outside each feature, and every point
  of it gets the same answer.
  - The test uses exact segment–box and segment–segment intersection, plus point-in-polygon for
    containment.
  - When every grid cell the area touches lies inside the same feature, the test is skipped.
- **Distance within r** (borders within territorial waters, parks near, cities within reach,
  airports, water's shore...): nothing may lie within r of any point of the area.
  - The area is covered by a quadtree of cells, each inside a cap of radius
    R·(half-height + half-width·cos(least |lat|)), plus a 2e-7° slack.
  - Each cell is searched out to r plus its radius.
- **Unbounded nearest** (the nearest of anything, however far): the query can't be proven by
  itself, so it fails, unless the step proves what it reads from the answer (below).

A failed check fails the *stage* the query belongs to:

| Stage | What it covers |
|---|---|
| country | country polygons, disputed areas, worldview subdivisions, territorial waters |
| admin1 | admin-1 polygons |
| bounds | the country packs' boundaries |
| zones | time zone polygons |
| cities | the GeoNames city search |
| local | the nearest cities the country packs' names read (places inside a unit) |
| city_tz | the time zone of the nearest city the country allows |
| near_cities | the notable cities listed in near |
| towns | the towns pack |
| names | the country packs' naming rules |
| units | the country packs' unit lookups (US ZCTAs, Canadian FSAs, Indian districts) |
| admin2 | admin-2 and admin-3 layers |
| postal | postal areas |
| airports | airports |
| offshore | the nearest country, far offshore |
| parks | parks a point is within |
| parks_near | parks near a point |
| water | water bodies and shores |
| water_near | water near a point (only near reads it) |
| notable | notable places |
| results | fields made from other answers (the nautical time zone) |

Each field depends on a set of stages, chosen by how the point's answer was made:

- whether the point is on land;
- whether a country pack named it;
- whether a time zone polygon gave its zone.

For example, city on land with no country pack depends on country, admin1, bounds, zones, cities
and towns. A field is uniform only if all its stages passed.

### Scores and nearest places

City, postal, airport, notable places, the notable cities in near, and the city that gives a time
zone are each chosen by a score or by nearness. A field like that is proven by a margin, not by an
empty neighbourhood:

1. **Distance ranges.** For every candidate that may be within reach, the engine bounds its
   distance from every point of the area: `[least, greatest]` km, refining a quadtree of the
   area's cells until each cell's cap is within 5 m (`probe::distance_range`).
2. **Score ranges.** Each score is monotone in distance, and distance changes by no more than the
   point moves (it is 1-Lipschitz). So a candidate's worst score over the area is its score at
   its greatest distance, and its best is its score at its least distance.
   - The city score is weight / (km + 2), times the other-admin1 factor.
   - An airport's cost is its weighted distance, and an airport the point is AT always beats one
     it is NEAR.
   - A notable place's score is fame · (1 − km / band).
   - A postcode is the nearest of the point's country within its own reach.
3. **The winner is proven** only when all of these hold:
   - its worst score beats every rival's best, by more than float rounding;
   - it stays within its reach everywhere;
   - it stays among the candidates the step reads (the 16 nearest cities, the 8 nearest airports
     or postcodes, ...);
   - for an airport, it keeps the same relation (AT or NEAR) everywhere.
   With no winner, no valid candidate may come within reach of any point.
4. **Lists** (the notable cities and places in near) are proven when every member stays in reach
   and listed, no outsider can score into the list, and the members' distance ranges don't
   overlap, so the list keeps its order.
5. **Nearest-value queries** (a time zone from the nearest allowed city) are proven when every city
   that may be nearest somewhere has the same zone.
6. **Shore margins** (on a lake, on the sea) are proven when the point's distance to the shore,
   plus or minus the area's spread, stays on one side of the margin.

The queries these proofs replace (the candidate lists and the shore distances) run quietly: the
probe doesn't check them, because the proof covers what the step reads from them.

What this means in practice:

- **Usually uniform**, unless the area crosses one of their borders: country, admin1, admin2,
  admin3, disputed, tz, and within (the parks a point is in).
- **Uniform where the winner leads clearly:** city, locality, postal, airport, water and near.
  - In small areas the winner usually leads by more than the area's width, so these fields are
    uniform about as often as the borders allow.
  - Over large areas, or midway between two candidates, they straddle.
- **Not proven:** the country packs' named points (US and Canadian named places) and parks near a
  point. Their fields straddle whenever a candidate lies within reach of the area.

### Override rules

Override rules (docs/overrides.md) apply over the area. Each rule's area is tested against the
whole lookup area: it lies inside it everywhere, outside it everywhere, or crosses it.

| Rule area | Inside or outside when |
|---|---|
| circle (`point` + `km`, and add rules' `radius_m`) | the area's distance range from the point is clear of the radius |
| `bbox` | the area's box is inside it, or the area doesn't meet it (both with 1e-6° to spare) |
| `geojson` | no outline comes within 1e-6° of the area, so the looked-up point decides |
| `country` | country is uniform |
| `place` | the admin chain, regions and within are uniform |

- A rule that doesn't cross applies as it does at the looked-up point.
- A rule that crosses is not applied, and only the fields it writes straddle:

  | Rule | Fields |
  |---|---|
  | label | its fields (`region` is regions; the label text is composed from the uniform fields) |
  | city | city |
  | region | regions |
  | add | the field it adds to (airport, water, within or regions), and near |

- A city rule without an area reads locality, and a region rule's members read the admin chain.
  If those fields straddle, the rule crosses.
- Rename and hide rules apply everywhere.
- A tune rule's `near_km` drops an entry everywhere when its least distance is beyond the limit,
  and keeps it when its greatest is within. Otherwise the field straddles.
- An airport or water an add rule puts in over the whole area is uniform, whatever the engine
  found, and its distance range is measured to its point.
- A field never stops straddling because of a rule, except by that full replacement.

An `overrides` object with only a plain `apply(result, lat, lon)` hook can't be tested against an
area. With one, every field straddles.

**Work caps** (`Limits`) bound the work per check. A check that would exceed one fails, so its
fields straddle. The engine never answers wrongly; it answers less.

| Cap | Default |
|---|---|
| features whose boxes meet the area, per layer | 4,096 |
| feature edges tested, per check | 4,000,000 |
| quadtree cells, per distance check | 1,024 |

Area lookup is deterministic: the same packs, area and options give the same answer every time,
and the wasm engine runs the same Rust code. Point lookups are unchanged: the probe hooks do nothing outside an area lookup, and the
golden corpus is identical.

## Tests

The property test (`tests/engine/test_lookup_area.py`) uses the synthetic pack. It looks up random
areas and checks them at 1,000 random points inside each:

- the areas are boxes and polygons (some with holes) at 0.02°, 0.2° and 1°, plus multipolygons, an
  antimeridian box and a polar box;
- at every point, `lookup` must give each uniform field's answer;
- every distance must fall in its range.

The same test also covers validation, determinism, the polygon forms and worldviews.
`tests/engine/test_lookup_area_overrides.py` runs the property test with random override rules
loaded: circles, boxes, GeoJSON, country and place areas; label, city, add, rename, hide, region
and tune rules. It also has targeted cases: a rule inside, outside and across the area; an added
airport; tune limits.
`web/core/test/area.test.mjs` checks the wasm engine the same way over the real world pack.

## Uniform rates over real packs

These rates come from the 2026.11.1 packs, 13 packs in all: world, world-admin, usa, usa-zip,
can, ind, world-parks, usa-parks, can-parks, world-postal, world-towns, world-water and
world-notable.

Method:

- 25 areas per size, centred on random land points.
- Polygons are 3 to 9 vertices around the centre, some with a hole.
- Each area was checked at 1,000 random points inside it. There were no violations in any of the
  300 areas.

Each cell is how many of the 25 areas had the field uniform. A field that is empty everywhere
(for example, no admin3) counts as uniform. "12 → 22" is before → after the score-margin proofs
(the same areas and points); a single number is unchanged. Locality follows city, and sublocality
follows admin2.

**World**, land points between 60° S and 75° N:

| Area | country | admin1 | admin2 | city | postal | tz | regions | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 24 | 22 | 22 | 12 → 22 | 14 → 21 | 19 → 22 | 20 → 22 | 25 | 21 → 22 | 24 | 7 → 16 | 51 |
| polygon 0.01° | 24 | 24 | 24 | 12 → 24 | 15 → 22 | 21 → 24 | 21 → 24 | 25 | 22 → 24 | 25 | 7 → 17 | 2 |
| box 0.1° | 24 | 20 | 20 | 11 → 16 | 11 → 13 | 17 → 20 | 20 | 25 | 18 → 21 | 24 | 5 → 8 | 3 |
| polygon 0.1° | 24 | 21 | 20 | 12 → 17 | 12 → 17 | 18 → 21 | 20 | 25 | 18 → 22 | 24 | 5 → 11 | 15 |
| box 1° | 16 | 9 | 9 | 2 → 3 | 3 | 7 → 9 | 9 | 16 | 3 → 6 | 23 | 1 | 20 |
| polygon 1° | 21 | 12 | 12 | 4 → 7 | 8 | 9 → 12 | 12 | 20 → 22 | 5 → 10 | 23 | 2 → 3 | 21 |

**United States**, land points in 25–49° N, 125–67° W, where the US packs' counties, ZCTAs and
names apply:

| Area | country | admin1 | admin2 | city | postal | tz | regions | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 25 | 20 | 5 → 20 | 18 → 19 | 23 → 24 | 7 → 20 | 22 → 24 | 22 → 25 | 22 | 3 → 8 | 37 |
| polygon 0.01° | 25 | 25 | 20 | 5 → 20 | 18 → 20 | 23 → 24 | 7 → 20 | 22 → 24 | 22 → 25 | 22 | 3 → 9 | 3 |
| box 0.1° | 25 | 17 | 4 | 2 → 3 | 2 | 15 → 16 | 4 | 22 → 23 | 16 → 22 | 13 | 1 | 5 |
| polygon 0.1° | 25 | 21 | 8 | 3 → 5 | 6 | 19 → 20 | 5 → 6 | 22 → 23 | 19 → 23 | 20 | 2 | 4 |
| box 1° | 21 | 1 | 1 | 0 | 0 | 0 → 1 | 1 | 9 → 10 | 1 → 8 | 3 | 0 | 52 |
| polygon 1° | 23 | 1 | 1 | 0 | 0 | 0 → 1 | 1 | 15 | 4 → 12 | 4 | 0 | 46 |

- The ms column is the mean time per area lookup, in Python on one core. The first row's includes
  the run's first lookups, which build the packs' indexes. In the Sandbox over world-admin, the
  page's first area lookup takes 300–350 ms for the same reason, and later ones 2–26 ms. UC4's
  budgets still hold with area lookup and its proofs in (2026-12-17: first lookup 48–51 ms,
  6.0 MB before first paint, renderer 199–203 MB).
- The proofs cost time over large areas, where they bound many candidates' distances: 1° areas
  take 20–52 ms instead of 2–16 ms. Small areas are unchanged.
- In the US, admin1 is rarely uniform over 1° areas. The state comes from the US pack's county
  boundaries ("bounds"), and a 1° area almost always crosses a county line.
- The proofs lift city from 12 to 22 of 25 small world boxes (and 5 to 20 in the US), postal from
  14 to 21 and near from 7 to 16. City now straddles in small areas mostly where a border does.
  What remains is near over larger areas (two candidates' distance ranges overlap once the area is
  wider than the gap between them) and US named places.

Reproduce with `tests/engine/area_rates.py`, which samples and checks as the property test does
and prints one row per area kind and size:

```sh
uv run python tests/engine/area_rates.py PACK...                                     # world
uv run python tests/engine/area_rates.py PACK... --seed 12 --within 25,-125,49,-67   # United States
```
