"""Area lookup over the country packs' named points and over parks (docs/area-lookup.md, "Scores and
nearest places" and "Parks near"): the property test of test_lookup_area on synthetic packs crowded
with random ones, and small areas whose city and parks are proven with candidates all around."""

import random

import numpy as np
import pytest
from lookup_kit import CREATED, box_feature, write_world
from parks_kit import write_parks
from test_lookup_area import check, polygons

from placewise.engine import Geocoder
from placewise.packs import LayerData, write_pack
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


def _crowded_parks(out, rng):
    """Outlines in parts, and circles that overlap them, each other and one another's names."""
    west, south = -140.0, 0.0
    rows = []
    for i in range(60):
        y, x = south + rng.uniform(0, 1), west + rng.uniform(0, 1)
        park = f"pad-us:xa:p{i // 2}"  # two parts each
        h, w = rng.uniform(0.005, 0.05), rng.uniform(0.005, 0.05)
        rows.append((f"{park}#{i}", park, f"Park {i // 2}", rng.randint(1, 4), (y, x, y + h, x + w)))
    outlines = LayerData(
        "parks_state", "polygon",
        {"id": [r[0] for r in rows], "park": [r[1] for r in rows], "name": [r[2] for r in rows],
         "tier": np.array([r[3] for r in rows], dtype=np.uint8), "designation": ["State Park"] * len(rows),
         "area_km2": np.array([10.0] * len(rows), dtype=np.float32), "aliases": [""] * len(rows)},
        ("synthetic",), features=[box_feature(*r[4], fid=r[0]) for r in rows],
    )  # fmt: skip
    n = 50
    points = LayerData(
        "park_points", "point",
        {"id": [f"wikidata:Q{i}" for i in range(n)], "name": [f"Park {i}" for i in range(n)],
         "tier": np.array([rng.randint(1, 3) for _ in range(n)], dtype=np.uint8),
         "designation": ["park"] * n, "area_km2": np.array([20.0] * n, dtype=np.float32),
         "radius_km": np.array([rng.choice((0, 1, 5, 15)) for _ in range(n)], dtype=np.float32)},
        ("synthetic",), lat=np.array([south + rng.uniform(0, 1) for _ in range(n)]),
        lon=np.array([west + rng.uniform(0, 1) for _ in range(n)]),
    )  # fmt: skip
    return (
        write_pack(out, "usa-parks", "2026.11", [outlines], created=CREATED),
        write_pack(out, "world-parks", "2026.11", [points], created=CREATED),
    )


@pytest.mark.parametrize("seed", range(3))
def test_crowded_parks_hold(tmp_path, seed):
    rng = random.Random(f"parks{seed}")
    geo = Geocoder(packs=[write_world(tmp_path), *_crowded_parks(tmp_path, rng)])
    proven = _hold(geo, rng, 0.05, -139.95, 0.95, -139.05, ("near",))
    assert proven[0.001]["near"] > 20 and proven[0.05]["near"] < proven[0.001]["near"]


def test_parks_near_a_small_area(tmp_path):
    geo = Geocoder(packs=[write_world(tmp_path), *write_parks(tmp_path)])
    a = check(geo, _around(0.47, -139.75, 0.01), 300, random.Random(4))  # south of North Forest
    assert "near" not in a.straddles
    assert [e.place.name for e in a.result.near][-2:] == ["North Forest", "Alpha National Park"]
    k = len(a.result.near) - 2
    low, high = a.distances[f"near.{k}"]
    assert low < 8.9 < high  # 0.08 degrees from its border
    # at the distance a park stops counting (North Forest's, 10 km), and where two are as near as each other
    a = check(geo, _around(0.46, -139.75, 0.01), 300, random.Random(4))
    assert "near" in a.straddles
    check(geo, (0.1, -139.99, 0.45, -139.5), 300, random.Random(5))
    check(geo, (0.114, -139.31, 0.116, -139.305), 300, random.Random(6))  # between Town Green's parts
