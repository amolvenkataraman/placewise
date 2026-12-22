"""get() answers the ids of places the search index leaves out (#61): a row its name spec skips (a
postcode's second point, an India-view piece), a layer with no index (world-towns' outlines), and
the disputed areas of a world pack whose index leaves them all out. Search still doesn't find them
by name. A row with no name is no place, and a layer of facts about an area holds none."""

import numpy as np
import pytest
from worldview_kit import write_world

from placewise.engine import Geocoder
from placewise.model import Feature, Outline
from placewise.packs import LayerData, NameData, write_pack
from tests.engine.lookup_kit import CREATED, box_feature
from tests.search.search_kit import world_layers, world_names

FAROUT = "geonames:7"  # Farout Reef: a city the world pack's index leaves out
TOWN_BOX = (0.70, -139.62, 0.80, -139.40)
# an L: the middle of its box is outside it
ELL = ((0.0, -139.0), (0.0, -138.0), (0.2, -138.0), (0.2, -138.8), (1.0, -138.8), (1.0, -139.0))


def _towns():
    return LayerData(
        "towns",
        "polygon",
        {"id": ["ghs:XA:1", "ghs:XA:2"], "name": ["Alpha City", "Elbow"], "country": ["XA", "XA"]},
        ("synthetic",),
        features=[box_feature(*TOWN_BOX), Feature(outlines=(Outline((ELL,)),))],
    )


def _facts():
    columns = {"id": ["fact:XA"], "name": ["Alphaland"], "currency": ["XAD"]}
    return LayerData("facts", "point", columns, ("synthetic",), lat=np.array([0.5]), lon=np.array([-139.5]))


@pytest.fixture(scope="module")
def geo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("unindexed")
    layers = world_layers()
    rows = [r for r in world_names(layers) if not (r[1] == "cities" and r[2] == 6)]
    world = write_pack(tmp, "world", "2026.11", layers, created=CREATED, names=NameData.from_rows(rows))
    towns = write_pack(tmp, "towny", "2026.11", [_towns(), _facts()], created=CREATED)
    return Geocoder(packs=[world, towns])


def test_a_row_the_index_leaves_out_answers_get(geo):
    e = geo.get(FAROUT)
    assert (e.place.id, e.place.name, e.place.kind) == (FAROUT, "Farout Reef", "locality")
    assert (e.point.lat, e.point.lon) == (0.75, -140.6)
    assert [x.place.id for x in geo.find("Farout Reef")] == []  # left out of search on purpose
    assert geo.get("geonames:1").place.name == "Alpha City"  # found through the index, as before


def test_a_layer_with_no_index_answers_get(geo):
    e = geo.get("ghs:XA:1")
    assert (e.place.id, e.place.name, e.place.kind) == ("ghs:XA:1", "Alpha City", "locality")
    south, west, north, east = TOWN_BOX
    assert south < e.point.lat < north and west < e.point.lon < east
    assert (e.bbox.south, e.bbox.west, e.bbox.north, e.bbox.east) == pytest.approx(TOWN_BOX)
    assert e.radius_km > 0
    assert geo.get("ghs:XA:1", geometry=True).outline is not None
    assert all(x.place.id != "ghs:XA:1" for x in geo.find("Alpha City", limit=10))


def test_the_point_of_an_outline_with_no_index_is_inside_it(geo):
    e = geo.get("ghs:XA:2")
    lat, lon = e.point.lat, e.point.lon
    in_foot = 0.0 <= lat <= 0.2 and -139.0 <= lon <= -138.0
    in_stem = 0.0 <= lat <= 1.0 and -139.0 <= lon <= -138.8
    assert in_foot or in_stem


def test_within_takes_an_id_with_no_index(geo):
    assert [x.place.id for x in geo.find("Alpha City", within="ghs:XA:1")][:1] == ["geonames:1"]
    assert geo.find("Tinyville", within="ghs:XA:1") == []  # east of the town


def test_a_layer_of_facts_is_not_answered(geo):
    with pytest.raises(KeyError, match="no place with id"):
        geo.get("fact:XA")


def test_disputed_areas_of_a_world_with_no_index_answer_get(tmp_path):
    geo = Geocoder(packs=[write_world(tmp_path)])
    e = geo.get("ne:1")
    assert (e.place.id, e.place.name, e.place.kind) == ("ne:1", "North Strip", "region")
    assert 10.8 < e.point.lat < 11 and -149 < e.point.lon < -148
    # an unassigned admin-1 sliver has no name: no lookup answers it, and get() doesn't either
    with pytest.raises(KeyError, match="no place with id"):
        geo.get("ne:EEE+99?")
