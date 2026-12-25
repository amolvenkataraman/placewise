"""packbuild.quality's `state-line` check, on a made-up answer to each city."""

from types import SimpleNamespace

import numpy as np

from packbuild import quality_states
from packbuild.state_borders import check

DIVISIONS = {"N": "North Region", "S": "South"}


def _geo(rows):
    """rows: (name, country, GeoNames division, people)."""
    name, country, division, people = (list(c) for c in zip(*rows, strict=True))
    named = np.array([DIVISIONS.get(d, f"Division {d}") for d in division])
    columns = {
        "name": name,
        "country": country,
        "admin1": division,
        "population": people,
        "admin1_name": named,
    }
    n = len(rows)
    cities = SimpleNamespace(count=n, lat=np.zeros(n), lon=np.zeros(n), column=columns.get)
    states = {k: np.array([s[i] for s in (NORTH, SOUTH)]) for i, k in enumerate(("id", "name", "country"))}
    layers = {"world/cities": cities, "world/admin1": SimpleNamespace(column=states.get)}
    return SimpleNamespace(layers=SimpleNamespace(layer=layers.get), admin=None)


def _answers(monkeypatch, answers):
    monkeypatch.setattr(quality_states, "answered", lambda admin, lat, lon: answers)


NORTH, SOUTH = ("iso:XX-N", "North", "XX"), ("iso:XX-S", "South", "XX")
CITIES = [(f"n{i}", "XX", "01", 100 - i) for i in range(20)] + [(f"s{i}", "XX", "02", 50) for i in range(20)]


def test_cities_on_the_wrong_side_of_a_state_line(monkeypatch):
    _answers(monkeypatch, [SOUTH] * 3 + [NORTH] * 17 + [SOUTH] * 20)
    (found,) = quality_states.check_state_lines(_geo(CITIES))
    assert (found.check, found.key) == ("state-line", "XX")
    assert found.text.startswith("3 of 40 cities: n0 in South, not Division 01, n1 in South")


def test_right_lines_and_a_mistake_or_two_of_geonames(monkeypatch):
    _answers(monkeypatch, [NORTH] * 20 + [SOUTH] * 20)
    assert quality_states.check_state_lines(_geo(CITIES)) == []
    _answers(monkeypatch, [SOUTH] * 2 + [NORTH] * 18 + [SOUTH] * 20)
    assert quality_states.check_state_lines(_geo(CITIES)) == []


def test_a_division_of_another_level_says_nothing(monkeypatch):
    both = [NORTH if i % 2 else SOUTH for i in range(40)]
    _answers(monkeypatch, both)
    assert quality_states.disagreements(_geo(CITIES)) == {}


def test_a_city_answered_in_another_country_is_not_asked(monkeypatch):
    abroad = ("iso:YY-A", "Abroad", "YY")
    _answers(monkeypatch, [abroad] * 5 + [NORTH] * 15 + [SOUTH] * 20)
    assert quality_states.disagreements(_geo(CITIES)) == {"XX": (35, [])}


def test_states_labelled_as_one_another(monkeypatch):
    cities = [("Upper", "XX", "N", 9), ("Lower", "XX", "S", 8)]
    _answers(monkeypatch, [SOUTH, NORTH])  # the outline up north is called South
    found = quality_states.check_states(_geo(cities))
    assert [(f.check, f.key) for f in found] == [("state-name", "iso:XX-N"), ("state-name", "iso:XX-S")]
    assert found[1].text == "Upper is in 'South', and that is North (iso:XX-N)"
    _answers(monkeypatch, [NORTH, SOUTH])
    assert quality_states.check_states(_geo(cities)) == []


def test_who_is_in_no_official_state():
    cells = SimpleNamespace(people=np.array([5.0, 7.0, 1.0]), lat=np.array([1.0, 2.0, 3.0]), lon=np.zeros(3))
    answers = [("h", "Hyogo"), ("h", "Hyogo"), ("k", "Kyoto")]
    held = np.array([False, False, True])
    assert check.uncovered(held, answers, cells) == [{"state": "Hyogo", "people": 12, "at": [2.0, 0.0]}]


def test_who_is_answered_a_state_that_is_gone():
    cells = SimpleNamespace(people=np.array([5.0, 7.0, 1.0, 2.0]))
    answers = [("iso:KE-800", "Western"), ("iso:KE-110", "Nairobi"), ("04/Busia", "Busia"), ("", "")]
    assert check.unknown(answers, cells, {"iso:KE-110", "iso:KE-04"}) == {"Western (iso:KE-800)": 5}


def test_who_changes_state():
    cells = SimpleNamespace(people=np.array([5.0, 7.0, 1.0]), lat=np.array([1.0, 2.0, 3.0]), lon=np.zeros(3))
    north, south = ("n", "North"), ("s", "South")
    out = check.compare([north, north, south], [south, south, south], cells)
    assert out == [{"from": "n", "to": "s", "people": 12, "at": [2.0, 0.0]}]
