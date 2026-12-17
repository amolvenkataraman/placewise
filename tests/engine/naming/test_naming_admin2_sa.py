"""Share-alike packs (`-sa`, OpenStreetMap): their `admin3` layers answer Result.admin3 by the
admin 2 rule, their `admin2` replaces a country pack's district where one of their units holds
the point, and a Result answered from one names its licence in `sources["licence"]`
(crates/placewise-engine naming/admin2.rs, results/mod.rs).

test_naming_ind_layers' world and ind pack, plus a synthetic `ind-sa`:

lon -148 ...... -147.5 ...... -147 | -147 ...... -146
        Haryana: no OSM district   | Claimed Strip (10.4-10.6, -147 .. -146.8): XO holds it,
        Karnataka: OSM district    |   India's view: Karnataka; an OSM unit of XO there
        r1 (10.5-11), tehsil r10   |
"""

import pytest
from naming_kit import CREATED, VERSION, polygons
from test_naming_ind_layers import GURUGRAM, STRIP, WHITEFIELD, _india, _world

from placewise.attribution import credits
from placewise.constants import naming as naming_const
from placewise.engine import Geocoder
from placewise.model import DataSettings, PlaceKind, Settings

ON = Settings(data=DataSettings(share_alike=True))  # the -sa packs are opt-in

ABOUT = {
    "kind": "country",
    "covers": ["IN", "XO"],
    "share_alike": True,
    "licence": "ODbL-1.0",
    "attribution": "© OpenStreetMap contributors",
}
OSM = "openstreetmap"


def _sa(out):
    columns = ("id", "name", "country", "type")
    admin2 = polygons(
        naming_const.ADMIN2_LAYER,
        [
            ((10.5, -147.5, 11, -147), "osm:r1", "Bengaluru Urban", "IN", "district"),
            ((10.4, -147, 10.6, -146.8), "osm:r2", "Strip District", "XO", ""),
        ],
        columns,
        OSM,
    )
    admin3 = polygons(
        naming_const.ADMIN3_LAYER,
        [
            ((10.7, -147.35, 10.9, -147.15), "osm:r10", "Bengaluru East", "IN", "taluk"),
            ((10.4, -147, 10.6, -146.8), "osm:r20", "Strip Commune", "XO", ""),
        ],
        columns,
        OSM,
    )
    from packbuild.names import LayerNames, Rank
    from packbuild.names import build as build_names
    from placewise.packs import write_pack

    specs = [LayerNames(layer.name, layer.name, rank=Rank(base=0.45)) for layer in (admin2, admin3)]
    names = build_names([admin2, admin3], specs)
    return write_pack(
        out / "sa", "ind-sa", VERSION, [admin2, admin3], created=CREATED, names=names, about=ABOUT
    )


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    out = tmp_path_factory.mktemp("ind-sa")
    return _world(out), _india(out), _sa(out)


@pytest.fixture(scope="module")
def geo(packs):
    return Geocoder(packs=list(packs), settings=ON)


def test_the_share_alike_district_replaces_the_country_packs(geo):
    r = geo.lookup(*WHITEFIELD)
    assert (r.admin2.id, r.sources["admin2"]) == ("osm:r1", "ind-sa/admin2:polygon")
    assert r.admin2.kind is PlaceKind.ADMIN2 and r.admin2.source == OSM
    assert r.sources["licence"] == "ODbL-1.0"
    assert r.locality.name == "Bengaluru"  # the country pack's other answers stand


def test_admin3_answers_from_the_admin3_layer(geo):
    r = geo.lookup(*WHITEFIELD)
    assert (r.admin3.id, r.admin3.name, r.admin3.kind) == ("osm:r10", "Bengaluru East", PlaceKind.ADMIN3)
    assert r.admin3.type == "taluk" and r.admin3.codes == {"country": "IN"} and r.admin3.source == OSM
    assert r.sources["admin3"] == "ind-sa/admin3:polygon"
    assert r.matches["admin3"].relation.value == "within"
    assert r.to_dict()["admin3"]["id"] == "osm:r10"


def test_where_it_has_no_unit_the_country_pack_answers_and_no_licence_is_named(geo):
    r = geo.lookup(*GURUGRAM)
    assert (r.admin2.id, r.sources["admin2"]) == ("lgd:district:62", "ind/districts:polygon")
    assert r.admin3 is None and "admin3" not in r.sources
    assert "licence" not in r.sources and credits(r) == []


def test_disputed_ground_answers_only_while_the_view_reports_its_holder(geo):
    r = geo.lookup(*STRIP)
    assert r.admin2.id == "osm:r2" and r.admin3.id == "osm:r20"
    india = geo.lookup(*STRIP, worldview="IN")
    assert india.country.codes["iso2"] == "IN"
    assert india.admin3 is None
    assert india.admin2 is None or not india.admin2.id.startswith("osm:")


def test_credits_name_openstreetmap_once(geo):
    found = geo.lookup_many([WHITEFIELD[0], STRIP[0]], [WHITEFIELD[1], STRIP[1]])
    lines = credits(found)
    assert len(lines) == 1 and "OpenStreetMap contributors" in lines[0] and "ODbL" in lines[0]
    assert credits(found[0]) == lines


def test_without_the_share_alike_pack_nothing_changes(packs):
    r = Geocoder(packs=list(packs[:2]), settings=ON).lookup(*WHITEFIELD)
    assert r.admin2.id == "lgd:district:572" and r.admin3 is None
    assert "licence" not in r.sources and "admin3" not in r.to_dict()
