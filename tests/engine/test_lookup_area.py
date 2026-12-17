"""Area lookup (#12, docs/area-lookup.md) on the synthetic pack (lookup_kit): a field the engine
calls uniform over a box or polygon is what `lookup` answers at every point inside it (the property
test: 1,000 random points per area), distances fall in their ranges, the area's edges and parts
behave as documented, and bad areas are refused."""

import json
import math
import random

import pytest
from lookup_kit import write_world

from placewise.engine import Geocoder
from placewise.model import AreaResult

FIELDS = ("country", "admin1", "admin2", "admin3", "city", "locality", "sublocality", "borough", "postal",
          "tz", "regions", "within", "near", "airport", "water", "disputed")  # fmt: skip


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("area"))


@pytest.fixture(scope="module")
def geo(world):
    return Geocoder(packs=[world])


def ident(r, f):
    """A field's identity: the same place, in the same relation."""
    v = getattr(r, f)
    if v is None or f in ("tz", "disputed"):
        return v
    if f in ("regions", "within"):
        return tuple(p.id for p in v)
    if f == "near":
        return tuple((e.place.id, e.relation) for e in v)
    if f in ("airport", "water"):
        return (v.place.id, v.relation)
    return (v.id, v.kind, v.name)


# --- sampling inside an area, by the engine's rule: a point is in it if its e7 rounding is ---------


def e7(x):
    return round(x * 1e7)


def _crosses(ring, p):
    y, x = p
    inside = False
    for (ya, xa), (yb, xb) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (ya > y) != (yb > y):
            dy = yb - ya
            lhs, rhs = (x - xa) * dy, (y - ya) * (xb - xa)
            if (lhs < rhs) if dy > 0 else (lhs > rhs):
                inside = not inside
    return inside


def _on(a, b, p):
    (ay, ax), (by, bx), (py, px) = a, b, p
    return (
        (bx - ax) * (py - ay) == (by - ay) * (px - ax)
        and min(ay, by) <= py <= max(ay, by)
        and (min(ax, bx) <= px <= max(ax, bx))
    )


def in_polygon(rings, p):
    """`rings` [(lat, lon) e7]: the outer ring then holes; edges count as inside."""
    if any(_on(r[i], r[(i + 1) % len(r)], p) for r in rings for i in range(len(r))):
        return True
    return sum(_crosses(r, p) for r in rings) % 2 == 1


def sample(area, n, rng):
    """`n` random points inside `area`: a (south, west, north, east) box or a list of polygons of
    [lon, lat] rings; a box's corners among them."""
    if isinstance(area, tuple):
        s, w, nn, e = area
        span = e - w if w <= e else e + 360 - w
        points = [(s, w), (s, e), (nn, w), (nn, e)]
        while len(points) < n:
            x = w + rng.uniform(0, span)
            points.append((rng.uniform(s, nn), x - 360 if x >= 180 else x))
        return points
    rings = [[[(e7(y), e7(x)) for x, y in ring] for ring in poly] for poly in area]
    xs = [x for poly in area for x, _ in poly[0]]
    ys = [y for poly in area for _, y in poly[0]]
    points = []
    while len(points) < n:
        y, x = rng.uniform(min(ys), max(ys)), rng.uniform(min(xs), max(xs))
        if any(in_polygon(r, (e7(y), e7(x))) for r in rings):
            points.append((y, x))
    return points


def multipolygon(area):
    return {
        "type": "MultiPolygon",
        "coordinates": [[[list(p) for p in ring] for ring in poly] for poly in area],
    }


