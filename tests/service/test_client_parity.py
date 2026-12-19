"""A Client stands in for a Geocoder: the same methods and arguments, and the same answers."""

import inspect
import math

import numpy as np
import pytest
from lookup_kit import write_world

from placewise.engine import Geocoder
from placewise.service import BadRequestError, CachedGeocoder, Client

SHARED = ("lookup", "lookup_many", "lookup_area", "lookup_area_many", "find", "suggest", "get", "outline",
          "parse")  # fmt: skip
TRIANGLE = [(-139, 0), (-138, 0), (-138.5, 1)]


@pytest.fixture(scope="module")
def geo(tmp_path_factory):
    return Geocoder(packs=[write_world(tmp_path_factory.mktemp("world"))])


@pytest.fixture(params=["server", "cached"])
def client(geo, serve, request):
    server = serve(geocoder=geo if request.param == "server" else CachedGeocoder(geo))
    return Client(f"http://127.0.0.1:{server.server_address[1]}")


def test_every_public_geocoder_method_is_the_clients_too():
    public = {n for n, v in vars(Geocoder).items() if callable(v) and not n.startswith("_")}
    assert public == set(SHARED)


@pytest.mark.parametrize("name", [n for n in SHARED if n != "get"])
def test_methods_take_the_same_arguments(name):
    theirs, ours = (inspect.signature(getattr(c, name)).parameters for c in (Client, Geocoder))
    assert [(p.name, p.default) for p in theirs.values()] == [(p.name, p.default) for p in ours.values()]


def test_near_and_altitude_reach_the_engine(geo, client):
    at = (0.75, -138.25)
    assert client.lookup(*at, near=False) == geo.lookup(*at, near=False)
    assert client.lookup(*at, altitude_m=9000) == geo.lookup(*at, altitude_m=9000)
    assert client.lookup(*at) == geo.lookup(*at)  # after near=False: the cache keeps them apart
    lats, lons = np.array([0.75, 0.2, 40.0]), np.array([-138.25, -138.9, -30.0])
    for altitude in (None, 50.0, [10.0, math.nan, 12000.0]):
        got = client.lookup_many(lats, lons, near=False, altitude_m=altitude)
        assert got == geo.lookup_many(lats, lons, near=False, altitude_m=altitude)
    with pytest.raises(ValueError, match="altitudes"):
        client.lookup_many([0, 1], [0, 1], altitude_m=[1.0])


def test_areas_answer_as_in_process(geo, client):
    box, polygon = (0.6, -138.4, 0.9, -138.1), {"type": "Polygon", "coordinates": [TRIANGLE]}
    assert client.lookup_area(*box) == geo.lookup_area(*box)
    assert client.lookup_area(polygon=polygon, near=False) == geo.lookup_area(polygon=polygon, near=False)
    areas = [box, np.array([TRIANGLE]).tolist(), [np.array(TRIANGLE)]] * 40  # more than one request holds
    assert client.lookup_area_many(areas) == geo.lookup_area_many(areas)
    assert client.lookup_area_many([]) == []
    with pytest.raises(ValueError):
        client.lookup_area(*box, polygon=polygon)
    with pytest.raises(BadRequestError):
        client.lookup_area(5, -139, 4, -138)


def test_suggest_and_parse_answer_as_in_process(geo, client):
    assert client.suggest("0.75, -138.25") == geo.suggest("0.75, -138.25") != []
    assert client.parse(["Remote (US)", "London"], context="CA") == geo.parse(
        ["Remote (US)", "London"], context="CA"
    )
