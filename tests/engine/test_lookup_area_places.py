"""Area lookup over the country packs' named points (docs/area-lookup.md, "Scores and nearest
places"): the property test of test_lookup_area on synthetic packs crowded with random ones, and
small areas whose city is proven with candidates all around."""

import random

import numpy as np
import pytest
from test_lookup_area import check, polygons

from placewise.engine import Geocoder
from placewise.packs import LayerData
from tests.engine.naming import naming_kit as kit

GENERIC = ("Community", "Hamlet", "Village", "Neighbourhood", "Locality", "Urban Community")
NAMES = ("Toronto", "Mississauga", "Banff", "Elm", "Oak", "Ash", "Fir", "Yew")


def _around(y, x, size):
    return (y - size / 2, x - size / 2, y + size / 2, x + size / 2)


def _hold(geo, rng, south, west, north, east, fields):
    """The property test on random areas of the box; per size, how often each field was proven."""
    proven = {}
    for size in (0.001, 0.01, 0.05):
        counts = dict.fromkeys(fields, 0)
        for k in range(40):
            y, x = rng.uniform(south, north), rng.uniform(west, east)
            area = _around(y, x, size)
            if k % 4 == 0:
                ring = polygons(rng, 1, size)[0][0][0]  # moved from where that kit draws it
                (x0, y0) = ring[0]
                area = [[[(x + a - x0, y + b - y0) for a, b in ring]]]
            a = check(geo, area, 150, rng)
            for f in fields:
                counts[f] += f not in a.straddles
        proven[size] = counts
    return proven


@pytest.fixture(scope="module")
def canada(tmp_path_factory):
    rng = random.Random("cgndb")
    rows = [
        (f"cgndb:R{i}", f"{rng.choice(NAMES)} {i}" if i % 3 else rng.choice(NAMES), rng.choice(GENERIC),
         rng.choice((1_200_000, 250_000, 145_000)), rng.uniform(10.3, 11), rng.uniform(-148.9, -148))
        for i in range(700)
    ]  # fmt: skip
    out = tmp_path_factory.mktemp("area-canada")
    return Geocoder(packs=[kit.write_world(out), kit.write_ca(out, named=rows)])


def test_canadas_named_points_hold(canada):
    proven = _hold(canada, random.Random(1), 10.35, -148.85, 10.95, -148.05,
                   ("city", "locality", "sublocality"))  # fmt: skip
    assert proven[0.001]["city"] > 30 and proven[0.001]["sublocality"] > 20
    assert 0 < proven[0.01]["sublocality"] < proven[0.001]["sublocality"]
    assert proven[0.05]["sublocality"] < 5  # no more than the truth


def test_a_small_area_among_named_points_has_its_city(canada):
    a = canada.lookup_area(*_around(10.8, -148.7, 0.001))  # in Toronto, points all around
    assert a.result.city.name == "Toronto" and a.result.locality.name == "Toronto"
    # what the neighbourhood is doesn't touch the city
    wide = canada.lookup_area(*_around(10.8, -148.7, 0.1))
    assert "sublocality" in wide.straddles and wide.result.city.name == "Toronto"


@pytest.fixture(scope="module")
def india(tmp_path_factory):
    rng = random.Random("hoods")
    box = (10.5, -147.5, 11, -147)
    cities = kit.polygons(
        "cities",
        [((10.5, -147.5, 11, -147.25), "lgd:ulb:1", "Bengaluru", "IN-KA"),
         ((10.5, -147.25, 11, -147), "lgd:ulb:2", "Hosur", "IN-KA")],
        ("id", "name", "state"),
    )  # fmt: skip
    n = 1500
    hoods = LayerData(
        "neighbourhoods", "point",
        {"id": [f"pin:{i}" for i in range(n)], "name": [f"Nagar {i % 900}" for i in range(n)],
         "city": [rng.choice(("lgd:ulb:1", "lgd:ulb:1", "lgd:ulb:2")) for _ in range(n)],
         "pincode": [rng.choice(("560066", "560001", "560001")) for _ in range(n)]},
        ("synthetic",), lat=np.array([rng.uniform(box[0], box[2]) for _ in range(n)]),
        lon=np.array([rng.uniform(box[1], box[3]) for _ in range(n)]),
    )  # fmt: skip
    out = tmp_path_factory.mktemp("area-india")
    return Geocoder(packs=[kit.write_world(out), kit.write_in(out, extra=(cities, hoods))])


def test_indias_neighbourhoods_hold(india):
    proven = _hold(india, random.Random(2), 10.55, -147.45, 10.95, -147.05, ("city", "sublocality"))
    assert proven[0.001]["city"] > 35 and proven[0.001]["sublocality"] > 20
    assert proven[0.01]["sublocality"] < proven[0.001]["sublocality"]
