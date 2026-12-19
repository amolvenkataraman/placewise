"""Override rules over an area (docs/area-lookup.md, "Override rules"): only the fields a rule
touches straddle, and only where its area crosses the lookup area; every uniform field still holds
at random points inside (the property test of test_lookup_area, with random rules)."""

import dataclasses
import json
import random

import pytest
from lookup_kit import write_world
from test_lookup_area import FIELDS, boxes, check, polygons

from placewise.engine import Geocoder
from placewise.model import Place, PlaceKind


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("area-rules"))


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
        bbox = {"south": 0.75 - d, "west": -139.3 - d, "north": 0.75 + d, "east": -139.3 + d}
        doc = {"label": [{"within": {"bbox": bbox}, "fields": {"admin2": "Strip"}}]}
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


CITY_BOX = (0.4, -139.6, 0.8, -139.2)


class CityHook:
    """Names the city inside CITY_BOX, and says so."""

    area_effects = ((("city",), CITY_BOX),)

    def apply(self, result, lat, lon):
        south, west, north, east = CITY_BOX
        if south <= lat <= north and west <= lon <= east:
            return dataclasses.replace(result, city=Place("app:1", "App City", PlaceKind.LOCALITY))
        return result


def test_a_hook_that_declares_its_effects_straddles_only_those(world):
    plain, geo = Geocoder(packs=[world]), Geocoder(packs=[world], overrides=CityHook())
    rng = random.Random(7)
    for size in (0.02, 0.2, 1.0):
        for area in boxes(rng, 6, size) + polygons(rng, 6, size):
            check(geo, area, 300, rng)
    for area, meets in (
        ((0.55, -139.5, 0.6, -139.4), True),  # inside the extent
        ((0.6, -139.9, 0.9, -139.5), True),  # across its edge
        ((0.8, -139.9, 0.9, -139.2), True),  # along it
        ((0.6, -139.9, 0.9, -139.7), False),
    ):
        a, want = geo.lookup_area(*area), plain.lookup_area(*area)
        assert set(a.straddles) == set(want.straddles) | ({"city"} if meets else set())
        assert (a.result.city is None) or not meets
        if not meets:
            assert a == want


def test_declared_effects_may_be_anywhere_or_nothing_and_take_any_area(world):
    area, plain = (0.6, -139.9, 0.9, -139.7), Geocoder(packs=[world])
    want = set(plain.lookup_area(*area).straddles)
    ring = [(-139.95, 0.5), (-139.75, 0.5), (-139.75, 0.7)]
    for effects, more in (
        ((), set()),  # only what an area's answer doesn't have, such as the label
        (((None, None),), set(FIELDS)),
        (((["country", "tz"], None),), {"country", "tz"}),
        ((((), None), (("airport",), ring)), {"airport"}),
        (((None, (2, -139, 3, -138)),), set()),
        (((("near",), {"type": "Polygon", "coordinates": [ring]}),), {"near"}),
    ):
        hook = CityHook()
        hook.area_effects = effects
        a = Geocoder(packs=[world], overrides=hook).lookup_area(*area)
        assert set(a.straddles) == want | more, effects
        assert "airport" not in a.distances or "airport" not in more
    for bad in (((("label",), None),), ((None, (1, 0, 0, 1)),)):
        hook = CityHook()
        hook.area_effects = bad
        with pytest.raises(ValueError):
            Geocoder(packs=[world], overrides=hook).lookup_area(*area)
