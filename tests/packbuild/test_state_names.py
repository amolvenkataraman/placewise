"""packbuild.state_names: states Natural Earth labels as one another, told by the cities in them."""

from types import SimpleNamespace

import numpy as np

from packbuild import state_names
from placewise.model import Feature, Outline
from placewise.packs import LayerData

STATES = {
    "iso:GY-EB": ("GY", "East Berbice-Corentyne"),
    "iso:GY-DE": ("GY", "Demerara-Mahaica"),
    "iso:GY-BA": ("GY", "Barima-Waini"),
    "iso:XX-EB": ("XX", "Demerara-Mahaica"),  # a namesake elsewhere is nobody's
}


def test_a_state_named_as_another_one_of_its_country():
    said = {
        "GY.12": ("Demerara-Mahaica Region", "iso:GY-EB"),
        "GY.13": ("East Berbice-Corentyne", "iso:GY-DE"),
        "GY.10": ("Barima-Waini", "iso:GY-BA"),
        "XX.1": ("Barima-Waini", "iso:XX-EB"),
    }
    wrong = state_names.mislabelled(said, STATES)
    assert wrong == {"iso:GY-EB": "iso:GY-DE", "iso:GY-DE": "iso:GY-EB"} == state_names.trades(wrong)


def test_a_line_drawn_wrong_is_no_wrong_label():
    states = {"kr:46": ("KR", "South Jeolla"), "kr:29": ("KR", "Gwangju"), "kr:41": ("KR", "Gyeonggi")}
    both = {"KR.16": ("South Jeolla", "kr:46"), "KR.18": ("Gwangju", "kr:46")}
    assert state_names.mislabelled(both, states) == {}  # Gwangju's cities fall in South Jeolla, itself right
    other = {"KR.18": ("Gwangju", "kr:46"), "KR.99": ("Honam", "kr:41")}
    assert state_names.mislabelled(other, states) == {"kr:46": "kr:29"}  # reported
    assert state_names.trades({"kr:46": "kr:29"}) == {}  # but nothing trades with it: left to a person


def test_only_a_closed_trade_is_one():
    assert state_names.trades({"a": "b", "b": "c", "c": "a", "d": "a"}) == {"a": "b", "b": "c", "c": "a"}
    assert state_names.trades({"a": "b", "c": "b"}) == {}


def test_the_word_for_its_kind_says_nothing():
    assert state_names.bare("Tungurahua Province") == state_names.bare("Provincia de Tungurahua")[3:].strip()
    assert state_names.bare("Capital Region") == "capital region"  # nothing else in it


def test_relabel_moves_the_label_and_leaves_the_outline_and_its_links():
    def square(x):
        return Feature((Outline((((0, x), (0, x + 1), (1, x + 1), (1, x)),)),), {}, "old")

    admin1 = LayerData(
        "admin1",
        "polygon",
        {
            "id": ["iso:EC-N", "iso:EC-T", "iso:EC-P"],
            "name": ["Napo", "Tungurahua", "Pichincha"],
            "code": ["N", "T", "P"],
            "country": ["EC"] * 3,
            "geonames": ["geonames:3650445", "geonames:3653890", "geonames:3653224"],
        },
        ("naturalearth",),
        features=[square(0), square(2), square(4)],
    )
    cities = SimpleNamespace(
        lat=np.full(5, 0.5),
        lon=np.array([0.2, 0.6, 1.9, 4.5, 2.6]),
        columns={
            "country": ["EC", "EC", "EC", "EC", "CO"],
            "admin1": ["19", "19", "23", "18", "99"],
            "admin1_name": ["Tungurahua Province", "Tungurahua Province", "Napo", "Pichincha", "Napo"],
        },
    )
    said = state_names.read_witness(admin1, cities)  # Napo's only city is 11 km off its coast
    assert said["EC.19"] == ("Tungurahua Province", "iso:EC-N") and "CO.99" not in said
    new, moved = state_names.relabel(admin1, said)
    assert moved == {"iso:EC-N": "iso:EC-T", "iso:EC-T": "iso:EC-N"}
    assert new.columns["id"] == ["iso:EC-T", "iso:EC-N", "iso:EC-P"] == [f.id for f in new.features]
    assert new.columns["name"] == ["Tungurahua", "Napo", "Pichincha"] and new.columns["code"] == [*"TNP"]
    assert new.columns["geonames"] == admin1.columns["geonames"]
    assert [f.outlines for f in new.features] == [f.outlines for f in admin1.features]
    assert state_names.relabel(new, state_names.read_witness(new, cities))[1] == {}
