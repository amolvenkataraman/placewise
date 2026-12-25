"""packbuild.quality's checks of garbled names, on made-up layers and on names that only look odd."""

from types import SimpleNamespace

import numpy as np
import pytest

from packbuild import garbled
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


def test_a_name_read_in_the_wrong_encoding():
    # data 2026.11.1's eur-parks had "Parco naturale dellÃ¢Â\x80Â\x99Alta Val Borbera"
    twice = "dell\u2019Alta Val Borbera".encode().decode("latin-1").encode().decode("latin-1")
    (found,) = garbled.check_garbled(_geo(_layer([twice, "Årdalen", "Älvdalen – Ås", "Gårdsjö"])))
    assert (found.check, found.key) == ("garbled", "x:0")
    assert "dell\u2019Alta Val Borbera" in found.text


@pytest.mark.parametrize("name", ["Úštěk", "İTÜ—Ayazağa", "CAFFÈ”", "Žďár"])
def test_a_sound_name_whose_bytes_are_utf8_by_chance(name):
    # data 2026.12.1's Úštěk would have become "ښtěk", with an Arabic letter
    assert garbled.repair(name) == name
