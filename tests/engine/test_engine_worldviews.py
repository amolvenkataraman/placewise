"""Worldviews over disputed areas (worldview_kit): the pack's worldview tables decide per view the
country, admin1 (an admin-1 row, a view-only unit, none), the admin-1 demoted to admin2, the names
and the flag; every contested answer names its decision; warnings for views the tables lack; the
lock."""

import warnings

import numpy as np
import pytest
from worldview_kit import write_world

from placewise.engine import Geocoder
from placewise.model import Settings, WorldviewSettings

NORTH_STRIP = (10.9, -148.5)
BETALAND = (10.3, -148.5)
GLACIER = (11.25, -149.75)
QUIET_STRIP = (10.1, -149.1)
GAMMALAND = (12.25, -149.75)
ODD_BIT = (10.1, -147.1)
DELTA_NORTH = (10.75, -147.5)
DELTA_SOUTH = (10.3, -147.5)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("worldviews"))


@pytest.fixture
def geo(world):
    return Geocoder(packs=[world])


def test_a_whole_country_claim_is_no_dispute(geo):
    r = geo.lookup(*BETALAND)
    assert r.country.id == "iso:XB" and r.disputed is None
    assert r.sources["worldview"] == "world/worldview:0106"  # still a contested call, traced
    r = geo.lookup(*BETALAND, worldview=("XD",))  # the view still decides the country
    assert r.country.id == "iso:XD" and r.disputed is None and r.admin1 is None


def test_a_disputed_area_is_flagged_in_the_de_facto_view(geo):
    r = geo.lookup(*NORTH_STRIP)
    assert r.country.id == "iso:XB" and r.admin1.id == "iso:XB-E"
    d = r.disputed
    assert d.name == "North Strip" and d.decision == "0101"
    assert d.claimants == ("XA", "XB", "XD") and d.administered_by == "XB"
    assert d.applied_view == "de_facto" and d.views == {"de_facto": "XB", "XA": "XA", "XD": "XD"}
    assert d.names == {"de_facto": "North Strip", "XA": "Alpha North"}
    assert r.sources["worldview"] == "world/worldview:0101"


def test_a_view_moves_the_area_with_its_admin1_and_name(geo):
    r = geo.lookup(*NORTH_STRIP, worldview=("XA", "de_facto"))
    assert r.country.id == "iso:XA"
    assert r.admin1.id == "iso:XA-N" and r.sources["admin1"] == "world/admin1:worldview"
    assert r.disputed.name == "Alpha North" and r.disputed.applied_view == "XA"
    assert r.label.endswith("North Province, Alphaland")
    # the rest of Betaland stays Betaland in that view
    r = geo.lookup(*BETALAND, worldview=("XA", "de_facto"))
    assert r.country.id == "iso:XB" and r.admin1.id == "iso:XB-E" and r.disputed is None


def test_a_view_giving_no_admin1_gives_none(geo):
    r = geo.lookup(*NORTH_STRIP, worldview=("XD",))
    assert r.country.id == "iso:XD" and r.admin1 is None


def test_territorial_waters_of_an_area_belong_to_it(geo):
    r = geo.lookup(11.05, -148.5)  # 5.6 km off the North Strip
    assert r.sources["country"] == "world/countries:offshore"
    assert r.disputed.name == "North Strip"
    assert geo.lookup(11.05, -148.5, worldview=("XA",)).country.id == "iso:XA"


def test_the_sea_around_an_area_without_holder_is_the_areas(geo):
    r = geo.lookup(12.68, -149.775)  # 3.3 km off Drowned Rock, 20 km off Gammaland
    assert (r.cc, r.disputed.name) == (None, "Drowned Rock")
    assert geo.lookup(12.68, -149.775, worldview=("XA",)).cc == "XC"
    assert geo.lookup(12.625, -149.775).disputed.name == "Drowned Rock"  # on it
    assert geo.lookup(12.625, -149.775, worldview=("XA",)).cc == "XC"


def test_an_area_beyond_any_coast_is_its_holders(geo):
    r = geo.lookup(13.675, -149.275)  # Far Reef, 50 km from Epsilonland
    assert (r.cc, r.disputed.name) == ("XD", "Far Reef")
    assert geo.lookup(13.6, -149.275).cc is None  # the open sea beside it


def test_an_unnamed_admin1_is_no_admin1(geo):
    r = geo.lookup(13.1, -149.9)
    assert (r.cc, r.admin1, r.label) == ("XE", None, "Epsilonland")


def test_a_unit_that_is_nobodys_country_answers_its_holder(geo):
    r = geo.lookup(*GLACIER)
    assert r.country.id == "iso:XA" and r.admin1.id == "iso:XA-N"
    assert r.disputed.claimants == ("XA", "XB") and r.disputed.administered_by == "XA"
    assert r.disputed.views == {"de_facto": "XA", "XB": "XB"}
    assert "NWG" not in repr(r.to_dict())
    r = geo.lookup(*GLACIER, worldview=("XB",))
    assert r.country.id == "iso:XB"
    assert r.admin1 is None  # the view gives none; the glacier unit's own admin1 is never reported
    assert "NWG" not in repr(r.to_dict())


def test_an_entry_without_admin1_keeps_the_admin1_under_the_point(geo):
    assert geo.lookup(*QUIET_STRIP).country.id == "iso:XA"
    assert geo.lookup(*QUIET_STRIP).disputed.decision == "0102"
    r = geo.lookup(*QUIET_STRIP, worldview=("XB",))
    assert r.country.id == "iso:XB" and r.disputed.applied_view == "XB"
    assert r.admin1.id == "iso:XA-S"  # the entry names none: the data's admin1 for that ground


METROPOLIS = ("geonames:6", "Delta Metropolis", 10.3, -147.99, "XD", 20_000_000)


