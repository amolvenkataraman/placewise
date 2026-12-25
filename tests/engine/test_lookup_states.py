"""The admin1 a point is in from a pack's official states (crates/placewise-engine, states.rs), over
Natural Earth's approximate line."""

from dataclasses import replace

import pytest
from states_kit import SINCE, SOURCE, UNITS, UNUSABLE, WORLDVIEW_UNITS, write, write_named_world
from worldview_kit import write_world as write_disputed

from placewise.engine import Geocoder
from placewise.model import PlaceKind

BETWEEN = (0.53, -139.6)  # north of the world pack's line, south of the official one
NORTH = (0.75, -139.6)
EAST = (0.75, -139.2)
COAST = (0.75, -139.999)  # 0.44 km off North Province's shore, as its file draws it
BETALAND = (0.75, -138.97)  # in Betaland, and in East Province as its own file draws it


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_named_world(tmp_path_factory.mktemp("states-world"))


@pytest.fixture(scope="module")
def pack(tmp_path_factory):
    return write(tmp_path_factory.mktemp("states"), "xaa-states", UNITS, ["XA"])


@pytest.fixture(scope="module")
def before(world):
    return Geocoder(packs=[world])


@pytest.fixture(scope="module")
def geo(world, pack):
    return Geocoder(packs=[world, pack])


def same(a, b):
    """Whether two answers differ in nothing but the packs they name."""
    return replace(a, data_version="") == replace(b, data_version="")


def test_the_official_line_decides_and_is_the_source(geo, before):
    old, new = before.lookup(*BETWEEN), geo.lookup(*BETWEEN)
    assert old.admin1.id == "iso:XA-N" and old.sources["admin1"] == "world/admin1:polygon"
    assert new.admin1.id == "iso:XA-S" and new.sources["admin1"] == SOURCE
    assert new.country == old.country and new.sources["country"] == old.sources["country"]


def test_a_linked_state_is_the_world_packs_place(geo, before):
    r = geo.lookup(*NORTH)
    assert r.admin1 == before.lookup(*NORTH).admin1  # its names, not the file's "Province du Nord"
    assert geo.get("iso:XA-N").place == before.get("iso:XA-N").place
    assert r.sources["admin1"] == SOURCE


def test_a_state_the_world_pack_lacks_answers_itself(geo):
    r = geo.lookup(*EAST)
    assert (r.admin1.id, r.admin1.name, r.admin1.kind) == ("iso:XA-E", "East Province", PlaceKind.ADMIN1)
    assert r.admin1.codes["iso"] == "XA-E" and r.admin1.codes["country"] == "XA"
    assert r.sources["admin1"] == SOURCE
    assert "East Province, Alphaland" in r.label
    found = geo.get("iso:XA-E").place
    assert (found.id, found.name, found.kind) == ("iso:XA-E", "East Province", PlaceKind.ADMIN1)
    assert geo.find("East Province")[0].place.id == "iso:XA-E"
    # the world pack's place is found by the world pack's names, not by the file's
    assert "iso:XA-N" not in [e.place.id for e in geo.find("Province du Nord")]


def test_off_the_files_shore_the_nearest_state_only_corrects(geo, before):
    # North Province by both: the world pack's own polygon holds the point, and stays the source
    r = geo.lookup(*COAST)
    assert r.admin1 == before.lookup(*COAST).admin1 and r.sources["admin1"] == "world/admin1:polygon"
    west = geo.lookup(0.52, -140.0005)  # off South Province; the world pack's nearest is North
    assert west.admin1.id == "iso:XA-S" and west.sources["admin1"] == "xaa-states/states:nearest"


def test_a_countrys_file_never_moves_the_country(geo, before):
    assert same(geo.lookup(*BETALAND), before.lookup(*BETALAND))
    assert geo.lookup(*BETALAND).country.id == "iso:XB"


def test_drawn_units_and_other_countries_ids_never_answer(world, tmp_path, before):
    geo = Geocoder(packs=[world, write(tmp_path, "xbb-states", UNUSABLE, ["XB"])])
    for lat, lon in ((0.3, -138.8), (0.9, -138.6)):
        assert same(geo.lookup(lat, lon), before.lookup(lat, lon))


