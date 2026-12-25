"""The grade from official states and municipalities of any pack (packbuild.coverage.grade)."""

import pytest
from test_coverage_map import report_doc, shares

from packbuild.coverage.grade import THRESHOLD, grade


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
