"""The town a point is in from municipal units (crates/placewise-engine, naming/municipal.rs), on
lookup_kit's invented world with municipal_kit's units."""

import pytest
from municipal_kit import QUAY, SMALLER, STRETCHED, UNITS, drawn, layer, official, write, write_named_world
from towns_kit import write_towns

from placewise.engine import Geocoder
from placewise.model import Match, PlaceKind, Relation
from placewise.overrides import OverrideEngine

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
    assert r.matches["city"] == Match(Relation.WITHIN, 0.0, derived=True, accuracy=93.5)
    assert r.city.codes == {"country": "XA", "accuracy": "93.5"}
    d = r.to_dict()
    assert d["matches"]["city"] == {
        "relation": "within",
        "distance_km": 0.0,
        "derived": True,
        "accuracy": 93.5,
    }
    assert "derived" not in d["matches"]["country"] and type(r).from_dict(d) == r
    assert "Hand Drawn · approximate border" in str(r) and "Alphaland · approx" not in str(r)
    r = both.lookup(0.2, -139.2)  # linked: the world pack's place, still marked
    assert r.city.id == "geonames:4" and r.matches["city"].derived
    assert "accuracy" not in r.city.codes and r.matches["city"].accuracy == 93.5
    assert r.admin2 is None and r.admin3 is None  # a drawn town is no admin unit


@pytest.mark.parametrize("lat, km", [(0.002, 0.334), (-0.002, 0.778)])
def test_on_the_coast_a_drawn_unit_is_near_and_derived(both, lat, km):
    # Drawn Beach stops 0.55 km from the sea: the strip, and the water off it
    r = both.lookup(lat, -139.5)
    assert r.city.id == "drawn:XA:4" and r.sources["city"].endswith(":derived")
    m = r.matches["city"]
    assert m.relation is Relation.NEAR and m.derived and m.accuracy == 93.5
    assert m.distance_km == pytest.approx(km, abs=0.01)


def test_inland_a_gap_between_drawn_units_keeps_the_worlds_answer(both, before, world, towns, tmp_path):
    p = (0.095, -139.5)  # 0.55 km south of Hand Drawn
    r, old = both.lookup(*p), before.lookup(*p)
    assert (r.locality, r.city, r.sublocality) == (old.locality, old.city, old.sublocality)
    assert old.city is None and "city" not in r.sources  # 13 km from any city
    q = (0.205, -139.35)  # between Hand Drawn and Southby: the town the score names
    r, old = both.lookup(*q), before.lookup(*q)
    assert town(r) == town(old) and not r.matches["city"].derived
    assert r.sources["city"] == old.sources["city"]
    # an official unit's border is certain: the point beside it is beside that town
    rows = [((0.10, -139.60, 0.30, -139.40), "xaa:8", "Surveyed", "XA", "town")]
    geo = Geocoder(packs=[world, towns, write(tmp_path, "xaa", [official(rows, units=None)])])
    assert geo.lookup(*p).city.id == "xaa:8"


def test_on_a_lake_a_drawn_unit_is_near(world, tmp_path):
    from lookup_water_kit import write_water

    rows = [((0.30, -139.80, 0.40, -139.70), "drawn:XA:9", "Lakeside", "XA", "town")]
    packs = [world, write(tmp_path, "xaa-towns", [drawn(rows, geonames=None)])]
    on_lake = (0.35, -139.803)
    assert Geocoder(packs=packs).lookup(*on_lake).city.id != "drawn:XA:9"
    r = Geocoder(packs=[*packs, write_water(tmp_path)]).lookup(*on_lake)
    assert r.city.id == "drawn:XA:9" and r.matches["city"].relation is Relation.NEAR


@pytest.fixture(scope="module")
def villages(tmp_path_factory, pack, drawn_pack):
    world = write_named_world(tmp_path_factory.mktemp("villages"), SMALLER)
    return Geocoder(packs=[world]), Geocoder(packs=[world, pack, drawn_pack])


