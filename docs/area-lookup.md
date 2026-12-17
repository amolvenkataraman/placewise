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
- **Unbounded nearest** (the nearest of anything, however far): the query can't be proven, so it
  fails.

A failed check fails the *stage* the query belongs to:

| Stage | What it covers |
|---|---|
| country | country polygons, disputed areas, worldview subdivisions, territorial waters |
| admin1 | admin-1 polygons |
| bounds | the country packs' boundaries |
| zones | time zone polygons |
| cities | the GeoNames city search |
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
| notable | notable places |
| results | fields made from other answers (the nautical time zone) |

Each field depends on a set of stages, chosen by how the point's answer was made:

- whether the point is on land;
- whether a country pack named it;
- whether a time zone polygon gave its zone.

For example, city on land with no country pack depends on country, admin1, bounds, zones, cities
and towns. A field is uniform only if all its stages passed.

What this means in practice:

- **Usually uniform**, unless the area crosses one of their borders: country, admin1, admin2,
  admin3, disputed, tz, and within (the parks a point is in).
- **Usually straddling** on land: city, locality, postal, airport, water and near.
  - These are chosen by score or by nearness (the GeoNames city score, the nearest postcode,
    airport or shore). The engine does not yet prove a score margin, so such a field straddles
    whenever a candidate lies within reach of the area.
  - Far from any candidate, these fields are uniform too. Water, for example, is uniform well out
    at sea or well inland.
- **Override rules** that change answers (rename, relabel, add, hide, tune) are not proven over
  areas. With such rules loaded, every field straddles. Alias-only rules are fine.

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

The same test also covers validation, determinism, the polygon forms, overrides and worldviews.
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
(for example, no admin3) counts as uniform.

**World**, land points between 60° S and 75° N:

| Area | country | admin1 | admin2 | city | postal | tz | regions | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 24 | 22 | 22 | 12 | 14 | 19 | 20 | 25 | 21 | 24 | 7 | 50 |
| polygon 0.01° | 24 | 24 | 24 | 12 | 15 | 21 | 21 | 25 | 22 | 25 | 7 | 2 |
| box 0.1° | 24 | 20 | 20 | 11 | 11 | 17 | 20 | 25 | 18 | 24 | 5 | 2 |
| polygon 0.1° | 24 | 21 | 20 | 12 | 12 | 18 | 20 | 25 | 18 | 24 | 5 | 14 |
| box 1° | 16 | 9 | 9 | 2 | 3 | 7 | 9 | 16 | 3 | 23 | 1 | 4 |
| polygon 1° | 21 | 12 | 12 | 4 | 8 | 9 | 12 | 20 | 5 | 23 | 2 | 2 |

**United States**, land points in 25–49° N, 125–67° W, where the US packs' counties, ZCTAs and
names apply:

| Area | country | admin1 | admin2 | city | postal | tz | regions | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 25 | 20 | 5 | 18 | 23 | 7 | 22 | 22 | 22 | 3 | 36 |
| polygon 0.01° | 25 | 25 | 20 | 5 | 18 | 23 | 7 | 22 | 22 | 22 | 3 | 2 |
| box 0.1° | 25 | 17 | 4 | 2 | 2 | 15 | 4 | 22 | 16 | 13 | 1 | 3 |
| polygon 0.1° | 25 | 21 | 8 | 3 | 6 | 19 | 5 | 22 | 19 | 20 | 2 | 2 |
| box 1° | 21 | 1 | 1 | 0 | 0 | 0 | 1 | 9 | 1 | 3 | 0 | 11 |
| polygon 1° | 23 | 1 | 1 | 0 | 0 | 0 | 1 | 15 | 4 | 4 | 0 | 16 |

- The ms column is the mean time per area lookup, in Python on one core. The first row's includes
  the run's first lookups, which build the packs' indexes. In the Sandbox over world-admin, the
  page's first area lookup takes 300–350 ms for the same reason, and later ones 1–26 ms. UC4's
  budgets still hold with area lookup in (2026-12-17: first lookup 43–78 ms, 5.9 MB before first
  paint, renderer 199–201 MB).
- In the US, admin1 is rarely uniform over 1° areas. The state comes from the US pack's county
  boundaries ("bounds"), and a 1° area almost always crosses a county line.
- City and near need the score-margin proofs described above; they are the main room for
  improvement.

Reproduce with `tests/engine/area_rates.py`, which samples and checks as the property test does
and prints one row per area kind and size:

```sh
uv run python tests/engine/area_rates.py PACK...                                     # world
uv run python tests/engine/area_rates.py PACK... --seed 12 --within 25,-125,49,-67   # United States
```
