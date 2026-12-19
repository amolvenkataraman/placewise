"""World postcodes in lookups (crates/placewise-engine, postal.rs) over lookup_kit's world and a synthetic
world-postal pack (postal_kit): the nearest code of the point's own country within its reach,
always `near` (the codes are points, not areas)."""

import lookup_kit
import numpy as np
import pytest
from lookup_kit import write_world
from postal_kit import ROWS, write_postal

from placewise.constants import lookup as lookup_const
from placewise.constants import postal as const
from placewise.engine import Geocoder
from placewise.geo import haversine
from placewise.model import PlaceKind, Relation
from tests.engine.naming.naming_kit import write_us
from tests.engine.naming.naming_kit import write_world as write_naming_world


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    root = tmp_path_factory.mktemp("postal")
    return write_world(root), write_postal(root)


@pytest.fixture(scope="module")
def geo(packs):
    return Geocoder(packs=list(packs))


def test_the_nearest_code_of_the_country_answers_near_with_the_distance(geo):
    r = geo.lookup(0.76, -139.5)
    assert r.postal.name == "A100" and r.postal.kind == PlaceKind.POSTAL_CODE
    assert r.postal.id == "postal:XA:A100"
    assert r.postal.codes == {"place": "Alpha City", "country": "XA"}
    assert r.sources["postal"] == "world-postal/postal:nearest"
    km = float(haversine(0.76, -139.5, 0.75, -139.5))
    assert r.matches["postal"].relation == Relation.NEAR
    assert r.matches["postal"].distance_km == pytest.approx(km, abs=1e-3)
    assert r.label == geo.lookup(0.76, -139.5).label  # the label is not about postcodes


def test_a_codes_other_point_answers_where_it_is_nearer(geo):
    r = geo.lookup(0.75, -139.32)
    assert r.postal.name == "A100" and r.postal.id == "postal:XA:A100:2"
    assert r.postal.codes["place"] == "East Alpha"
    assert r.matches["postal"].distance_km == pytest.approx(2.2, abs=0.1)


def test_beyond_the_reach_there_is_no_code(geo):
    r = geo.lookup(0.5, -139.75)  # 39 km from A100, reach 10 km
    assert r.postal is None and "postal" not in r.sources and "postal" not in r.matches


def test_another_countrys_code_never_answers(geo):
    r = geo.lookup(0.5, -139.02)  # in Alphaland, 4.4 km from Betaland's B-1
    assert r.country.name == "Alphaland" and r.postal is None
    assert geo.lookup(0.5, -138.9).postal.name == "B-1"


def test_many_nearer_codes_of_the_country_next_door_hide_nothing(tmp_path):
    """#40: a point near a border read the 8 nearest codes, all the neighbour's."""
    foreign = [
        (f"postal:XB:{i}", f"B-{i}", "Beta", "XB", 0.5, -138.99 + i / 1e4, 30.0, False) for i in range(40)
    ]
    own = ("postal:XA:A300", "A300", "Alpha", "XA", 0.5, -139.2, 25.0, False)
    geo = Geocoder(packs=[write_world(tmp_path), write_postal(tmp_path, [*foreign, *ROWS, own])])
    r = geo.lookup(0.5, -139.02)
    assert r.postal.name == "A300"
    assert r.matches["postal"].distance_km == pytest.approx(20.0, abs=0.1)
    area = geo.lookup_area(0.4998, -139.0201, 0.4999, -139.0199)
    assert area.result.postal.name == "A300"  # proven, however many foreign codes are nearer


def test_a_country_with_one_code_has_it_everywhere(geo):
    r = geo.lookup(2.45, -139.55)  # 31 km from GC1's point, past its reach
    assert r.postal.name == "GC1" and r.matches["postal"].relation == Relation.NEAR
    assert r.matches["postal"].distance_km == pytest.approx(31.4, abs=0.5)


def test_the_worldviews_country_decides_whose_codes_apply(geo):
    assert geo.lookup(2.25, -139.75).postal.name == "GC1"
    r = geo.lookup(2.25, -139.75, worldview="XA")  # Alphaland's view: the island is Alphaland
    assert r.country.name == "Alphaland" and r.postal is None