@pytest.fixture(scope="module")
def big_neighbour(tmp_path_factory):
    """Betaland with a city of 20 million just across the border, in Deltaland."""
    return Geocoder(packs=[write_world(tmp_path_factory.mktemp("merged"), cities=[METROPOLIS])])


def test_a_view_that_merges_a_country_keeps_its_places(big_neighbour):
    """Decision 0055: under XD, which claims all of Betaland, Deltaland's metropolis next door is
    not the city of a Betaland point; the view moves the country and admin1 only."""
    near = (10.3, -148.25)  # 28 km from the metropolis, 30 km from Beta Town
    assert big_neighbour.lookup(10.3, -147.9).city.name == "Delta Metropolis"
    ours = big_neighbour.lookup(*near)
    theirs = big_neighbour.lookup(*near, worldview="XD")
    assert (ours.country.id, theirs.country.id) == ("iso:XB", "iso:XD")
    assert ours.city.name == theirs.city.name == "Beta Town"
    # an area one side holds of the other is no merged country: the view's cities still count
    assert big_neighbour.lookup(*NORTH_STRIP, worldview="XD").country.id == "iso:XD"


def test_a_merged_countrys_area_proves_the_city_its_points_have(big_neighbour):
    """`lookup_area` in Betaland, towards the metropolis, agrees with its points under XD."""
    lat = 10.3
    for lon in (-148.5, -148.4, -148.3):
        area = big_neighbour.lookup_area(lat - 0.005, lon - 0.005, lat + 0.005, lon + 0.005, worldview="XD")
        points = [
            big_neighbour.lookup(lat + a, lon + b, worldview="XD").city
            for a in (-0.005, 0, 0.005)
            for b in (-0.005, 0, 0.005)
        ]
        assert len({p and p.id for p in points}) == 1
        assert "city" not in area.straddles and area.result.city == points[0], (lon, area.straddles)


def test_a_view_merges_a_unit_as_a_view_only_admin1_and_demotes_its_own(geo):
    r = geo.lookup(*GAMMALAND)
    assert r.country.id == "iso:XC" and r.admin1.id == "iso:XC-01" and r.admin2 is None
    r = geo.lookup(*GAMMALAND, worldview=("XA",))
    assert r.country.id == "iso:XA" and r.disputed is None
    assert (r.admin1.id, r.admin1.name, r.admin1.kind) == ("iso:XA-C", "Gamma Region", "admin1")
    assert r.admin1.bbox is not None  # the unit's box
    assert (r.admin2.id, r.admin2.name, r.admin2.kind) == ("iso:XC-01", "Gamma Island", "admin2")
    assert (
        r.sources["worldview"] == "world/worldview:0105" and r.sources["admin2"] == "world/admin1:worldview"
    )
    assert r.label == "Gamma Port, Gamma Region, Alphaland"


def test_an_admin1_the_tables_flag_is_disputed_and_moves_under_its_view(geo):
    r = geo.lookup(*DELTA_NORTH)
    assert r.country.id == "iso:XD" and r.admin1.id == "iso:XD-02"
    d = r.disputed
    assert (d.name, d.claimants, d.administered_by, d.decision) == ("Delta North", ("XB", "XD"), "XD", "0107")
    assert d.views == {"de_facto": "XD", "XB": "XB"}
    r = geo.lookup(*DELTA_NORTH, worldview=("XB",))
    assert r.country.id == "iso:XB" and r.admin1 is None and r.disputed.applied_view == "XB"
    # the admin-1 beside it is no one's claim
    assert geo.lookup(*DELTA_SOUTH, worldview=("XB",)).country.id == "iso:XD"


def test_an_area_an_entry_unflags_is_not_disputed(geo):
    r = geo.lookup(*ODD_BIT, worldview=("XA", "de_facto"))
    assert r.country.id == "iso:XD" and r.disputed is None


def test_the_disputed_entry_hides_disputed_areas_only(geo):
    r = geo.lookup(*NORTH_STRIP, worldview=("disputed", "de_facto"))
    assert r.country is None and r.disputed.applied_view == "disputed"
    assert geo.lookup(*BETALAND, worldview=("disputed", "de_facto")).country.id == "iso:XB"


def test_a_view_the_tables_lack_warns_once_with_the_views_they_have(geo):
    expected = "'ZZ' is not in this pack.*available: de_facto, disputed, XA, XB, XD"
    with pytest.warns(UserWarning, match=expected):
        r = geo.lookup(*NORTH_STRIP, worldview=("ZZ", "de_facto"))
    assert r.country.id == "iso:XB" and r.disputed.applied_view == "de_facto"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        geo.lookup(*NORTH_STRIP, worldview=("ZZ", "de_facto"))


def test_the_lock_holds_over_areas(world):
    settings = Settings(worldview=WorldviewSettings(order=("XA", "de_facto"), lock=True))
    geo = Geocoder(packs=[world], settings=settings)
    r = geo.lookup(*NORTH_STRIP, worldview=("de_facto",))
    assert r.country.id == "iso:XA" and r.admin1.id == "iso:XA-N"
    assert r.disputed.locked is True and r.disputed.applied_view == "XA"


@pytest.mark.parametrize("order", [None, ("XA", "de_facto"), ("XB",), ("disputed", "XD", "de_facto")])
def test_lookup_many_equals_lookup(geo, order):
    lat, lon = np.meshgrid(np.linspace(9.95, 12.6, 23), np.linspace(-150.1, -146.9, 29))
    lat, lon = lat.ravel(), lon.ravel()
    many = geo.lookup_many(lat, lon, worldview=order)
    for r, a, b in zip(many, lat, lon, strict=True):
        assert r.to_dict() == geo.lookup(float(a), float(b), worldview=order).to_dict()
