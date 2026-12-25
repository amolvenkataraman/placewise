"""The columns that let a layer name towns (packbuild.municipal)."""

import dataclasses

import pytest

from packbuild import municipal
from placewise.model import Feature, Outline
from placewise.packs import LayerData


def _layer(name, ids=("a:1", "a:2", "a:3"), **more):
    square = Feature(outlines=(Outline((((0, 0), (0, 1), (1, 1), (1, 0)),)),))
    columns = {"id": list(ids), "name": [f"Unit {i}" for i in ids], "country": ["XA"] * len(ids)}
    return LayerData(name, "polygon", {**columns, **more}, ("synthetic",), features=[square] * len(ids))


def test_official_marks_its_units_and_links_them():
    layer = _layer("admin3")
    got = municipal.official(
        layer, {"a:1", "a:3"}, geonames={"a:1": "geonames:7", "a:3": ""}, city_geonames={"a:3": "geonames:1"}
    )
    assert got.columns["municipal"] == ["1", "", "1"]
    assert got.columns["geonames"] == ["geonames:7", "", ""]
    assert got.columns["city_geonames"] == ["", "", "geonames:1"]
    assert "method" not in got.columns and "accuracy" not in got.columns
    assert "municipal" not in layer.columns and got.features is layer.features


def test_official_links_a_city_unit_own_towns_and_town_names():
    got = municipal.official(
        _layer("admin3", name_tr=["Buca", "", ""]),
        geonames={"a:1": "geonames:7"},
        city_unit={"a:2": "b:9"},
        own_towns={"a:3": ("geonames:4", "geonames:5")},
        town_names={"a:1"},
    )
    assert got.columns["city_unit"] == ["", "b:9", ""]
    assert got.columns["own_towns"] == ["", "", "geonames:4|geonames:5"]
    assert got.columns["town_names"] == ["1", "", ""]
    links = {"a:1": "geonames:7"}
    assert _named(geonames=links, town_names={"a:1": ("en",)}).columns["town_names"] == ["en", "", ""]
    plain = municipal.official(_layer("admin3"))
    assert not {"city_unit", "own_towns", "town_names"} & set(plain.columns)


def _named(**given):
    return municipal.official(_layer("admin2", name_en=["A", "B", "C"]), **given)


def test_every_row_is_a_town_unless_units_says_which():
    got = municipal.official(_layer("admin2"))
    assert got.columns["municipal"] == ["1"] * 3 and "geonames" not in got.columns


def test_drawn_layers_say_so_with_their_accuracy():
    got = municipal.drawn(_layer("municipalities"), accuracy=93.5)
    assert got.columns["method"] == ["derived"] * 3 and got.columns["accuracy"] == ["93.5"] * 3
    assert "municipal" not in got.columns  # every row of the layer is one
    got = municipal.drawn(_layer("postal_areas"), accuracy={"a:2": 90.0})
    assert got.columns["accuracy"] == ["", "90", ""]
    assert municipal.drawn(_layer("admin3")).columns["municipal"] == ["1"] * 3


def test_a_layer_with_types_keeps_them():
    layer = dataclasses.replace(_layer("admin2", population=[1, 2, 3]), types={"population": "i4"})
    got = municipal.official(layer, geonames={"a:1": "geonames:7"})
    assert got.types == {"population": "i4", "municipal": "str", "geonames": "str"}


def test_a_linked_town_stays_out_of_the_name_index():
    towns = municipal.drawn(_layer("municipalities", name_ja=["い"] * 3), geonames={"a:1": "geonames:7"})
    spec = municipal.name_spec(towns)
    assert (spec.kind, spec.aliases, spec.skip) == ("locality", ("name_ja",), "geonames")
    assert municipal.name_spec(municipal.drawn(_layer("postal_areas"))).kind == "postal_code"


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (lambda: municipal.official(_layer("towns")), "admin2, admin3, admin4"),
        (lambda: municipal.official(_layer("municipalities")), "admin2, admin3, admin4"),
        (lambda: municipal.official(_layer("admin2"), {"b:1"}), "not in the layer: b:1"),
        (lambda: municipal.official(_layer("admin2"), geonames={"b:1": "geonames:7"}), "not in the layer"),
        (lambda: municipal.official(_layer("admin2"), {"a:1"}, {"a:2": "geonames:7"}), "not municipal units"),
        (lambda: municipal.official(_layer("admin2"), geonames={"a:1": "1851012"}), "not a world cities id"),
        (lambda: municipal.official(_layer("admin2", ("a:1", "a:1"))), "ids repeat"),
        (lambda: _named(city_unit={"a:1": "geonames:7"}), "go in city_geonames"),
        (lambda: _named(city_unit={"a:1": "a:1"}), "part of itself"),
        (
            lambda: _named(city_unit={"a:1": "b:1"}, city_geonames={"a:1": "geonames:7"}),
            "has city_geonames too",
        ),
        (lambda: _named(own_towns={"a:1": ("Pattaya",)}), "not a world cities id"),
        (lambda: _named(town_names={"a:1"}), "not the one unit"),
        (lambda: _named(town_names={"a:1": ("tr",)}), "no name_<tag> column for tr"),
        (
            lambda: _named(town_names={"a:1"}, geonames=dict.fromkeys(("a:1", "a:2"), "geonames:7")),
            "not the one unit that is its town: a:1",
        ),
        (
            lambda: municipal.official(_layer("admin2"), geonames={"a:1": "geonames:7"}, town_names={"a:1"}),
            "no name_<tag> column",
        ),
        (lambda: municipal.drawn(_layer("municipalities"), accuracy=935), "0 to 100"),
        (lambda: municipal.drawn(_layer("postal_areas"), geonames={"a:1": "geonames:7"}), "no town"),
    ],
)
def test_what_a_pack_must_not_say_is_refused(make, says):
    with pytest.raises(ValueError, match=says):
        make()
