"""Postcode areas in lookups (crates/placewise-engine, postal_areas.rs): after a country pack's own
postal area and before the nearest postcode point."""

import pytest
from lookup_kit import write_world
from municipal_kit import AREAS, areas, write
from postal_kit import CREATED, postal_layer

from packbuild.names import LayerNames
from packbuild.names import build as build_names
from placewise.engine import Geocoder
from placewise.model import Match, PlaceKind, Relation
from placewise.packs import write_pack

IN_A900 = (0.2, -139.5)
IN_A100 = (0.76, -139.5)
SOURCE = "xaa-postal/postal_areas:derived"


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    out = tmp_path_factory.mktemp("postal-areas")
    points = postal_layer()
    names = build_names([points], [LayerNames("postal", "postal_code", skip="secondary")])
    postal = write_pack(out, "world-postal", "2026.11", [points], created=CREATED, names=names)
    return write_world(out), write(out, "xaa-postal", [areas()]), postal


@pytest.fixture(scope="module")
def geo(packs):
    return Geocoder(packs=list(packs))


def test_a_drawn_area_answers_and_says_it_is_derived(geo):
    r = geo.lookup(*IN_A900)
    assert (r.postal.id, r.postal.name, r.postal.kind) == ("postal:XA:A900", "A900", PlaceKind.POSTAL_CODE)
    assert r.postal.codes == {"place": "Hand Drawn", "country": "XA", "accuracy": "88"}
    assert r.sources["postal"] == SOURCE
    assert r.matches["postal"] == Match(Relation.WITHIN, 0.0, derived=True, accuracy=88.0)
    got = geo.get("postal:XA:A900").place
    assert (got.id, got.name, got.kind) == (r.postal.id, "A900", PlaceKind.POSTAL_CODE)
    assert got.codes["accuracy"] == "88"


def test_a_code_with_a_point_too_is_one_place(geo):
    r = geo.lookup(*IN_A100)
    assert r.sources["postal"] == SOURCE and r.matches["postal"].derived
    assert r.postal.source == "geonames" and r.postal.id == geo.get("postal:XA:A100").place.id
    assert "accuracy" not in r.postal.codes  # the postcode pack's own place
    assert r.matches["postal"].accuracy == 88.0


def test_between_areas_the_nearest_point_answers_as_before(geo, packs):
    plain = Geocoder(packs=[packs[0], packs[2]])
    for p in ((0.75, -139.32), (0.21, -139.2), (0.5, -138.9), (2.25, -139.75)):
        a, b = geo.lookup(*p), plain.lookup(*p)
        assert (a.postal, a.sources["postal"]) == (b.postal, b.sources["postal"])
        assert a.sources["postal"] == "world-postal/postal:nearest" and not a.matches["postal"].derived


def test_an_area_needs_no_postcode_points(packs):
    geo = Geocoder(packs=list(packs[:2]))
    assert geo.lookup(*IN_A100).postal.codes["place"] == "Alpha City"
    assert geo.lookup(0.75, -139.32).postal is None


def test_another_countrys_area_never_answers(packs, tmp_path):
    rows = [((0.4, -139.1, 0.6, -138.9), "postal:XA:Z1", "Z1", "XA", ""), *AREAS]
    geo = Geocoder(packs=[packs[0], write(tmp_path, "xaa-postal", [areas(rows)])])
    assert geo.lookup(0.5, -139.05).postal.name == "Z1"
    assert geo.lookup(0.5, -138.95).postal is None


def test_a_country_packs_own_area_comes_first(tmp_path):
    from tests.engine.naming.naming_kit import write_us
    from tests.engine.naming.naming_kit import write_world as naming_world

    rows = [((10.2, -150, 10.5, -149.8), "postal:US:00000", "00000", "US", "")]
    packs = [naming_world(tmp_path), write_us(tmp_path), write(tmp_path, "usa-drawn", [areas(rows)], ("US",))]
    geo = Geocoder(packs=packs)
    assert geo.lookup(10.25, -149.9).postal.id == "census:zcta:89109"
    assert geo.lookup(10.4, -149.9).postal.name == "00000"  # no ZIP Code area there
