"""packbuild.quality's `garbled-name` check on made-up layers, and on names that only look odd."""

from types import SimpleNamespace

import numpy as np
import pytest

from packbuild.quality_garbled import GARBLED, check_garbled_names


def _layer(names, fields=("id", "name")):
    columns = {"id": np.array([f"x:{i}" for i in range(len(names))]), "name": np.array(names)}
    return SimpleNamespace(name="admin4", fields=fields, column=columns.get)


def _geo(*layers):
    pack = type("Pack", (list,), {"name": "fra-municipal"})(layers)
    return SimpleNamespace(packs=[pack])


@pytest.mark.parametrize(
    "name", ["H½rdt", "Marcq-en-Bar½ul", "¼uilly", "Le R÷ulx", "Orl\ufffdans", "NÃ®mes", "Saint\x92Ouen"]
)
def test_a_garbled_name(name):
    found = check_garbled_names(_geo(_layer(["Hœrdt", name])))
    assert [(f.check, f.key) for f in found] == [("garbled-name", "x:1")]


@pytest.mark.parametrize("name", ["1½ Mile Creek", "Camp 2½", "São Paulo", "ÂNGELO", "Œuilly", "Nîmes", ""])
def test_a_name_that_is_right(name):
    assert not GARBLED.search(name)


def test_a_layer_without_names_is_not_read():
    assert check_garbled_names(_geo(_layer(["H½rdt"], fields=("id",)))) == []
