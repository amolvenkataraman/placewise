"""packbuild.ind.names: the curated names of Indian states and districts (datasets/names/ind.json),
keyed by kind, state and name."""

import json

import pytest

from packbuild.ind import names

SOURCE = {"title": "A notification", "url": "https://example.org/n"}
GURUGRAM = {
    "kind": "district",
    "state": "HR",
    "name": "Gurugram",
    "former": [{"name": "Gurgaon", "until": "2016"}],
    "aliases": ["Gurgaon District"],
    "lgd": "district:62",
    "source": SOURCE,
}
ODISHA = {"kind": "state", "state": "OD", "name": "Odisha", "former": [{"name": "Orissa"}], "source": SOURCE}


def write(tmp_path, units=(), cities=()):
    path = tmp_path / "ind.json"
    path.write_text(json.dumps({"_comment": "test", "units": list(units), "cities": list(cities)}), "utf-8")
    return path


def test_districts_match_by_name_former_name_or_alias_in_their_state(tmp_path):
    n = names.load(write(tmp_path, [GURUGRAM, ODISHA]))
    for spelling in ("GURUGRAM", "Gurgaon", "GURGAON DISTRICT", "gurugram"):
        assert n.district("IN-HR", spelling)["name"] == "Gurugram"
    assert n.district("IN-UP", "GURGAON") is None
    assert names.other_names(n.district("IN-HR", "Gurgaon")) == ("Gurgaon", "Gurgaon District")
    assert n.state("OD")["name"] == "Odisha" and n.state("KA") is None


@pytest.mark.parametrize(
    "entry",
    [
        {**GURUGRAM, "kind": "city"},
        {**GURUGRAM, "state": "IN-HR"},
        {**GURUGRAM, "name": ""},
        {**GURUGRAM, "source": {"title": "x", "url": "http://example.org"}},
    ],
)
def test_units_need_a_kind_a_state_a_name_and_a_source(tmp_path, entry):
    with pytest.raises(ValueError, match="needs a kind"):
        names.load(write(tmp_path, [entry]))


def test_a_unit_listed_twice_or_a_name_two_districts_share_fails(tmp_path):
    with pytest.raises(ValueError, match="listed twice"):
        names.load(write(tmp_path, [GURUGRAM, GURUGRAM]))
    other = {**GURUGRAM, "name": "Nuh", "former": [{"name": "Gurgaon"}], "aliases": []}
    with pytest.raises(ValueError, match="names two districts"):
        names.load(write(tmp_path, [GURUGRAM, other]))


def test_lgd_codes_are_optional_references(tmp_path):
    entry = {k: v for k, v in GURUGRAM.items() if k != "lgd"}
    assert names.load(write(tmp_path, [entry])).district("IN-HR", "Gurugram") == entry


def test_cities_need_a_name_a_state_and_a_source(tmp_path):
    with pytest.raises(ValueError, match="city"):
        names.load(write(tmp_path, cities=[{"name": "Bengaluru", "source": SOURCE}]))
