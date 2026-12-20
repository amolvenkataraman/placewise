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
**Area of the view** buttons in the Explore tab, under **Look up a whole area**:

- **Draw box**: press and drag on the map.
- **Draw polygon**: click each vertex. Double-click, Enter or a click on the first vertex closes
  the polygon. Backspace removes the last vertex; Escape stops drawing.
- **Area of the view**: looks up the area the map shows.

The tab shows the uniform fields with their sources and licences, and lists the straddling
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
    - On water (a sea, or a lake inside a country) it is "On <water>" when the water is uniform.
      Elsewhere at sea it is "Offshore".
    - Where every field a label reads is uniform, it is the label of every point of the area, less
      the distance from shore a point's label gives at sea (", 15 km S of Toronto").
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
| local | the GeoNames places that name rural Canadian subdivisions |
| sublocality | the country packs' sublocalities: GeoNames places, Canadian named points, Indian neighbourhoods |
| city_tz | the time zone of the nearest city the country allows |
| near_cities | the notable cities listed in near |
| towns | the towns pack |
| names | the country packs' naming rules |
| units | the country packs' postal areas (US ZCTAs, Canadian FSAs) |
| districts | Indian districts |
| admin2 | admin-2 and admin-3 layers |
| postal | postal areas |
| airports | airports |
| offshore | the nearest country, far offshore |
| parks | parks a point is within |
| parks_near | parks near a point |
| water | water bodies and shores |
| water_near | water near a point (only near reads it) |
| notable | notable places |
| near_order | the order of near's entries of different kinds, where water sorts them together |
| results | fields made from other answers (the nautical time zone) |

Each field depends on a set of stages, chosen by how the point's answer was made:

- whether the point is on land;
- whether a country pack named it, and whether the names it gave read the ZIP Code area (US) or
  the GeoNames city score;
- whether a time zone polygon gave its zone.

For example, city on land with no country pack depends on country, admin1, bounds, zones, cities
and towns. A field is uniform only if all its stages passed. A stage only other fields read doesn't
matter: a sublocality or an FSA that changes within the area leaves the Canadian city uniform.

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
4. **Lists** (the notable places in near) are proven when every member stays in reach
   and listed, no outsider can score into the list, and the members' distance ranges don't
   overlap, so the list keeps its order.
5. **Nearest-value queries** (a time zone from the nearest allowed city) are proven when every city
   that may be nearest somewhere has the same zone.
6. **Shore margins** (on a lake, on the sea) are proven when the point's distance to the shore,
   plus or minus the area's spread, stays on one side of the margin.

### Cell by cell

Two places' distance ranges over an area may overlap though one of them is nearer from every point of
it. So the proofs of named points, parks and notable cities compare places within one cell of the
area at a time (`probe::by_cells`):

- From a cell's centre, every distance is known for the whole cell within the cell's radius.
- A cell that can't be proven is cut in four, down to 5 m. All of them must pass.
- The search stops at the first cell centre that can't be proven even by itself, so an area that
  does straddle fails fast.

**Named points** (`margins::pick_holds`): Canadian populated places, Indian neighbourhoods, and the
GeoNames places inside a US or Canadian unit. The rules read the nearest few (8 named points, 16
GeoNames places) and pick the best usable one: of the right kind, in the point's own unit, not named
like the city. The pick is proven when, in every cell:

- it stays within its reach and among the few read;
- every other usable place is out of its reach, always crowded out of the few read, or worse: a
  clearly greater share of its reach away (Canadian neighbourhoods reach farther the larger they
  are), or of another PIN area than the point's when the pick is of the same (India).

With no pick, no usable place may come in reach.

**Parks near** (`parks/over_area.rs`): near lists the 3 nearest parks whose border, or circle's
edge, is within their tier's distance. The list is proven when, in every cell:

- every park listed stays within its distance, and no other park can come before the last listed
  (or be listed at all, when there are fewer than 3);
- the parks listed keep their order. Inside two circles at once (both at distance 0), the tier
  decides, then the order the circles' points are found in;
