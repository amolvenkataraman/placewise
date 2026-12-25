"""Admin 2 from any pack's `admin2` layer (crates/placewise-engine naming/admin2.rs; #25, #24).

worldview_kit's world: Alphaland (XA) lon -150 .. -149, Betaland (XB) -149 .. -148, Deltaland
(XD) -148 .. -147, lat 10 .. 11. North Strip (10.8 - 11 N in Betaland) is held by XB and claimed
by XA; the XD view claims all of Betaland (a whole-country claim, as the CN view does Taiwan).
Here one pack holds admin 2 for XA and XB, one unit of XA reaching into XB (a sliver past a
simplified border) and listed first; another pack holds XD's.
"""

import pytest
from lookup_kit import box_feature
from worldview_kit import write_world

from placewise.constants import naming as naming_const
from placewise.engine import Geocoder
from placewise.model import PlaceKind
from placewise.packs import LayerData, write_pack

CREATED = "2026-12-16T00:00:00Z"
UNITS = [
    # id, name, country, type, box
    ("t:xa-reach", "Alpha Reach", "XA", "district", (10.4, -149.5, 10.6, -148.9)),  # 0.1° into XB
    ("t:xa-n", "Alpha North", "XA", "district", (10.5, -150, 11, -149)),
    ("t:xa-s", "Alpha South", "XA", "", (10, -150, 10.5, -149)),
    ("t:xb-strip", "Strip District", "XB", "township", (10.8, -149, 11, -148)),
    ("t:xb-s", "Beta South", "XB", "township", (10, -149, 10.8, -148.01)),  # ends ~1 km short of XD
]


def _layer(rows, sources=("synthetic",)):
    columns = {
        "id": [r[0] for r in rows],
        "name": [r[1] for r in rows],
        "name_en": [r[1] for r in rows],
        "country": [r[2] for r in rows],
        "type": [r[3] for r in rows],
    }
    if len(sources) > 1:  # each row's own, as packbuild.admin2.packs writes a layer of several
        columns["source"] = [sources[0] if r[2] == "XA" else sources[1] for r in rows]
    features = [box_feature(*r[4], fid=r[0]) for r in rows]
    return LayerData(naming_const.ADMIN2_LAYER, "polygon", columns, sources, features=features)


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    out = tmp_path_factory.mktemp("admin2")
    world = write_world(out)
    layer = _layer(UNITS, ("alpha-survey", "beta-survey"))
    ab = write_pack(
        out,
        "alpha-beta",
        "2026.11",
        [layer],
        created=CREATED,
        about={"kind": "country", "covers": ["XA", "XB"]},
    )
    d = write_pack(out, "xdd", "2026.11", [_layer([("t:xd", "Delta One", "XD", "", (10, -148, 11, -147))])],
                   created=CREATED)  # fmt: skip
    return world, ab, d


@pytest.fixture
def geo(packs):
    return Geocoder(packs=list(packs))


def test_a_point_gets_the_unit_of_its_own_country(geo):
    r = geo.lookup(10.7, -149.5)
    assert r.admin2.id == "t:xa-n" and r.admin2.kind is PlaceKind.ADMIN2
    assert r.admin2.type == "district" and r.admin2.codes == {"country": "XA"}
    assert r.sources["admin2"] == "alpha-beta/admin2:polygon" and r.admin2.source == "alpha-survey"
    assert geo.lookup(10.2, -149.5).admin2.type is None  # no type: none on the Place


def test_a_neighbours_unit_reaching_over_the_border_is_passed_over(geo):
    # in Betaland per the world pack, inside Alpha Reach (listed first) and Beta South
    assert geo.lookup(10.5, -148.95).admin2.id == "t:xb-s"
    assert geo.lookup(10.5, -149.2).admin2.id == "t:xa-reach"  # its own side


def test_of_a_countrys_overlapping_units_the_first_listed_answers(geo):
    assert geo.lookup(10.55, -149.3).admin2.id == "t:xa-reach"  # and in Alpha North


def test_in_a_schema_3_pack_the_listed_order_still_decides(packs, tmp_path):
    # a .pw stores rows in spatial order (here Alpha Reach before Alpha North); its layer's
    # priority keeps the listed order, which decides
    from packbuild.pack3.convert import convert

    north_first = [UNITS[1], UNITS[0], *UNITS[2:]]
    src = write_pack(tmp_path, "alpha-beta", "2026.11", [_layer(north_first)], created=CREATED)
    convert(src, tmp_path / "alpha-beta-2026.11.pw", level=3)
    for pack in (src, tmp_path / "alpha-beta-2026.11.pw"):
        geo = Geocoder(packs=[packs[0], pack])
        assert geo.lookup(10.55, -149.3).admin2.id == "t:xa-n"
        assert geo.lookup(10.5, -148.95).admin2.id == "t:xb-s"


def test_every_pack_with_the_layer_answers_its_countries(geo):
    assert geo.lookup(10.5, -147.5).admin2.id == "t:xd"


def test_each_row_carries_its_own_source(geo):
    assert geo.lookup(10.3, -148.5).admin2.source == "beta-survey"
    assert geo.lookup(10.5, -147.5).admin2.source == "synthetic"  # one source: the layer's


def test_near_the_edge_of_its_own_units_the_nearest_within_the_shore(geo):
    r = geo.lookup(10.5, -148.005)  # Betaland, 0.5 km past Beta South's edge
    assert r.admin2.id == "t:xb-s" and r.sources["admin2"] == "alpha-beta/admin2:nearest"


def test_a_unit_without_a_name_answers_nothing_and_no_neighbour_does(packs, tmp_path):
    rows = [("t:xa-n", "Alpha North", "XA", "", (10.5, -150, 11, -149)),
            ("t:xa-s", "", "XA", "", (10, -150, 10.5, -149))]  # the source names it "n.a349"  # fmt: skip
    pack = write_pack(tmp_path, "nameless", "2026.11", [_layer(rows)], created=CREATED)
    geo = Geocoder(packs=[packs[0], pack])
    r = geo.lookup(10.498, -149.5)  # in the nameless one, 200 m from Alpha North
    assert r.admin2 is None and "admin2" not in r.sources
    assert geo.lookup(10.502, -149.5).admin2.id == "t:xa-n"


def test_a_disputed_area_answers_while_the_view_reports_its_holder(geo):
    point = (10.9, -148.5)  # North Strip: XB holds it, XA claims it
    assert geo.lookup(*point).admin2.id == "t:xb-strip"
    r = geo.lookup(*point, worldview="XA")
    assert r.country.codes["iso2"] == "XA"
    assert r.admin2 is None and "admin2" not in r.sources


def test_a_view_claiming_the_whole_country_keeps_its_units(geo):
    # the XD view reports all of Betaland in Deltaland, North Strip too: the units still answer
    for point, unit in (((10.3, -148.5), "t:xb-s"), ((10.9, -148.5), "t:xb-strip")):
        r = geo.lookup(*point, worldview="XD")
        assert r.country.codes["iso2"] == "XD"
        assert r.admin2.id == unit


def test_without_the_packs_nothing_changes(packs):
    alone = Geocoder(packs=[packs[0]])
    r = alone.lookup(10.7, -149.5)
    assert r.admin2 is None and "admin2" not in r.sources
