"""The town a point is in from municipal units (crates/placewise-engine, naming/municipal.rs), on
lookup_kit's invented world with municipal_kit's units."""

import pytest
from municipal_kit import STRETCHED, UNITS, drawn, layer, official, write, write_named_world
from towns_kit import write_towns

from placewise.engine import Geocoder
from placewise.model import Match, PlaceKind, Relation

SOURCE = "xaa/admin2:polygon"
TAKASAGO = (0.75, -139.365)  # in Tinyville Cho, and in Alpha City's outline, which crosses its limit
DOCK = (0.75, -139.65)
PORT = (0.52, -139.95)
OVERLAP = (0.545, -139.92)  # in Port and Late Commune
SHORE = (0.52, -139.999)  # 0.44 km west of Port Commune
LAKE = (0.40, -139.80)  # in Lake District, no municipality
HAND_DRAWN = (0.20, -139.50)
OVERDRAWN = (0.75, -139.25)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_named_world(tmp_path_factory.mktemp("municipal-world"))


@pytest.fixture(scope="module")
def towns(tmp_path_factory):
    return write_towns(tmp_path_factory.mktemp("municipal-towns"), STRETCHED)


@pytest.fixture(scope="module")
def pack(tmp_path_factory):
    return write(tmp_path_factory.mktemp("municipal"), "xaa", [official()], ("XA", "XC"))


@pytest.fixture(scope="module")
def drawn_pack(tmp_path_factory):
    return write(tmp_path_factory.mktemp("drawn"), "xaa-towns", [drawn()])


@pytest.fixture(scope="module")
def before(world, towns):
    return Geocoder(packs=[world, towns])


@pytest.fixture(scope="module")
def geo(world, towns, pack):
    return Geocoder(packs=[world, towns, pack])


@pytest.fixture(scope="module")
def both(world, towns, pack, drawn_pack):
    return Geocoder(packs=[world, towns, pack, drawn_pack])


def town(r):
    return r.locality.id, r.city.id


def who(place):
    return place.id, place.name, place.kind, place.codes.get("accuracy")


def test_a_unit_beats_an_outline_that_crosses_the_city_limit(geo, before):
    assert before.lookup(*TAKASAGO).city.name == "Alpha City"  # placewise-data: 34.766,134.79 said Osaka
    r = geo.lookup(*TAKASAGO)
    assert town(r) == ("geonames:2", "geonames:2")
    assert r.sources["city"] == r.sources["locality"] == SOURCE
    assert r.matches["city"] == r.matches["locality"] == Match(Relation.WITHIN, 0.0)
    assert r.label == "Tinyville, North Province, Alphaland"


def test_a_linked_town_is_the_world_packs_place(geo):
    r = geo.lookup(*TAKASAGO)
    assert r.city.name == "Tinyville" and r.city.point is not None  # not the unit's "Tinyville Cho"
    assert r.city.id == geo.get("geonames:2").place.id
    assert (r.admin2.id, r.admin2.name, r.admin2.kind) == ("xaa:2", "Tinyville Cho", PlaceKind.ADMIN2)
    assert r.sources["admin2"] == SOURCE and "accuracy" not in r.admin2.codes


def test_without_a_link_the_unit_is_the_place(geo):
    r = geo.lookup(*PORT)
    assert (r.locality.id, r.locality.name, r.locality.kind) == ("xaa:4", "Port Commune", PlaceKind.LOCALITY)
    assert r.city == r.locality and r.locality.type == "commune"
    assert r.admin2.id == "xaa:4" and r.admin2.kind is PlaceKind.ADMIN2
    # an id the world pack doesn't have counts as none
    r = geo.lookup(2.25, -139.9)
    assert (r.city.id, r.city.name) == ("xcc:1", "Gamma Commune")


def test_a_ward_rolls_up_into_its_city(geo):
    r = geo.lookup(*DOCK)
    assert town(r) == ("xaa:3", "geonames:1")
    assert (r.locality.name, r.city.name) == ("Dock Ward", "Alpha City")
    assert r.sources["city"] == r.sources["locality"] == SOURCE
    assert r.matches["city"].relation is Relation.WITHIN


def test_the_answered_town_is_not_near_and_the_score_city_may_be(geo):
    assert "Alpha City" not in [n.place.name for n in geo.lookup(*DOCK).near]
    assert "Alpha City" in [n.place.name for n in geo.lookup(*TAKASAGO).near]


def test_of_two_units_the_first_in_the_layer_answers(geo, world, tmp_path):
    assert geo.lookup(*OVERLAP).city.id == "xaa:4"
    swapped = Geocoder(packs=[world, write(tmp_path, "xaa", [official(UNITS[::-1])], ("XA", "XC"))])
    assert swapped.lookup(*OVERLAP).city.id == "xaa:5"


def test_off_the_coast_the_nearest_unit_answers_near(geo):
    r = geo.lookup(*SHORE)
    assert r.city.id == r.admin2.id == "xaa:4"
    assert r.sources["city"] == r.sources["admin2"] == "xaa/admin2:nearest"
    m = r.matches["city"]
    assert m.relation is Relation.NEAR and m.distance_km == pytest.approx(0.445, abs=0.01)
    assert m == r.matches["locality"]
    assert geo.lookup(0.47, -139.999).city.id != "xaa:4"  # 3 km off


def test_ground_a_unit_holds_that_is_no_town_is_not_snapped(geo, before):
    # 0.5 km inside Lake District, south of Port Commune's level: the old answer stands
    edge = (0.4995, -139.88)
    r = geo.lookup(*edge)
    assert r.admin2.id == "xaa:6" and town(r) == town(before.lookup(*edge))
    assert r.sources["city"] == before.lookup(*edge).sources["city"]
    assert town(geo.lookup(*LAKE)) == town(before.lookup(*LAKE))