def check(geo, area, n, rng):
    """Every uniform field agrees with `lookup` at `n` points inside the area; every distance is in
    its range. Returns the AreaResult."""
    a = geo.lookup_area_many([area if isinstance(area, tuple) else multipolygon(area)])[0]
    points = sample(area, n, rng)
    found = geo.lookup_many([p[0] for p in points], [p[1] for p in points])
    for f in FIELDS:
        if f in a.straddles:
            assert getattr(a.result, f) in (None, ()), f
            continue
        want = ident(a.result, f)
        for p, r in zip(points, found, strict=True):
            assert ident(r, f) == want, (area, f, p)
    for key, (low, high) in a.distances.items():
        assert low <= high
        for r in found:
            km = (
                r.airport.distance_km if key == "airport"
                else r.water.distance_km if key == "water"
                else r.near[int(key.split(".")[1])].distance_km
            )  # fmt: skip
            assert low - 1e-6 <= km <= high + 1e-6, (area, key, km)
    return a


def boxes(rng, k, size):
    out = []
    for _ in range(k):
        y, x = rng.uniform(-0.5, 3), rng.uniform(-140.8, -137.2)
        out.append((y - size / 2, x - size / 2, y + size / 2, x + size / 2))
    return out


def polygons(rng, k, size):
    out = []
    for _ in range(k):
        y, x = rng.uniform(-0.5, 3), rng.uniform(-140.8, -137.2)
        m = rng.randint(3, 9)
        ring = []
        for j in range(m):
            t = (j + rng.uniform(0, 0.8)) * 2 * math.pi / m
            r = size / 2 * rng.uniform(0.4, 1.0)
            ring.append((x + r * math.cos(t), y + r * math.sin(t)))
        poly = [ring]
        if m >= 5 and rng.random() < 0.6:  # a hole: 5+ vertices keep the centre well inside
            h = size / 30
            poly.append([(x + h * math.cos(t), y + h * math.sin(t)) for t in (0, 2.1, 4.2)])
        out.append([poly])
    return out


@pytest.mark.parametrize("size", [0.02, 0.2, 1.0])
@pytest.mark.parametrize("kind", ["box", "polygon"])
def test_uniform_fields_hold_at_1000_points_inside(geo, kind, size):
    rng = random.Random(f"{kind}{size}")
    areas = (boxes if kind == "box" else polygons)(rng, 8, size)
    uniform = 0
    for area in areas:
        uniform += len(FIELDS) - len(check(geo, area, 1000, rng).straddles)
    assert uniform  # the test tests something


def test_multipolygons_are_uniform_only_where_every_part_agrees(geo):
    rng = random.Random(3)
    north = [(-139.8, 0.6), (-139.6, 0.6), (-139.6, 0.8), (-139.8, 0.8)]
    south = [(-139.8, 0.2), (-139.6, 0.2), (-139.6, 0.4), (-139.8, 0.4)]
    beta = [(-138.8, 0.6), (-138.6, 0.6), (-138.6, 0.8), (-138.8, 0.8)]
    a = check(geo, [[north], [south]], 1000, rng)
    assert a.result.country.id == "iso:XA" and "admin1" in a.straddles and "country" not in a.straddles
    a = check(geo, [[north], [beta]], 1000, rng)
    assert "country" in a.straddles and a.result.country is None
    a = check(geo, [[north], [north[1:] + north[:1]]], 200, rng)  # the same ring twice
    assert a.result.admin1.id == "iso:XA-N"


def test_a_box_inside_one_province(geo):
    a = geo.lookup_area(0.6, -139.9, 0.9, -139.7)
    assert isinstance(a, AreaResult)
    assert a.result.country.id == "iso:XA" and a.result.admin1.id == "iso:XA-N"
    assert "country" not in a.straddles and "admin1" not in a.straddles
    assert a.result.sources["country"] == "world/countries:polygon"
    assert "North Province" in a.result.label and "Alphaland" in a.result.label
    assert -139.9 <= a.result.lon <= -139.7 and 0.6 <= a.result.lat <= 0.9
    assert a.uniform == (not a.straddles)


