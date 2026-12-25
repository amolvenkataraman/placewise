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
        (lambda: municipal.drawn(_layer("municipalities"), accuracy=935), "0 to 100"),
        (lambda: municipal.drawn(_layer("postal_areas"), geonames={"a:1": "geonames:7"}), "no town"),
    ],
)
def test_what_a_pack_must_not_say_is_refused(make, says):
    with pytest.raises(ValueError, match=says):
        make()
