"""Area lookups over municipal units and postcode areas (crates/placewise-engine, area.rs): a field
called uniform is what a lookup answers everywhere in the area (test_lookup_area's property test)."""

import random

import pytest
from lookup_kit import write_world
from municipal_kit import STRETCHED, areas, drawn, official, write
from postal_kit import write_postal
from test_lookup_area import check, polygons
from towns_kit import write_towns

from placewise.engine import Geocoder


@pytest.fixture(scope="module")
def geo(tmp_path_factory):
    out = tmp_path_factory.mktemp("municipal-area")
    layers = [official(), drawn(), areas()]
    return Geocoder(
        packs=[write_world(out), write_towns(out, STRETCHED), write(out, "xaa", layers), write_postal(out)]
    )


# around the units' borders: a corner where three meet, the overlap, the coast, the drawn towns
PLACES = [(0.75, -139.40), (0.545, -139.92), (0.52, -139.997), (0.60, -139.60), (0.10, -139.5), (0.7, -139.3)]


@pytest.mark.parametrize("size", [0.004, 0.03, 0.2])
def test_uniform_towns_hold_at_every_point_inside(geo, size):
    rng = random.Random(f"municipal{size}")
    uniform = mixed = 0
    for y, x in PLACES:
        for k in range(12):
            lat, lon = y + rng.uniform(-1.2, 1.2) * size, x + rng.uniform(-1.2, 1.2) * size
            area = (lat - size / 2, lon - size / 2, lat + size / 2, lon + size / 2)
            if k % 3 == 0:
                ring = polygons(rng, 1, size)[0][0][0]
                area = [[[(lon + a - ring[0][0], lat + b - ring[0][1]) for a, b in ring]]]
            a = check(geo, area, 150, rng)
            uniform += "city" not in a.straddles
            mixed += "city" in a.straddles
    assert mixed and (uniform or size > 0.1)


def test_a_box_inside_a_unit_has_one_town_whatever_the_outline_does(geo):
    a = geo.lookup_area(0.70, -139.39, 0.80, -139.31)
    assert "city" not in a.straddles and "locality" not in a.straddles
    assert a.result.city.id == "geonames:2"


def test_a_box_across_a_limit_has_none(geo):
    a = geo.lookup_area(0.70, -139.42, 0.72, -139.38)
    assert {"city", "locality"} <= set(a.straddles) and a.result.city is None
    a = geo.lookup_area(0.20, -139.41, 0.21, -139.39)  # a drawn town and postcode area's edge
    assert {"city", "postal"} <= set(a.straddles)
