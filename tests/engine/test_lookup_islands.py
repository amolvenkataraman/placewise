"""Islands the world pack doesn't draw: an official municipal unit that holds a point outside every
country polygon gives it its country and admin 1 (crates/placewise-engine, islands.rs)."""

import dataclasses
import random

import pytest
from lookup_kit import box_feature, write_world
from municipal_kit import drawn, layer, write
from test_lookup_area import check

from packbuild import municipal
from placewise.engine import Geocoder
from placewise.model import Match, Relation

ISLE = (0.75, -140.5)  # 55 km west of Alphaland, whose units' sea reaches 22 km
NEAR_ISLE = (0.75, -140.05)  # 5.6 km off
SOURCE = "xaa/admin2:polygon"
MAIN = (0.5, -139.99, 0.6, -139.9)  # the district's part on the mainland, in North Province
ISLES = [
    ("xaa:i", "Isle District", "XA", [MAIN, (0.70, -140.55, 0.80, -140.45), (0.70, -140.06, 0.80, -140.04)]),
]


def units(rows=ISLES):
    """Official units of several outlines each."""
    from placewise.model import Feature

    features = [
        Feature(tuple(o for box in boxes for o in box_feature(*box).outlines), id=i)
        for i, _, _, boxes in rows
    ]
    named = [(None, i, name, country, "district") for i, name, country, _ in rows]
    return municipal.official(layer("admin2", named, features=features))


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("islands-world"))


@pytest.fixture(scope="module")
def geo(world, tmp_path_factory):
    return Geocoder(packs=[world, write(tmp_path_factory.mktemp("islands"), "xaa", [units()])])


def test_an_official_unit_is_land_of_its_country(geo, world):
    assert Geocoder(packs=[world]).lookup(*ISLE).country is None
    r = geo.lookup(*ISLE)
    assert (r.country.id, r.admin1.id, r.admin2.id, r.city.id) == ("iso:XA", "iso:XA-N", "xaa:i", "xaa:i")
    assert r.sources["country"] == r.sources["city"] == SOURCE
    assert r.matches["country"] == Match(Relation.WITHIN, 0.0)
    assert r.matches["admin1"].relation is Relation.NEAR  # its polygon ends 50 km away
    assert r.label == "Isle District, North Province, Alphaland"
    assert geo.lookup(0.75, -140.6).country is None  # beside the island


def test_in_the_territorial_sea_the_island_is_land_too(geo, world):
    assert Geocoder(packs=[world]).lookup(*NEAR_ISLE).matches["country"].relation is Relation.OFFSHORE
    r = geo.lookup(*NEAR_ISLE)
    assert r.country.id == "iso:XA" and r.matches["country"].relation is Relation.WITHIN
    assert r.admin1.id == "iso:XA-N"


def test_a_drawn_unit_makes_no_land(world, tmp_path):
    rows = [((0.70, -140.55, 0.80, -140.45), "drawn:XA:9", "Drawn Isle", "XA", "town")]
    geo = Geocoder(packs=[world, write(tmp_path, "xaa-towns", [drawn(rows, geonames=None)])])
    r = geo.lookup(*ISLE)
    assert r.country is None and r.city is None


def test_another_nearest_country_or_two_claims_stay_as_they_were(world, tmp_path):
    plain = Geocoder(packs=[world])
    box = (0.70, -140.06, 0.80, -140.04)
    geo = Geocoder(packs=[world, write(tmp_path / "b", "xbb", [units([("xbb:1", "Isle", "XB", [box])])])])
    a, b = geo.lookup(*NEAR_ISLE), plain.lookup(*NEAR_ISLE)
    assert a == dataclasses.replace(b, data_version=a.data_version)
    far = (0.70, -140.55, 0.80, -140.45)
    both = [("xaa:1", "Isle", "XA", [far]), ("xbb:1", "Isle", "XB", [far])]
    geo = Geocoder(packs=[world, write(tmp_path / "two", "two", [units(both)])])
    assert geo.lookup(*ISLE).country is None


def test_disputed_ground_and_its_sea_are_left_to_the_register(tmp_path):
    from worldview_kit import write_world as disputed_world

    world = disputed_world(tmp_path / "w")
    reef = (13.6, -149.45, 13.75, -149.2)  # Far Reef, held by XD, and 10 km west of it
    away = (14.8, -149.3, 14.9, -149.2)  # 120 km north
    rows = [("xaa:r", "Reef", "XA", [reef]), ("xcc:1", "Away", "XC", [away])]
    geo, plain = Geocoder(packs=[world, write(tmp_path, "xaa", [units(rows)])]), Geocoder(packs=[world])
    for p in ((13.68, -149.27), (13.68, -149.4)):
        a, b = geo.lookup(*p), plain.lookup(*p)
        assert (a.country, a.disputed, a.city) == (b.country, b.disputed, b.city)
    # a view that reports the whole country as another's reports its islands so
    assert geo.lookup(14.85, -149.25).country.id == "iso:XC"
    assert geo.lookup(14.85, -149.25, worldview="xa").country.id == "iso:XA"


@pytest.mark.parametrize("size", [0.01, 0.08])
def test_uniform_countries_hold_at_every_point_inside(geo, size):
    rng = random.Random(f"islands{size}")
    uniform = mixed = 0
    for y, x in (ISLE, (0.70, -140.50), (0.80, -140.45), NEAR_ISLE, (0.70, -140.06)):
        for _ in range(8):
            lat, lon = y + rng.uniform(-0.6, 0.6) * size, x + rng.uniform(-0.6, 0.6) * size
            a = check(geo, (lat - size / 2, lon - size / 2, lat + size / 2, lon + size / 2), 120, rng)
            uniform += "country" not in a.straddles
            mixed += "country" in a.straddles
    assert uniform and mixed
