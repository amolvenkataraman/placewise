"""The English name of a town whose official names come first (`clean.town_names`): never a label or a
mistake of the world pack's where the unit's own name says it better."""

import pytest
from municipal_country_kit import known, record

from packbuild.municipal_borders import record as rec
from packbuild.municipal_borders.naming import link
from packbuild.municipal_borders.naming.names import Cleaner, unlike
from packbuild.municipal_borders.read import units


def english(name, given, tag="pl", listed=()):
    """What a unit called `name` gives as its English name, linked to a town whose own is `given`."""
    spec = {"names": [{"column": "name", "tag": tag}]}
    unit = units._unit("x:1", spec, {"name": name}, Cleaner({}), {}, tag)
    towns = known()
    towns.english = [given] * len(towns)
    unit.geonames = towns.ids[0]
    link.show_own(unit, towns, towns.index(), listed)
    return unit.names.get("en")


@pytest.mark.parametrize(
    ("name", "given"),
    [
        ("Zabierzów", "Gmina Zabierzów"),
        ("Rokycany", "Rokycany Judicial District"),
        ("Kaiseraugst", "Kaiseraugst (Lsjbot)"),
    ],
)
def test_a_label_gives_way(name, given):
    assert unlike(given, [name])
    assert english(name, given) == name


def test_an_english_name_stays():
    assert english("Köln", "Cologne", "de") is None
    assert english("Frankfurt (Oder)", "Frankfurt (Oder)", "de") is None
    assert english("ชลบุรี", "Chon Buri district", "th") is None  # no Latin name to give


def test_a_wrong_one_gives_way_where_the_record_says_so():
    assert english("Karviná", "Fryštát", "cs") is None
    assert english("Karviná", "Fryštát", "cs", ["x:1"]) == "Karviná"
    assert not rec.problems(record(clean={"english": ["codab:X001"]}))
