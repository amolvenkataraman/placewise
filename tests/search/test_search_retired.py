"""Retired ids (docs/pack-format.md, "Retired ids"): through the table a pack carries, `get()` follows
a retired id to its successor and says it did, and an override rule naming one applies to the
successor (docs/overrides.md, "Retired ids")."""

import pytest
from search_kit import RETIRED, write_packs, write_retired

from placewise import _core
from placewise.engine import Geocoder
from placewise.model import Entity
from placewise.overrides import OverrideEngine

RULES = {
    "rename": [{"id": "old:alpha-city", "name": "Alphaburg"}],
    "hide": [{"id": "old:gone"}],
}


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("retired")
    write_packs(tmp)
    alpha = write_retired(tmp, tmp / "alpha-2026.11.pw")
    return [tmp / "world-2026.11", alpha, tmp / "parkspots-2026.11"]


@pytest.fixture(scope="module")
def geo(packs):
    return Geocoder(packs=packs)


def test_the_pack_carries_the_table(packs):
    want = [(e["id"], e["to"], e["note"]) for e in RETIRED["entries"]]
    assert _core.Pack(str(packs[1])).retired() == want
    assert _core.Pack(str(packs[0])).retired() is None


def test_a_retired_id_answers_its_successor_and_says_so(geo):
    e = geo.get("old:alpha-city")
    assert e.place.id == "geonames:1"
    assert e.redirected_from == "old:alpha-city"
    assert e.place == geo.get("geonames:1").place
    assert geo.get("geonames:1").redirected_from is None
    assert Entity.from_dict(e.to_dict()) == e


def test_a_successor_retired_in_turn_is_followed(geo):
    e = geo.get("old:older")
    assert (e.place.id, e.redirected_from) == ("geonames:1", "old:older")


def test_an_id_with_no_successor_is_not_found_and_says_why(geo):
    with pytest.raises(KeyError, match="retired with no successor: ambiguous"):
        geo.get("old:gone")
    with pytest.raises(KeyError, match="no place with id"):
        geo.get("old:never")


def test_an_id_a_pack_still_has_answers_as_before(geo):
    e = geo.get("geonames:2")
    assert (e.place.name, e.redirected_from) == ("Tinyville", None)


def test_a_rule_naming_a_retired_id_applies_to_its_successor(packs):
    rules = OverrideEngine.from_documents([("app", RULES, "app")])
    geo = Geocoder(packs=packs, overrides=rules)
    assert geo.get("geonames:1").place.name == "Alphaburg"
    assert geo.lookup(0.75, -139.5).city.name == "Alphaburg"
    explained = {x["type"]: x.get("redirected") for x in geo.overrides.explain() if x["layer"] == "app"}
    assert explained["rename"] == [{"from": "old:alpha-city", "to": "geonames:1", "note": "0.1 km"}]
    assert explained["hide"] == [{"from": "old:gone", "to": None, "note": "ambiguous: two of its name"}]
    # the rules given are kept as written; the Geocoder's are redirected over its packs
    assert rules.rules[0].id == "old:alpha-city"
    assert geo.overrides.rules[0].id == "geonames:1"


def test_rules_naming_no_retired_id_are_the_rules_given(packs):
    rules = OverrideEngine.from_documents([("app", {"rename": [{"id": "geonames:1", "name": "A"}]}, "app")])
    assert Geocoder(packs=packs, overrides=rules).overrides is rules