def test_the_finer_level_names_the_town(world, tmp_path):
    fine = official(
        [((0.60, -139.40, 0.90, -139.35), "xaa:f", "Fine Village", "XA", "")], "admin3", units=None
    )
    finest = official([((0.70, -139.40, 0.80, -139.35), "xaa:g", "Hamlet", "XA", "")], "admin4", units=None)
    geo = Geocoder(packs=[world, write(tmp_path, "xaa", [official(), fine, finest])])
    r = geo.lookup(0.65, -139.37)
    assert (r.city.id, r.admin3.id, r.admin2.id) == ("xaa:f", "xaa:f", "xaa:2")
    assert r.sources["city"] == "xaa/admin3:polygon"
    r = geo.lookup(0.75, -139.37)
    assert (r.city.id, r.admin3.id) == ("xaa:g", "xaa:f") and r.sources["city"] == "xaa/admin4:polygon"
    assert r.city.kind is PlaceKind.LOCALITY and "xaa:g" not in str(r.admin2.to_dict())
    assert who(geo.get("xaa:g").place) == who(r.city)


def test_official_beats_derived_and_a_unit_holding_the_point_beats_one_near_it(both):
    r = both.lookup(0.75, -139.42)  # in Alpha City Ku and in the drawn Overdrawn
    assert r.city.id == "geonames:1" and not r.matches["city"].derived
    r = both.lookup(0.75, -139.299)  # 0.1 km from Tinyville Cho, in Overdrawn
    assert r.city.id == "drawn:XA:3"


def test_a_drawn_unit_says_so(both):
    r = both.lookup(*HAND_DRAWN)
    assert town(r) == ("drawn:XA:2", "drawn:XA:2") and r.city.kind is PlaceKind.LOCALITY
    assert r.sources["city"] == r.sources["locality"] == "xaa-towns/municipalities:derived"
    assert r.matches["city"] == Match(Relation.WITHIN, 0.0, derived=True)
    assert r.city.codes == {"country": "XA", "accuracy": "93.5"}
    d = r.to_dict()
    assert d["matches"]["city"] == {"relation": "within", "distance_km": 0.0, "derived": True}
    assert "derived" not in d["matches"]["country"] and type(r).from_dict(d) == r
    assert "Hand Drawn · approximate border" in str(r) and "Alphaland · approx" not in str(r)
    r = both.lookup(0.2, -139.2)  # linked: the world pack's place, still marked
    assert r.city.id == "geonames:4" and r.matches["city"].derived
    assert r.admin2 is None and r.admin3 is None  # a drawn town is no admin unit


def test_near_a_drawn_unit_is_near_and_derived(both):
    # Hand Drawn's south edge, 0.55 km off: inland, no unit holds the ground
    r = both.lookup(0.095, -139.5)
    assert r.city.id == "drawn:XA:2" and r.sources["city"].endswith(":derived")
    m = r.matches["city"]
    assert m.relation is Relation.NEAR and m.derived and m.distance_km == pytest.approx(0.556, abs=0.01)


def test_another_countrys_unit_never_answers(world, tmp_path):
    # XA's unit reaching into Betaland
    rows = [((0.60, -139.10, 0.90, -138.80), "xaa:9", "Border Town", "XA", "")]
    geo = Geocoder(packs=[world, write(tmp_path, "xaa", [official(rows, units=None)])])
    assert geo.lookup(0.75, -139.05).city.id == "xaa:9"
    r = geo.lookup(0.75, -138.95)
    assert r.country.name == "Betaland" and (r.city is None or r.city.id != "xaa:9")


def test_a_view_that_reports_the_whole_country_keeps_its_units(geo):
    r = geo.lookup(2.25, -139.9, worldview="xa")  # Gammaland is Alphaland's under XA's view
    assert r.country.name == "Alphaland" and r.city.id == "xcc:1"


def test_units_without_the_columns_change_nothing(world, towns, before, tmp_path):
    old = Geocoder(packs=[world, towns, write(tmp_path, "xaa", [layer("admin2", UNITS)], ("XA", "XC"))])
    for p in (TAKASAGO, DOCK, PORT, SHORE, LAKE):
        a, b = old.lookup(*p), before.lookup(*p)
        assert town(a) == town(b) and a.matches["city"] == b.matches["city"] and a.near == b.near


def test_get_and_search_agree_with_lookups(both):
    for ident in ("xaa:4", "drawn:XA:2", "xaa:3"):
        assert both.get(ident).place.id == ident
    e = both.find("Hand Drawn")[0]
    assert who(e.place) == who(both.lookup(e.point.lat, e.point.lon).city)
    assert e.place.codes["accuracy"] == "93.5"
    # a linked town is found once, as the world pack's place, and get() still finds the unit
    assert [x.place.id for x in both.find("Southby")] == ["geonames:4"]
    assert both.get("drawn:XA:1").place.name == "Southby"


def test_batches_agree_with_single_lookups(both):
    points = [
        TAKASAGO,
        DOCK,
        PORT,
        OVERLAP,
        SHORE,
        LAKE,
        HAND_DRAWN,
        OVERDRAWN,
        (2.25, -139.9),
        (5.0, -150.0),
    ]
    many = both.lookup_many([p[0] for p in points], [p[1] for p in points])
    assert all(m == both.lookup(*p) for m, p in zip(many, points, strict=True))