def test_the_village_people_name_is_the_towns_sublocality(villages):
    plain, geo = villages
    p = (0.8075, -139.65)  # 0.8 km from Big Quay, 0.5 km from Small Quay
    old, r = plain.lookup(*p), geo.lookup(*p)
    assert old.city.name == "Big Quay" and old.sublocality is None
    assert town(r) == ("xaa:3", "geonames:1")
    assert (r.sublocality.id, r.sublocality.kind) == ("geonames:20", PlaceKind.SUBLOCALITY)
    assert r.sources["sublocality"] == "world/cities:score"
    assert old.label == "Big Quay, North Province, Alphaland"  # and what people read stays first
    assert r.label == "Big Quay, Dock Ward, North Province, Alphaland"
    assert [p.field for p in r.label_parts] == ["sublocality", "locality", "admin1", "country"]
    m = r.matches["sublocality"]  # a point near, not an outline
    assert m.relation is Relation.NEAR and not m.derived and m.accuracy is None
    assert m.distance_km == pytest.approx(0.834, abs=0.01)


def test_the_answer_without_the_unit_stays_up_to_6_km_off(villages):
    p = (0.755, -139.65)  # 5 km from Big Quay
    old, r = (geo.lookup(*p) for geo in villages)
    assert r.sublocality.name == old.city.name == "Big Quay" and r.locality.id == "xaa:3"
    assert r.matches["sublocality"].distance_km == pytest.approx(5.0, abs=0.05)
    assert r.label.startswith("Big Quay, Dock Ward, ")


def test_the_village_an_outline_names_comes_first(tmp_path, pack):
    world, p = write_named_world(tmp_path, SMALLER), (0.8075, -139.65)
    packs = [world, write_towns(tmp_path, [*STRETCHED, QUAY])]
    old, r = Geocoder(packs=packs).lookup(*p), Geocoder(packs=[*packs, pack]).lookup(*p)
    assert old.locality.name == r.sublocality.name == "Small Quay"
    assert town(r) == ("xaa:3", "geonames:1") and r.sources["sublocality"] == "world/cities:score"
    assert r.label == "Small Quay, Dock Ward, North Province, Alphaland"


def test_a_rename_keeps_the_village_in_the_label(tmp_path, pack):
    renames = {"rename": [{"id": "geonames:20", "name": "Grand Quay"}]}
    rules = OverrideEngine.from_documents([("local", renames, "test", None)])
    geo = Geocoder(packs=[write_named_world(tmp_path, SMALLER), pack], overrides=rules)
    assert geo.lookup(0.8075, -139.65).label == "Grand Quay, Dock Ward, North Province, Alphaland"


def test_without_the_scores_village_the_nearest_answers(geo):
    r = geo.lookup(0.765, -139.5)  # the score says Alpha City, the town itself
    assert town(r) == ("geonames:1", "geonames:1") and r.sublocality.name == "Alpha Docks"
    assert r.sources["sublocality"] == "world/cities:inside"
    assert r.label == "Alpha City, North Province, Alphaland"  # as before: a place near isn't the lead


@pytest.mark.parametrize(
    "point",
    [
        (0.735, -139.65),  # 7.2 km from Big Quay
        (0.705, -139.65),  # by "Dock": Dock Ward again
        (0.652, -139.65),  # a place no longer there
        (0.75, -139.602),  # Edge Rest, 0.4 km off, is over the ward's border
        (0.40, -139.80),  # in no town
    ],
)
def test_no_village_is_invented(villages, point):
    r = villages[1].lookup(*point)
    assert r.sublocality is None and "sublocality" not in r.matches


def test_the_town_itself_is_no_village(geo, both):
    assert geo.lookup(0.75, -139.35).sublocality is None  # at Tinyville's own point
    assert both.lookup(0.2, -139.2).sublocality is None  # and Southby's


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