def test_a_box_across_a_border_straddles_it(geo):
    a = geo.lookup_area(0.6, -139.2, 0.9, -138.8)  # Alphaland | Betaland
    assert "country" in a.straddles and "admin1" in a.straddles
    assert a.result.country is None and a.result.admin1 is None
    assert "country" not in a.result.sources
    a = geo.lookup_area(0.3, -139.9, 0.7, -139.7)  # North | South Province
    assert a.result.country.id == "iso:XA" and "admin1" in a.straddles


def test_edges_are_inclusive(geo):
    # the box's north edge is the provinces' border at 0.5: its points there are in North Province
    a = geo.lookup_area(0.3, -139.9, 0.5, -139.7)
    assert a.result.country.id == "iso:XA" and "admin1" in a.straddles
    # a polygon touching the border at one vertex straddles it too
    a = geo.lookup_area(polygon=[(-139.9, 0.2), (-139.7, 0.2), (-139.8, 0.5)])
    assert ("admin1" in a.straddles) == (geo.lookup(0.5, -139.8).admin1.id != "iso:XA-S")


def test_the_antimeridian_and_the_poles(geo):
    a = geo.lookup_area(-10, 170, 10, -170)  # west > east: across the antimeridian
    b = geo.lookup_area(-10, 170, 10, 190 - 360)
    assert a == b
    assert a.result.country is None and "country" not in a.straddles
    assert geo.lookup_area(80, -180, 90, 180).result.country is None
    rng = random.Random(9)
    check(geo, (-10, 170, 10, -170), 1000, rng)
    check(geo, (85, -180, 90, 180), 200, rng)


def test_the_whole_world_straddles(geo):
    a = geo.lookup_area(-90, -180, 90, 180)
    assert "country" in a.straddles and a.result.country is None and a.result.label in ("", None)


def test_deterministic(geo):
    areas = [(0.1, -139.9, 0.9, -138.1), multipolygon([[[(-139.8, 0.6), (-139.6, 0.6), (-139.7, 0.8)]]])]
    first = geo.lookup_area_many(areas)
    assert geo.lookup_area_many(areas) == first
    assert Geocoder(packs=geo.packs).lookup_area_many(areas) == first
    assert [geo.lookup_area_many([a])[0] for a in areas] == first


def test_round_trips_through_dicts(geo):
    a = geo.lookup_area(0.6, -139.9, 0.9, -139.7)
    assert AreaResult.from_dict(a.to_dict()) == a