- a park in several parts keeps the same part nearest. Two parts that share a border can't be told
  apart along it, so near straddles there;
- a point park an outline of the same name hides is hidden everywhere, or nowhere.

**Notable cities** are compared only as far down the list as near reads it.

On or beside water, near is sorted by distance across its kinds of entries. Entries of different
kinds must then be farther apart than twice the area's spread.

The queries these proofs replace (the candidate lists and the shore distances) run quietly: the
probe doesn't check them, because the proof covers what the step reads from them.

What this means in practice:

- **Usually uniform**, unless the area crosses one of their borders: country, admin1, admin2,
  admin3, disputed, tz, and within (the parks a point is in).
- **Uniform where the winner leads clearly:** city, locality, postal, airport, water and near.
  - In small areas the winner usually leads by more than the area's width, so these fields are
    uniform about as often as the borders allow, in dense cities too.
  - Over large areas, or midway between two candidates, they straddle.
- **At sea** the water and the empty fields are proven from the borders within the territorial sea
  and the sea's own margin. How far the nearest country is, at any distance, matters only to near.
- **Not proven:** water near a point. near straddles whenever the sea, a lake or a river lies within
  its reach of the area (5 km for the sea).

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

### Override hooks

A Python `overrides` object with only a plain `apply(result, lat, lon)` hook can't be tested against
an area, so every field straddles. To keep the fields it leaves alone, the object may declare what
it changes in an optional attribute, `area_effects`: pairs of field names and the extent they change
in.

```python
class MarketNames:
    # city and locality, and only in this box (south, west, north, east)
    area_effects = [(("city", "locality"), (43.64, -79.41, 43.66, -79.39))]

    def apply(self, result, lat, lon): ...
```

- The fields are an area's fields (`straddles` lists them). `None` means every field.
- The extent is any area `lookup_area` takes: a box, rings or GeoJSON. `None` means anywhere. A point
  is in it by the e7 rule.
- A field straddles where the extent meets the area, edges included. The hook isn't run: its answer
  over the area isn't known.
- Declare every field the hook writes, and all of the ground it writes them on. placewise can't check
  the declaration, so one that leaves something out makes area answers wrong.
- Changing a field's name or source is changing the field. The label isn't a field: an area's label
  is composed from its uniform fields, without the hook. A hook that changes only labels declares
  `area_effects = ()`.
- An unknown field or a bad extent is a `ValueError`.

**Work caps** (`Limits`) bound the work per check. A check that would exceed one fails, so its
fields straddle. The engine never answers wrongly; it answers less.

| Cap | Default |
|---|---|
| features whose boxes meet the area, per layer | 4,096 |
| feature edges tested, per check | 4,000,000 |
| quadtree cells, per distance check or proof | 1,024 (parks near: 256) |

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
airport; tune limits; hooks that declare their effects.
`tests/engine/test_lookup_area_places.py` runs it on packs crowded with random named points,
neighbourhoods and parks.
`web/core/test/area.test.mjs` checks the wasm engine the same way over the real world pack.

## Uniform rates over real packs

These rates come from the 2026.11.1 packs, 12 packs in all: world, usa, usa-zip,
can, ind, world-parks, usa-parks, can-parks, world-postal, world-towns, world-water and
world-notable.

Method:

- 25 areas per size, centred on random land points.
- Polygons are 3 to 9 vertices around the centre, some with a hole.
- Each area was checked at 1,000 random points inside it. There were no violations in any
  of the 600 areas, nor in the 600 of the city tables below.

