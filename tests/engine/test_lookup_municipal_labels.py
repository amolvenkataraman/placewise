"""The label of a point in a municipal unit (crates/placewise-engine, results/label.rs): the ward and the
city it is a part of, or the smaller place in it, on municipal_kit's units."""

import pytest
from municipal_kit import SMALLER, official, write, write_named_world

from placewise.engine import Geocoder
from placewise.model import LabelSettings, Settings
from placewise.overrides import OverrideEngine

QUAYSIDE = (0.8075, -139.65)
STATE = "North Province, Alphaland"


def ward(tmp_path, city=None, name="Dock Ward", **options):
    """A Geocoder whose Dock Ward (or `name`) is part of `city`: of a place of the world pack, of the
    unit "county" or of none, with Big Quay in it."""
    rows = [((0.60, -139.70, 0.90, -139.60), "xaa:3", name, "XA", "ward")]
    county = official([((0.55, -139.75, 0.95, -139.25), "xaa:c", "Dock County", "XA", "")], units=set())
    links = {"city_unit": {"xaa:3": "xaa:c"}} if city == "county" else {}
    cities = {"xaa:3": city} if city and not links else {}
    units = official(rows, "admin3", units=None, geonames={}, city_geonames=cities, **links)
    packs = [write_named_world(tmp_path, SMALLER), write(tmp_path, "xaa", [county, units])]
    return Geocoder(packs=packs, **options)


def test_a_label_names_the_ward_and_its_city(tmp_path):
    p = (0.64, -139.65)  # no smaller place answers here
    geo = ward(tmp_path, "geonames:1")
    r = geo.lookup(*p)
    assert r.sublocality is None and (r.locality.id, r.city.id) == ("xaa:3", "geonames:1")
    assert r.label == f"Dock Ward, Alpha City, {STATE}"
    assert [(x.field, x.name) for x in r.label_parts[:2]] == [
        ("locality", "Dock Ward"),
        ("city", "Alpha City"),
    ]
    assert geo.lookup_area(0.639, -139.651, 0.641, -139.649).result.label == r.label
    by_city = ward(tmp_path / "c", "geonames:1", settings=Settings(label=LabelSettings(style="city")))
    assert by_city.lookup(*p).label == f"Alpha City, {STATE}"
    # a ward with its city's name, and one with more words; and a ward that is no part of a city
    labels = {
        name: ward(tmp_path / name, "geonames:1", name).lookup(*p).label
        for name in ("Alpha City", "Alpha City Ku")
    }
    assert labels == {
        "Alpha City": f"Alpha City, {STATE}",
        "Alpha City Ku": f"Alpha City Ku, Alpha City, {STATE}",
    }
    assert ward(tmp_path / "b").lookup(*p).label == f"Dock Ward, {STATE}"


@pytest.mark.parametrize(
    ("city", "first_two"),
    [
        (None, ("Big Quay", "Dock Ward")),  # what people read without the unit stays first
        ("geonames:1", ("Dock Ward", "Alpha City")),
        ("county", ("Big Quay", "Dock County")),  # no town has the county's name
    ],
)
def test_a_label_has_two_places_before_the_state(tmp_path, city, first_two):
    geo = ward(tmp_path, city)
    r = geo.lookup(*QUAYSIDE)
    assert r.sublocality.name == "Big Quay" and r.locality.name == "Dock Ward"  # the fields have all
    assert r.label == ", ".join((*first_two, STATE))
    assert geo.lookup_area(0.807, -139.651, 0.808, -139.649).result.label == r.label


@pytest.mark.parametrize(
    ("city", "renamed", "label"),
    [
        (None, "geonames:20", f"Renamed, Dock Ward, {STATE}"),
        (None, "xaa:3", f"Big Quay, Renamed, {STATE}"),
        ("geonames:1", "geonames:20", f"Dock Ward, Alpha City, {STATE}"),
        ("geonames:1", "xaa:3", f"Renamed, Alpha City, {STATE}"),
        ("geonames:1", "geonames:1", f"Dock Ward, Renamed, {STATE}"),
        ("county", "geonames:20", f"Renamed, Dock County, {STATE}"),
        ("county", "xaa:c", f"Big Quay, Renamed, {STATE}"),
    ],
)
def test_a_rename_keeps_the_labels_places(tmp_path, city, renamed, label):
    renames = {"rename": [{"id": renamed, "name": "Renamed"}]}
    rules = OverrideEngine.from_documents([("local", renames, "test", None)])
    assert ward(tmp_path, city, overrides=rules).lookup(*QUAYSIDE).label == label
