"""Municipal units beside the country packs' own rules (crates/placewise-engine, naming/municipal.rs): the
US and Canada keep theirs, India's keep a city they found by its outline and take a unit where they
had only the GeoNames score; and units on disputed ground."""

import pytest
from naming_kit import CREATED, VERSION, polygons, write_ca, write_us
from naming_kit import write_world as write_north
from test_naming_ind_layers import GURUGRAM, HOSKOTE, STRIP, WHITEFIELD, _india, _world

from packbuild import municipal
from placewise.engine import Geocoder
from placewise.model import DataSettings, Settings
from placewise.packs import write_pack

COLUMNS = ("id", "name", "country")


def _write(out, name, layer):
    return write_pack(out / name, name, VERSION, [layer], created=CREATED)


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    out = tmp_path_factory.mktemp("ind-municipal")
    towns = [
        ((10.5, -147.45, 10.6, -147.38), "drawn:IN:1", "Hosakote", "IN"),
        ((10.5, -147.38, 11, -147.1), "drawn:IN:2", "Not Bengaluru", "IN"),
    ]
    drawn = municipal.drawn(polygons("municipalities", towns, COLUMNS), geonames={"drawn:IN:1": "geonames:2"})
    strip = [((10.4, -147, 10.6, -146.8), "xoo:1", "Strip Town", "XO")]
    other = municipal.official(polygons("admin2", strip, COLUMNS))
    return _world(out), _india(out), _write(out, "ind-towns", drawn), _write(out, "xoo", other)


@pytest.fixture(scope="module")
def geo(packs):
    return Geocoder(packs=list(packs))


def test_a_drawn_town_answers_where_india_had_only_the_score(geo, packs):
    before = Geocoder(packs=list(packs[:2])).lookup(*HOSKOTE)
    assert before.sources["locality"] == "world/cities:score"
    r = geo.lookup(*HOSKOTE)
    assert r.city.id == r.locality.id == "geonames:2"
    assert r.sources["city"] == r.sources["locality"] == "ind-towns/municipalities:derived"
    assert r.matches["locality"].derived and r.matches["locality"].relation.value == "within"
    assert r.admin2 == before.admin2 and r.postal == before.postal


def test_a_city_india_found_by_its_outline_stays(geo, packs):
    before = Geocoder(packs=list(packs[:2]))
    for p in (WHITEFIELD, GURUGRAM):
        a, b = geo.lookup(*p), before.lookup(*p)
        assert (a.locality, a.city, a.sources["city"]) == (b.locality, b.city, b.sources["city"])


def test_disputed_ground_has_its_holders_units_only_while_the_view_reports_it(geo):
    r = geo.lookup(*STRIP)
    assert r.country.name == "Otherland" and r.city.id == "xoo:1"
    india = geo.lookup(*STRIP, worldview="IN")
    assert india.country.name == "India" and (india.city is None or india.city.id != "xoo:1")


def test_a_share_alike_unit_names_its_licence_though_the_place_is_the_worlds(packs, tmp_path):
    towns = [((10.2, -146.6, 10.8, -146.4), "osm:r5", "Othertown", "XO")]
    layer = municipal.official(polygons("admin3", towns, COLUMNS), geonames={"osm:r5": "geonames:4"})
    about = {"kind": "country", "covers": ["XO"], "share_alike": True, "licence": "ODbL-1.0"}
    sa = write_pack(tmp_path, "xoo-sa", VERSION, [layer], created=CREATED, about=about)
    opted_in = Settings(data=DataSettings(share_alike=True))
    r = Geocoder(packs=[packs[0], sa], settings=opted_in).lookup(10.5, -146.5)
    assert r.city.id == "geonames:4" and r.city.source != "osm"
    assert r.sources["city"] == "xoo-sa/admin3:polygon" and r.sources["licence"] == "ODbL-1.0"


def test_the_us_and_canada_packs_keep_their_towns(tmp_path):
    towns = [((10, -150, 11, -149), "x:US", "Wrong", "US"), ((10, -149, 11, -148), "x:CA", "Wrong", "CA")]
    layer = municipal.official(polygons("admin3", towns, COLUMNS))
    base = [write_north(tmp_path), write_us(tmp_path), write_ca(tmp_path)]
    plain, geo = Geocoder(packs=base), Geocoder(packs=[*base, _write(tmp_path, "wrong", layer)])
    for p in ((10.4, -149.9), (10.75, -149.2), (10.75, -148.75), (10.6, -148.2)):
        a, b = geo.lookup(*p), plain.lookup(*p)
        assert (a.locality, a.city, a.near) == (b.locality, b.city, b.near) and "Wrong" not in a.label