Each cell is how many of the 25 areas had the field uniform. A field that is empty everywhere
(for example, no admin3) counts as uniform. "18 → 22" is before → after the proofs of named points
and parks near (#42), over the same areas and points; a single number is unchanged. Locality and
regions follow city, and borough follows admin1.

**World**, land points between 60° S and 75° N:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 24 | 22 | 22 | 22 | 22 | 21 | 22 | 25 | 22 | 24 | 16 → 19 | 30 |
| polygon 0.01° | 24 | 24 | 24 | 24 | 24 | 22 | 24 | 25 | 24 | 25 | 17 → 21 | 2 |
| box 0.1° | 24 | 20 | 20 | 16 | 20 | 13 | 20 | 25 | 21 | 24 | 8 → 11 | 2 |
| polygon 0.1° | 24 | 21 | 20 → 21 | 17 | 20 | 17 | 21 | 25 | 22 | 24 | 11 → 12 | 11 |
| box 1° | 16 | 9 | 9 | 3 | 9 | 3 | 9 | 16 | 6 | 23 | 1 → 2 | 17 |
| polygon 1° | 21 | 12 | 12 | 7 | 12 | 8 | 12 | 22 | 10 | 23 | 3 | 19 |

**United States**, land points in 25–49° N, 125–67° W, where the US packs' counties, ZCTAs and
names apply:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 25 | 20 → 25 | 20 | 20 | 19 | 24 | 24 | 25 | 22 | 8 → 11 | 22 |
| polygon 0.01° | 25 | 25 | 20 → 25 | 20 | 20 | 20 | 24 | 24 | 25 | 22 | 9 → 13 | 2 |
| box 0.1° | 25 | 17 | 4 → 17 | 3 | 4 | 2 | 16 | 23 | 22 | 13 | 1 → 2 | 3 |
| polygon 0.1° | 25 | 21 | 8 → 21 | 5 → 6 | 6 → 7 | 6 | 20 | 23 | 23 | 20 | 2 → 3 | 3 |
| box 1° | 21 | 1 | 1 | 0 | 1 | 0 | 1 | 10 | 8 | 3 | 0 | 40 |
| polygon 1° | 23 | 1 | 1 | 0 | 1 | 0 | 1 | 15 | 12 | 4 | 0 | 35 |

**Canada**, land points in 43–55° N, 125–60° W (some in the US):

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 24 | 21 → 24 | 18 → 22 | 18 → 22 | 21 | 24 | 25 | 24 | 21 | 10 | 23 |
| polygon 0.01° | 25 | 24 | 23 → 24 | 19 → 23 | 19 → 23 | 23 | 24 | 25 | 24 | 22 | 10 → 11 | 3 |
| box 0.1° | 24 | 15 | 11 → 15 | 8 → 9 | 8 → 9 | 11 | 15 | 24 | 14 | 14 | 3 | 3 |
| polygon 0.1° | 25 | 19 | 15 → 19 | 12 → 15 | 12 → 14 | 15 | 19 | 24 | 20 | 16 | 6 | 10 |
| box 1° | 18 | 2 | 2 | 1 → 2 | 1 → 2 | 2 | 2 | 14 | 1 | 5 | 0 | 16 |
| polygon 1° | 20 | 4 | 4 | 2 → 4 | 2 → 4 | 4 | 4 | 17 | 6 | 10 | 0 | 12 |

**India**, land points in 9–30° N, 72–86° E:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.01° | 25 | 17 | 17 | 16 | 16 | 17 | 17 | 25 | 25 | 25 | 5 → 13 | 29 |
| polygon 0.01° | 25 | 22 | 22 | 21 | 21 | 22 | 22 | 25 | 25 | 25 | 9 → 19 | 2 |
| box 0.1° | 23 | 1 | 1 | 0 | 1 | 1 | 1 | 23 | 18 | 25 | 0 | 2 |
| polygon 0.1° | 24 | 8 | 8 | 4 | 6 | 8 | 8 | 25 | 22 | 25 | 1 → 2 | 2 |
| box 1° | 18 | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 3 | 25 | 0 | 15 |
| polygon 1° | 21 | 0 | 0 | 0 | 0 | 0 | 0 | 18 | 9 | 25 | 0 | 27 |

Random land is mostly countryside. In dense cities, where named points and parks are all around, the
difference is larger. These are 50 areas each, of about 100 m and 1 km, on land points in a box
around the city.

**Toronto**, 43.6–43.83° N, 79.6–79.15° W:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.001° | 50 | 49 | 45 → 49 | 1 → 49 | 1 → 43 | 45 | 49 | 50 | 50 | 49 | 0 → 21 | 14 |
| polygon 0.001° | 50 | 49 | 47 → 49 | 1 → 49 | 1 → 47 | 47 | 49 | 50 | 50 | 50 | 0 → 25 | 4 |
| box 0.01° | 50 | 40 | 11 → 40 | 0 → 40 | 0 → 4 | 11 | 40 | 46 | 44 | 41 | 0 → 2 | 4 |
| polygon 0.01° | 50 | 43 | 21 → 43 | 0 → 43 | 0 → 16 | 21 | 43 | 48 | 46 | 46 | 0 → 5 | 5 |

**Delhi**, 28.45–28.8° N, 77–77.35° E:

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.001° | 50 | 44 | 44 | 15 → 36 | 15 → 34 | 44 | 44 | 49 | 50 | 50 | 0 → 13 | 18 |
| polygon 0.001° | 50 | 47 | 47 | 18 → 39 | 18 → 38 | 47 | 47 | 49 | 50 | 50 | 0 → 15 | 3 |
| box 0.01° | 50 | 15 | 15 | 3 → 8 | 3 → 4 | 15 | 15 | 48 | 44 | 50 | 0 | 4 |
| polygon 0.01° | 50 | 25 | 25 | 7 → 17 | 7 → 9 | 25 | 25 | 48 | 47 | 50 | 0 | 5 |

**New York**, 40.6–40.85° N, 74.02–73.8° W (14 to 19 of the 50 cross a shore):

| Area | country | admin1 | admin2 | city | sublocality | postal | tz | airport | water | within | near | ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| box 0.001° | 36 | 36 | 33 → 36 | 27 → 33 | 27 | 33 | 36 | 49 | 36 | 50 | 0 → 2 | 17 |
| polygon 0.001° | 36 | 36 | 35 → 36 | 32 → 35 | 32 | 35 | 36 | 50 | 36 | 50 | 0 → 2 | 4 |
| box 0.01° | 31 | 27 | 6 → 27 | 1 → 6 | 1 | 6 | 27 | 40 | 31 | 42 | 0 | 5 |
| polygon 0.01° | 33 | 31 | 14 → 31 | 5 → 14 | 5 → 8 | 14 | 31 | 46 | 33 | 47 | 0 | 8 |

- The ms column is the mean time per area lookup, in Python on one core. The first row's includes
  the run's first lookups, which build the packs' indexes. In the Sandbox over world-admin, the
  page's first area lookup takes 300–350 ms for the same reason, and later ones 2–26 ms. UC4's
  budgets still hold with area lookup and its proofs in (2026-12-17: first lookup 48–51 ms,
  6.0 MB before first paint, renderer 199–203 MB).
- The score margins bound many candidates' distances over large areas: 1° areas take 12–40 ms. The
  proofs of #42 cost no more time than the searches they replace.
- In the US, admin1 is rarely uniform over 1° areas. The state comes from the US pack's county
  boundaries ("bounds"), and a 1° area almost always crosses a county line.
- City straddles in small areas mostly where a border does. In the US, that includes ZCTA borders:
  the ZIP Code has a say in the city. In India, it includes PIN area borders, as the PIN area is the
  unit its country and state are read by.
- What keeps near from being uniform is water within its reach, notable places (which reach only
  0.3–2 km, so their list does change within 1 km), and, over larger areas, entries that do swap.

Reproduce with `tests/engine/area_rates.py`, which samples and checks as the property test does
and prints one row per area kind and size:

```sh
uv run python tests/engine/area_rates.py PACK...                                     # world
uv run python tests/engine/area_rates.py PACK... --seed 12 --within 25,-125,49,-67   # United States
uv run python tests/engine/area_rates.py PACK... --seed 13 --within 43,-125,55,-60   # Canada
uv run python tests/engine/area_rates.py PACK... --seed 14 --within 9,72,30,86       # India
# Toronto; Delhi: 28.45,77.0,28.8,77.35; New York: 40.6,-74.02,40.85,-73.8
uv run python tests/engine/area_rates.py PACK... --seed 15 --areas 50 --sizes 0.001,0.01 --within 43.6,-79.6,43.83,-79.15
```