def test_far_offshore_there_is_no_code(geo):
    assert geo.lookup(-10.0, -160.0).postal is None


def test_lookup_many_equals_lookup(geo):
    lat = np.array([0.76, 0.75, 0.5, 2.45, -10.0])
    lon = np.array([-139.5, -139.32, -139.75, -139.55, -160.0])
    assert geo.lookup_many(lat, lon) == [geo.lookup(a, b) for a, b in zip(lat, lon, strict=True)]


def test_search_context_lookups_have_the_code_too(geo):
    assert geo._lookup_places([0.76], [-139.5])[0].postal.name == "A100"


def test_without_the_pack_lookups_are_unchanged(packs, geo):
    land = Geocoder(packs=[packs[0]])
    r, with_postal = land.lookup(0.76, -139.5), geo.lookup(0.76, -139.5)
    assert r.postal is None
    assert r.label == with_postal.label and r.city == with_postal.city and r.near == with_postal.near


def test_a_country_packs_postal_area_wins(tmp_path):
    # a stray point of the country's own in the postcode pack never replaces the ZIP Code area
    rows = [("postal:US:99999", "99999", "Nowhere", "US", 10.25, -149.9, 30.0, False)]
    geo = Geocoder(packs=[write_naming_world(tmp_path), write_us(tmp_path), write_postal(tmp_path, rows)])
    r = geo.lookup(10.25, -149.9)
    assert r.postal.name == "89109" and r.sources["postal"] == "us/zcta:polygon"


def test_the_default_geocoder_opens_an_installed_postal_pack():
    assert const.PACK in lookup_const.OPTIONAL_PACKS


def test_regional_postal_packs_answer_together(packs, geo, tmp_path):
    # the release planner splits world-postal by country (alpha-postal, rest-postal): every one
    # answers its own countries, as world-postal did
    from postal_kit import ROWS

    alpha = write_postal(tmp_path, [r for r in ROWS if r[3] == "XA"], name="alpha-postal")
    rest = write_postal(tmp_path, [r for r in ROWS if r[3] != "XA"], name="rest-postal")
    split = Geocoder(packs=[packs[0], alpha, rest])
    lat = np.array([0.76, 0.75, 0.5, 0.5, 2.45, -10.0])
    lon = np.array([-139.5, -139.32, -139.75, -138.9, -139.55, -160.0])
    got, want = split.lookup_many(lat, lon), geo.lookup_many(lat, lon)
    assert [r.postal for r in got] == [r.postal for r in want]
    assert got[0].sources["postal"] == "alpha-postal/postal:nearest"
    assert got[3].sources["postal"] == "rest-postal/postal:nearest"


def test_a_territory_takes_the_codes_under_its_own_country_code(tmp_path, monkeypatch):
    """French Guiana's postcodes are GF's, though a point there is in France (FR-GF)."""
    iso2 = {"XA": "FR"}
    countries = [
        (f"iso:{iso2.get(c[2], c[2])}", c[1], iso2.get(c[2], c[2]), *c[3:]) for c in lookup_kit.COUNTRIES
    ]
    ids = {"iso:XA-S": "iso:FR-GF"}
    units = [(ids.get(a[0], a[0]), a[1], iso2.get(a[2], a[2]), *a[3:]) for a in lookup_kit.ADMIN1]
    monkeypatch.setattr(lookup_kit, "COUNTRIES", countries)
    monkeypatch.setattr(lookup_kit, "ADMIN1", units)
    codes = {"A100": "FR", "A200": "GF"}
    rows = [(*r[:3], codes.get(r[1], r[3]), *r[4:]) for r in ROWS]
    geo = Geocoder([lookup_kit.write_world(tmp_path), write_postal(tmp_path, rows)])
    south, north = geo.lookup(0.2, -139.2), geo.lookup(0.75, -139.5)
    assert (south.country.codes["iso2"], south.admin1.id, south.postal.name) == ("FR", "iso:FR-GF", "A200")
    assert north.postal.name == "A100"
