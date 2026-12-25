"""The grade from official states and municipalities of any pack (packbuild.coverage.grade)."""

import pytest
from test_coverage_map import report_doc, shares

from packbuild.coverage.grade import THRESHOLD, WORLDWIDE, grade, worldwide


@pytest.mark.parametrize(
    ("state", "town", "city", "level"),
    [
        (THRESHOLD, THRESHOLD, 1.0, 4),  # official states and municipalities for 90% of the people each
        (1.0, 1.0, 0.5, 3),  # but a city for half of them only
        (0.89, 1.0, 1.0, 3),  # state lines of most of the country only
        (0.0, 1.0, 1.0, 3),  # Natural Earth's state lines
        (1.0, 0.89, 1.0, 3),  # municipalities for most people
        (1.0, 0.69, 1.0, 2),
        (1.0, 0.0, 1.0, 2),  # official states, city points
    ],
)
def test_official_borders_of_any_pack(state, town, city, level):
    share = shares(city=city) | {"official_state:*": state, "official_town:*": town}
    assert grade(report_doc({"TR": share}), "TR").level == level


def test_a_report_without_official_shares_reads_as_before():
    share = shares(city=1.0, a2=1.0)
    assert grade(report_doc({"MX": share}, {"MX": ["mex/admin2", "usa/states"]}), "MX").level == 3


def test_a_modelled_metro_area_is_no_extra():
    share = shares(city=1.0, a2=1.0) | {"modelled_metro:*": 1.0}
    doc = report_doc({"TR": share}) | {"keys": {"modelled_metro:*": {}}}
    assert grade(doc, "TR").extras == ("counties and districts",)
    assert worldwide(doc) == (*WORLDWIDE, "modelled metro areas")
    assert worldwide(report_doc({"TR": shares()})) == WORLDWIDE


@pytest.mark.parametrize(
    ("layer", "extra"),
    [
        ("aus-parks/parks_national", "park outlines"),
        ("eur-parks/parks_regional", "park outlines"),
        ("aus-parks/parks_local", "city and county parks"),
        ("world-parks/parks", None),  # points, not outlines
        ("eur-parks-sa/parks_national", None),  # OpenStreetMap's
    ],
)
def test_park_outlines_of_any_pack(layer, extra):
    got = grade(report_doc({"AU": shares(city=1.0)}, {"AU": [layer]}), "AU").extras
    assert got == ((extra,) if extra else ())
