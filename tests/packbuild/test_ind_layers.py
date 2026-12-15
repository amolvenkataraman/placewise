"""packbuild.ind.layers: states and districts as unions of PIN area pieces. Synthetic squares near
Bengaluru and Leh."""

import numpy as np
import pytest

from packbuild.ind import layers
from packbuild.ind.districts import District
from packbuild.ind.layers import Piece
from packbuild.ind.names import Names
from packbuild.layer import LayerData
from placewise.model import Feature, Outline

D = 0.01


def sq(col, row, x0=77.5, y0=12.9):
    """A clockwise (lon, lat) square, exact shared vertices with its neighbours."""
    x, y, x1, y1 = x0 + col * D, y0 + row * D, x0 + (col + 1) * D, y0 + (row + 1) * D
    return np.array([(x, y), (x, y1), (x1, y1), (x1, y)])


NAMES = Names(
    {("state", "LA", "Ladakh"): {"name": "Ladakh", "aliases": ["Ladak"]}},
    (),
)
DISTRICTS = {
    "indiapost:district:IN-KA:bengaluru-urban": District(
        "indiapost:district:IN-KA:bengaluru-urban", "Bengaluru Urban", "IN-KA",
        ("Bangalore Urban", "Bangalore"), ("BENGALURU URBAN",),
    ),
    "indiapost:district:IN-LA:leh": District(
        "indiapost:district:IN-LA:leh", "Leh", "IN-LA", ("Leh Ladakh",), ("LEH LADAKH", "LEH"),
    ),
}  # fmt: skip


def test_units_with_pieces_on_both_sides_get_an_india_view_row():
    pieces = [
        Piece(0, (sq(0, 0),), False),
        Piece(1, (sq(1, 0),), False),
        Piece(1, (sq(2, 0),), True),
        Piece(2, (sq(3, 0),), True),
    ]
    st = layers.states_layer(pieces, ["IN-KA", "IN-KA", "IN-LA"], NAMES, ("s",))
    c = st.columns
    assert c["id"] == ["iso:IN-KA", "iso:IN-KA#india-view", "iso:IN-LA"]  # only view-only: no suffix
    assert c["india_view_only"] == [False, True, True]
    assert c["name"] == ["Karnataka", "Karnataka", "Ladakh"] and c["iso"] == ["IN-KA", "IN-KA", "IN-LA"]
    assert c["kind"] == ["state", "state", "union territory"] and c["aliases"] == ["", "", "Ladak"]
    assert st.columns["area_km2"][0] == pytest.approx(2 * 1.205, rel=0.01)  # two cells dissolved


def test_districts_carry_the_directory_and_curated_names():
    pieces = [Piece(0, (sq(0, 0),), False), Piece(1, (sq(1, 0),), False), Piece(2, (sq(5, 5),), False)]
    ids = ["indiapost:district:IN-KA:bengaluru-urban", "indiapost:district:IN-LA:leh", ""]
    c = layers.districts_layer(pieces, ids, DISTRICTS, ("s",)).columns
    assert c["id"] == ids[:2] and c["name"] == ["Bengaluru Urban", "Leh"]
    assert c["aliases"] == ["Bangalore Urban|Bangalore", "Leh Ladakh"]
    assert c["indiapost_name"] == ["BENGALURU URBAN", "LEH LADAKH|LEH"] and c["state_code"] == [
        "IN-KA",
        "IN-LA",
    ]


def test_pincodes_layer_keeps_whole_areas_and_splits_the_rest():
    whole = Feature(
        (
            Outline(
                (((12.9, 77.5), (12.91, 77.5), (12.91, 77.51), (12.9, 77.51)),),
            ),
        ),
        {},
        "pin:1",
    )
    pins = LayerData(
        "pincodes",
        "polygon",
        {"id": ["pin:194101", "pin:560001"], "name": ["Leh H.O", "GPO"]},
        ("a",),
        features=[whole, whole],
        types={"id": "str", "name": "str"},
    )
    pieces = [Piece(0, (sq(0, 0),), False), Piece(0, (sq(1, 0),), True), Piece(1, (sq(3, 0),), False)]
    out = layers.pincodes_layer(pins, pieces, {"extra": ["", "x"]}, ("a", "b"))
    assert out.columns["id"] == ["pin:194101", "pin:194101#india-view", "pin:560001"]
    assert out.columns["india_view_only"] == [False, True, False]
    assert out.columns["extra"] == ["", "", "x"] and out.columns["name"][1] == "Leh H.O"
    assert out.features[2] is whole and out.features[1].id == "pin:194101#india-view"
    assert out.sources == ("a", "b") and out.types["india_view_only"] == "bool"