def test_a_batch_an_area_and_a_table_agree_with_lookup(geo):
    points = [BETWEEN, NORTH, EAST, COAST, BETALAND]
    for (lat, lon), r in zip(points, geo.lookup_many(*zip(*points, strict=True)), strict=True):
        assert r == geo.lookup(lat, lon)
    assert geo.lookup_area(0.7, -139.25, 0.8, -139.15).result.admin1.id == "iso:XA-E"
    assert geo.lookup_area(0.51, -139.6, 0.54, -139.5).result.admin1.id == "iso:XA-S"
    over_the_old_line = geo.lookup_area(0.4, -139.6, 0.54, -139.5)  # South on both sides, not proven
    assert over_the_old_line.result.admin1 is None and "admin1" in over_the_old_line.straddles
    assert geo.lookup_area(0.5, -139.6, 0.6, -139.5).result.admin1 is None  # over the official one
    assert geo.lookup_area(0.7, -139.35, 0.8, -139.25).result.admin1 is None  # North and East


def test_a_state_that_is_gone_never_answers_beside_the_border(world, before, tmp_path):
    """Busia, 1.1 km outside Kenya's own outline, was in Western, a province ended in 2013."""
    strip, west = (0.99, -139.6), (0.8, -139.98)  # 2 and 9 km from the Midlands
    assert before.lookup(*strip).admin1.id == before.lookup(*west).admin1.id == "iso:XA-N"
    plain = Geocoder(packs=[world, write(tmp_path / "a", "xaa-states", SINCE, ["XA"])])
    assert plain.lookup(*strip).admin1.id == "iso:XA-N"  # nothing says it is gone
    gone = write(tmp_path / "b", "xaa-states", SINCE, ["XA"], replaces=["iso:XA-N", ""])
    geo = Geocoder(packs=[world, gone])
    for p in (strip, west):
        r = geo.lookup(*p)
        assert r.admin1.id == "iso:XA-M" and r.sources["admin1"] == "xaa-states/states:nearest"
    assert "admin1" in geo.lookup_area(0.98, -139.6, 0.99, -139.5).straddles  # as off a shore: not proven
    # a state that still is one keeps its ground there, and nothing reaches 10 km out
    for p in ((0.2, -139.25), (0.9, -139.19)):
        assert same(geo.lookup(*p), before.lookup(*p))
    assert geo.get("iso:XA-N").place.name == "North Province"  # an old id still opens


def test_no_order_of_packs_matters(world, pack):
    a, b = Geocoder(packs=[world, pack]), Geocoder(packs=[pack, world])
    for p in (BETWEEN, NORTH, EAST, COAST, BETALAND):
        assert same(a.lookup(*p), b.lookup(*p))


@pytest.fixture(scope="module")
def disputed(tmp_path_factory):
    return write_disputed(tmp_path_factory.mktemp("states-worldviews"))


@pytest.fixture(scope="module")
def views(disputed, tmp_path_factory):
    out = tmp_path_factory.mktemp("states-over-views")
    pack = write(out, "many-states", WORLDVIEW_UNITS, ["XA", "XB", "XC", "XD"])
    return Geocoder(packs=[disputed, pack])


@pytest.mark.parametrize("view", [(), ("XA",), ("XB",), ("XD",)])
def test_disputed_ground_keeps_the_worldview_tables_answer(views, disputed, view):
    before = Geocoder(packs=[disputed])
    order = {"worldview": view} if view else {}
    contested = [
        (10.9, -148.7),  # North Strip, an area XA claims: XB's new unit covers it
        (10.1, -149.1),  # Quiet Strip
        (11.25, -149.75),  # the glacier nobody holds, in North's file
        (10.6, -147.5),  # Delta North, an admin1 XB claims: Delta South's file reaches into it
        (10.8, -147.5),
        (10.1, -147.1),  # Odd Bit
    ]
    for lat, lon in contested:
        assert same(views.lookup(lat, lon, **order), before.lookup(lat, lon, **order)), (lat, lon)


def test_a_view_still_answers_over_a_refined_state(views):
    gamma = (12.25, -149.75)
    assert views.lookup(*gamma).admin1.id == "iso:XC-NEW"
    r = views.lookup(*gamma, worldview=("XA",))
    assert r.admin1.id == "iso:XA-C" and r.sources["admin1"].endswith(":worldview")
    betaland = (10.3, -148.8)
    assert views.lookup(*betaland).admin1.id == "iso:XB-NEW"
    r = views.lookup(*betaland, worldview=("XD",))
    assert r.country.id == "iso:XD" and r.admin1 is None