def test_polygon_forms(geo):
    ring = [(-139.8, 0.6), (-139.6, 0.6), (-139.6, 0.8), (-139.8, 0.8)]
    want = geo.lookup_area(polygon=ring)
    assert geo.lookup_area(polygon=[ring]) == want
    assert geo.lookup_area(polygon=[ring + ring[:1]]) == want  # closed
    assert geo.lookup_area(polygon={"type": "Polygon", "coordinates": [ring]}) == want
    feature = {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
    assert geo.lookup_area(polygon=feature) == want
    assert geo.lookup_area_many([multipolygon([[ring]])]) == [want]
    # a hole that takes the border out leaves the rest
    holed = [
        [(-139.9, 0.55), (-139.6, 0.55), (-139.6, 0.95), (-139.9, 0.95)],
        [(-139.8, 0.7), (-139.7, 0.7), (-139.75, 0.8)],
    ]
    assert geo.lookup_area(polygon=holed).result.admin1.id == "iso:XA-N"


@pytest.mark.parametrize(
    "area",
    [
        (1, -139, 0, -138),  # south > north
        (0, -139, 1, -138, 5),
        (0, -139, 91, -138),
        (0, -181, 1, -138),
        (math.nan, -139, 1, -138),
        [[(-139, 0), (-138, 0)]],  # two vertices
        [[(-139, 0), (-138, 1), (-138, 0), (-139, 1)]],  # a bow tie crosses itself
        [[(-139, 0), (-138, 0), (-138.5, 1)], [(-130, 0), (-129, 0), (-129.5, 1)]],  # a hole outside
        {"type": "Point", "coordinates": [0, 0]},
    ],
)
def test_bad_areas_are_refused(geo, area):
    with pytest.raises(ValueError):
        geo.lookup_area_many([area])


def test_a_box_or_a_polygon_not_both(geo):
    with pytest.raises(ValueError):
        geo.lookup_area(0, -139, 1, -138, polygon=[(-139, 0), (-138, 0), (-138.5, 1)])
    with pytest.raises(ValueError):
        geo.lookup_area(0, -139, 1)


# --- override rules over an area: only the fields a rule touches straddle, where it crosses -----

IDS = ("iso:XA", "iso:XB", "iso:XA-N", "iso:XA-S", "geonames:1", "geonames:3", "geonames:7",
       "ourairports:XAAA")  # fmt: skip


def _rule_area(rng, folder):
    y, x = rng.uniform(-0.5, 3), rng.uniform(-140.8, -137.2)
    kind = rng.randrange(5)
    if kind == 0:
        return {"point": {"lat": y, "lon": x}, "km": rng.uniform(1, 60)}
    if kind == 1:
        d = rng.uniform(0.02, 0.6)
        return {"bbox": {"south": y - d, "west": x - d, "north": y + d, "east": x + d}}
    if kind == 2:
        d = rng.uniform(0.05, 0.6)
        ring = [[x - d, y - d], [x + d, y], [x, y + d], [x - d, y - d]]
        name = f"area{rng.randrange(10**9)}.geojson"
        (folder / name).write_text(json.dumps({"type": "Polygon", "coordinates": [ring]}))
        return {"geojson": name}
    if kind == 3:
        return {"country": rng.choice(("XA", "XB"))}
    return {"place": rng.choice(IDS)}


def _area_rules(rng, folder, n):
    doc = {t: [] for t in ("label", "city", "add", "rename", "hide", "region", "tune")}
    for i in range(n):
        what, target = rng.randrange(9), rng.choice(IDS)
        if what == 0:
            field = rng.choice(("city", "locality", "region", "admin2", "label"))
            doc["label"].append({"within": _rule_area(rng, folder), "fields": {field: f"Label {i}"}})
        elif what == 1:
            doc["city"].append({"within": _rule_area(rng, folder), "city": f"City {i}"})
        elif what == 2:
            doc["city"].append({"locality": target, "city": f"City {i}"})
        elif what == 3:
            y, x = rng.uniform(-0.5, 3), rng.uniform(-140.8, -137.2)
            add = {"kind": rng.choice(("landmark", "region", "airport", "water")), "name": f"Place {i}",
                   "point": {"lat": y, "lon": x}, "radius_m": rng.uniform(1000, 60000)}  # fmt: skip
            if rng.random() < 0.3:
                add["within"] = _rule_area(rng, folder)
            doc["add"].append(add)
        elif what == 4:
            doc["rename"].append({"id": target, "name": f"Renamed {i}"})
        elif what == 5:
            doc["hide"].append({"id": target})
        elif what in (6, 7):
            region = {"id": f"test:region/{rng.randrange(4)}", "label": f"Region {i}"}
            if rng.random() < 0.5:
                region["members"] = {"id": [target]}
            else:
                region["polygon"] = _rule_area(rng, folder).get("geojson") or "missing.geojson"
                if region["polygon"] == "missing.geojson":
                    region = {"id": region["id"], "remove": True}
            doc["region"].append(region)
        else:
            tune = {"id": target} if rng.random() < 0.5 else {"kind": rng.choice(("airport", "locality"))}
            tune.update(rng.choice(({"tier": rng.randrange(1, 4)}, {"near_km": rng.uniform(1, 40)})))
            doc["tune"].append(tune)
    return {k: v for k, v in doc.items() if v}


def _with_rules(world, doc, folder):
    from placewise.model import Layer
    from placewise.overrides import OverrideEngine

    rules = OverrideEngine.from_documents([(Layer.APP, doc, "app", folder)])
    return Geocoder(packs=[world], overrides=rules)


@pytest.mark.parametrize("seed", range(6))
def test_override_rules_hold_over_areas(world, tmp_path, seed):
    rng = random.Random(f"rules{seed}")
    geo = _with_rules(world, _area_rules(rng, tmp_path, 30), tmp_path)
    uniform = 0
    for size in (0.02, 0.2, 1.0):
        for area in boxes(rng, 3, size) + polygons(rng, 3, size):
            uniform += len(FIELDS) - len(check(geo, area, 300, rng).straddles)
    assert uniform


def test_a_rename_keeps_the_field_uniform(world, tmp_path):
    geo = _with_rules(world, {"rename": [{"id": "iso:XA", "name": "Alpha"}]}, tmp_path)
    a = check(geo, (0.6, -139.9, 0.9, -139.7), 300, random.Random(1))
    assert a.result.country.name == "Alpha" and "country" not in a.straddles
    assert "Alpha" in a.result.label


def test_only_the_fields_a_crossing_rule_writes_straddle(world, tmp_path):
    area = (0.6, -139.9, 0.9, -139.7)
    plain = Geocoder(packs=[world]).lookup_area(*area)
    for d, want in ((0.01, "outside"), (0.5, "crossing"), (5.0, "inside")):
        doc = {"label": [{"within": {"bbox": {"south": 0.75 - d, "west": -139.3 - d, "north": 0.75 + d,
                                              "east": -139.3 + d}}, "fields": {"admin2": "Strip"}}]}  # fmt: skip
        geo = _with_rules(world, doc, tmp_path)
        a = check(geo, area, 300, random.Random(2))
        assert a.result.country == plain.result.country and "country" not in a.straddles
        if want == "crossing":
            assert set(a.straddles) == set(plain.straddles) | {"admin2"}
        else:
            assert set(a.straddles) == set(plain.straddles) - {"admin2"} or want == "outside"
            assert (a.result.admin2 is not None and a.result.admin2.name == "Strip") == (want == "inside")


def test_an_added_airport_over_an_area(world, tmp_path):
    area = (0.6, -139.9, 0.9, -139.7)
    for km, crossing in ((200, False), (10, True)):
        doc = {"add": [{"kind": "airport", "name": "Strip", "point": {"lat": 0.75, "lon": -139.8},
                        "radius_m": km * 1000}]}  # fmt: skip
        a = check(_with_rules(world, doc, tmp_path), area, 300, random.Random(3))
        assert ("airport" in a.straddles) == crossing
        if not crossing:
            assert a.result.airport.place.name == "Strip"
            low, high = a.distances["airport"]
            assert low == a.result.airport.distance_km and high > low


def test_tune_near_km_straddles_only_where_it_crosses(world, tmp_path):
    area = (0.6, -139.9, 0.9, -139.7)
    for limit in (1, 30, 1000):
        doc = {"tune": [{"kind": "airport", "near_km": limit}]}
        check(_with_rules(world, doc, tmp_path), area, 300, random.Random(4))


def test_opaque_override_hooks_straddle_everything(world):
    class Hook:
        def apply(self, result, lat, lon):
            return result

    a = Geocoder(packs=[world], overrides=Hook()).lookup_area(0.6, -139.9, 0.9, -139.7)
    assert set(a.straddles) == set(FIELDS) and a.result.country is None


def test_worldview_and_languages_as_in_lookup(geo):
    for view in (None, ["xa"], ["xb"]):
        a = geo.lookup_area(0.6, -138.4, 0.9, -138.1, worldview=view)  # Zed Peninsula
        r = geo.lookup(0.75, -138.25, worldview=view)
        assert ident(a.result, "country") == ident(r, "country")
        assert ident(a.result, "admin1") == ident(r, "admin1")