def test_the_city_can_be_another_unit(world, tmp_path):
    county = official([((0.55, -139.75, 0.95, -139.25), "xaa:c", "Dock County", "XA", "county")], units=set())
    rows = [
        ((0.60, -139.70, 0.90, -139.60), "xaa:3", "Dock Ward", "XA", "ward"),
        ((0.60, -139.60, 0.90, -139.40), "xaa:1", "Alpha Ward", "XA", "ward"),
        ((0.60, -139.40, 0.90, -139.30), "xaa:2", "Lost Ward", "XA", "ward"),
    ]
    links = {"xaa:3": "xaa:c", "xaa:1": "xbb:1", "xaa:2": "xaa:none"}  # XB's unit, and no unit
    wards = official(rows, "admin3", units=None, geonames={}, city_geonames={}, city_unit=links)
    abroad = official([((0.5, -138.9, 0.6, -138.8), "xbb:1", "Betaville", "XB", "")], units=set())
    packs = [write(tmp_path, "xaa", [county, wards]), write(tmp_path, "xbb", [abroad], ("XB",))]
    geo = Geocoder(packs=[world, *packs])
    r = geo.lookup(*DOCK)
    assert (r.locality.name, r.city.id, r.city.name) == ("Dock Ward", "xaa:c", "Dock County")
    assert r.city.kind is PlaceKind.LOCALITY and r.admin2.id == "xaa:c"
    assert r.sources["city"] == "xaa/admin3:polygon" and r.matches["city"] == Match(Relation.WITHIN, 0.0)
    assert r.label == "Dock Ward, North Province, Alphaland"
    assert geo.get("xaa:c").place.name == "Dock County"
    for p in ((0.65, -139.55), TAKASAGO):
        r = geo.lookup(*p)
        assert r.city == r.locality
    # a unit the world's cities have is that city
    county = official(
        [((0.55, -139.75, 0.95, -139.25), "xaa:c", "Dock County", "XA", "")],
        units=None,
        geonames={"xaa:c": "geonames:1"},
    )
    geo = Geocoder(packs=[world, write(tmp_path / "linked", "xaa", [county, wards])])
    assert geo.lookup(*DOCK).city.id == "geonames:1"


def test_a_town_of_its_own_inside_a_unit_answers_where_the_score_names_it(villages, tmp_path):
    world = write_named_world(tmp_path, SMALLER)
    pack = write(tmp_path, "xaa", [official(own_towns={"xaa:3": ("geonames:20",)})], ("XA", "XC"))
    geo = Geocoder(packs=[world, pack])
    for p in ((0.8075, -139.65), (0.76, -139.65)):  # Big Quay's by the score, 0.8 and 4 km off
        r, old = geo.lookup(*p), villages[0].lookup(*p)
        assert town(r) == town(old) == ("geonames:20", "geonames:20") and r.sublocality is None
        assert r.sources["city"] == "world/cities:score" and r.matches["city"] == old.matches["city"]
        assert r.admin2.id == "xaa:3"  # the unit is still known
    assert villages[0].lookup(0.66, -139.605).city.name != "Big Quay"
    assert geo.lookup(0.66, -139.605).locality.id == "xaa:3"
    # boxes: which of the two answers is proven with the score
    a = geo.lookup_area(0.80, -139.651, 0.801, -139.65)
    assert a.result.city.id == "geonames:20"
    assert "city" in geo.lookup_area(0.61, -139.69, 0.89, -139.61).straddles


def test_a_town_over_the_border_is_no_village(world, tmp_path):
    # Tinyville's point lies in the next unit, whose own town it is not
    rows = [
        ((0.60, -139.40, 0.90, -139.30), "xaa:7", "East Unit", "XA", ""),
        ((0.60, -139.45, 0.90, -139.40), "xaa:2", "West Unit", "XA", ""),
    ]
    link = {"xaa:2": "geonames:2"}
    p = (0.755, -139.35)
    plain = Geocoder(packs=[world, write(tmp_path / "a", "xaa", [official(rows, units=None, geonames={})])])
    assert plain.lookup(*p).sublocality.name == "Tinyville"
    geo = Geocoder(packs=[world, write(tmp_path / "b", "xaa", [official(rows, units=None, geonames=link)])])
    assert geo.lookup(*p).locality.name == "East Unit" and geo.lookup(*p).sublocality is None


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
