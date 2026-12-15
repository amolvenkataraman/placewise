"""packbuild.ind.districts: each PIN area's state and district from the India Post directory, on
a synthetic grid of PIN areas (0.01 degree squares near Bengaluru). District names are real."""

import numpy as np
import pytest

from packbuild.ind import districts as ds
from packbuild.ind.names import Names

X0, Y0, D = 77.5, 12.9, 0.01
SOURCE = {"title": "A notification", "url": "https://example.org/n"}


def cell(col, row):
    """A PIN area's rings: the clockwise square at grid (col, row)."""
    x, y, x1, y1 = X0 + col * D, Y0 + row * D, X0 + (col + 1) * D, Y0 + (row + 1) * D
    return [np.array([(x, y), (x, y1), (x1, y1), (x1, y)])]


NAMES = Names(
    {
        ("district", "MH", "Chhatrapati Sambhajinagar"): {
            "name": "Chhatrapati Sambhajinagar", "former": [{"name": "Aurangabad", "until": "2023"}],
        },
        ("district", "MH", "Ahilyanagar"): {
            "name": "Ahilyanagar", "former": [{"name": "Ahmednagar"}, {"name": "Ahmadnagar"}],
        },
    },
    (),
)  # fmt: skip


def test_adjacency_measures_shared_borders():
    adj = ds.adjacency([cell(0, 0), cell(1, 0), cell(5, 5)])
    assert adj == {(0, 1): pytest.approx(D)}


@pytest.mark.parametrize(
    ("published", "name"),
    [
        ("24 PARAGANAS NORTH", "24 Paraganas North"),
        ("LAHUL AND SPITI", "Lahul and Spiti"),
        ("KAIMUR (BHABUA)", "Kaimur (Bhabua)"),
        ("JANJGIR-CHAMPA", "Janjgir-Champa"),
        ("Gaurella Pendra Marwahi", "Gaurella Pendra Marwahi"),
        ("S.A.S Nagar", "S.A.S Nagar"),
    ],
)
def test_title_case(published, name):
    assert ds.title_case(published) == name


def test_ids_derive_from_state_and_name():
    assert (
        ds.district_id("IN-MH", "Chhatrapati Sambhajinagar")
        == "indiapost:district:IN-MH:chhatrapati-sambhajinagar"
    )
    assert ds.district_id("IN-AP", "Y.S.R. Kadapa") == "indiapost:district:IN-AP:y-s-r-kadapa"


def test_curated_names_merge_the_directorys_spellings():
    pins = ["431001", "414001", "414002", "843101"]
    rings = [cell(0, 0), cell(5, 0), cell(6, 0), cell(9, 9)]
    published = [
        ("AURANGABAD", "IN-MH"),
        ("AHMEDNAGAR", "IN-MH"),
        ("Ahmadnagar", "IN-MH"),
        ("AURANGABAD", "IN-BR"),
    ]
    a = ds.assign(pins, rings, published, NAMES)
    assert a.district == [
        "indiapost:district:IN-MH:chhatrapati-sambhajinagar",
        "indiapost:district:IN-MH:ahilyanagar",
        "indiapost:district:IN-MH:ahilyanagar",
        "indiapost:district:IN-BR:aurangabad",  # Bihar's Aurangabad was never renamed
    ]
    ahilyanagar = a.districts["indiapost:district:IN-MH:ahilyanagar"]
    assert ahilyanagar.aliases == ("Ahmednagar", "Ahmadnagar")  # the directory's spellings add nothing
    assert ahilyanagar.indiapost_names == ("AHMEDNAGAR", "Ahmadnagar")
    assert a.districts["indiapost:district:IN-BR:aurangabad"].name == "Aurangabad"
    assert a.state == ["IN-MH", "IN-MH", "IN-MH", "IN-BR"] and set(a.rule) == {"indiapost"}


def test_pin_areas_without_offices_take_the_longest_shared_border():
    rings = [cell(0, 0), cell(1, 0), cell(2, 0), cell(9, 9)]
    published = [("KOLAR", "IN-KA"), ("", ""), ("", ""), ("", "")]
    a = ds.assign(["1", "2", "3", "4"], rings, published, NAMES)
    assert a.district == ["indiapost:district:IN-KA:kolar"] * 3 + [""]  # an island gets none
    assert a.rule == ["indiapost", "neighbours", "neighbours", ""]


def test_two_districts_with_one_id_fail_the_build():
    published = [("DAMAN & DIU", "IN-DH"), ("DAMAN DIU", "IN-DH")]  # folded apart, one slug
    with pytest.raises(ValueError, match="two districts make the id indiapost:district:IN-DH:daman-diu"):
        ds.assign(["1", "2"], [cell(0, 0), cell(3, 0)], published, Names({}, ()))
