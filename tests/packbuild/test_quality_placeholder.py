"""packbuild.quality's `placeholder-name` check on made-up layers, and on places that are named so."""

from types import SimpleNamespace

import numpy as np
import pytest

from packbuild.quality_placeholder import PLACEHOLDER, check_placeholder_names


def _geo(names, fields=("id", "name")):
    columns = {"id": np.array([f"x:{i}" for i in range(len(names))]), "name": np.array(names)}
    layer = SimpleNamespace(name="admin2", fields=fields, column=columns.get)
    return SimpleNamespace(packs=[type("Pack", (list,), {"name": "south-america"})([layer])])


@pytest.mark.parametrize("name", ["n.a349", "n.a.", "N/A", "Zemam Out", "TBD", "Unknown"])
def test_a_placeholder(name):
    found = check_placeholder_names(_geo(["Salto", name]))
    assert [(f.check, f.key) for f in found] == [("placeholder-name", "x:1")]


@pytest.mark.parametrize("name", ["Nan", "None", "No Name", "Na", "N.A.S. Lemoore", "Unknown Creek", ""])
def test_a_name_that_is_right(name):
    assert not PLACEHOLDER.fullmatch(name)


def test_a_layer_without_names_is_not_read():
    assert check_placeholder_names(_geo(["n.a349"], fields=("id",))) == []
