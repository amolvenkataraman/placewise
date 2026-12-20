"""A Geocoder given only packs: whose settings it has, and longitude 180."""

import dataclasses

import pytest
from lookup_kit import box_feature, write_world

from placewise.engine import Geocoder
from placewise.model import Settings
from placewise.packs import LayerData, write_pack


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("defaults"))


@pytest.fixture(scope="module")
def geo(world):
    return Geocoder(packs=[world])


def test_the_users_settings_are_the_default(world, tmp_path, monkeypatch):
    """placewise.toml and PLACEWISE_* apply to a plain Geocoder(), not only to the CLI."""
    (tmp_path / "placewise.toml").write_text('[worldview]\norder = ["IN"]\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLACEWISE_DATA_MODE", "locked")
    mine = Geocoder(packs=[world]).settings
    assert (tuple(mine.worldview.order), mine.data.mode) == (("IN",), "locked")
    assert Geocoder(packs=[world], settings=Settings()).settings == Settings()


@pytest.mark.parametrize("lat", [-89.0, -45.0, 0.5, 52.0, 66.5, 89.0])
def test_longitude_180_is_minus_180(geo, lat):
    east, west = geo.lookup(lat, 180.0), geo.lookup(lat, -180.0)
    assert dataclasses.replace(east, lon=west.lon) == west
    (batch,) = geo.lookup_many([lat], [180.0])
    assert batch == east


def test_the_world_pack_is_read_first_wherever_it_is_given(world, tmp_path):
    """A country pack's own `cities` (polygons here, as India's) are not the world's."""
    cities = LayerData(
        "cities", "polygon", {"id": ["x:1"], "name": ["Alphaville"]}, ("synthetic",),
        features=[box_feature(0.4, -139.9, 0.6, -139.7, fid="x:1")], types={"id": "str", "name": "str"},
    )  # fmt: skip
    land = write_pack(tmp_path, "xaa", "2026.11", [cities], created="2026-11-17T00:00:00Z")
    first, last = Geocoder(packs=[world, land]), Geocoder(packs=[land, world])
    assert [p.name for p in last.packs] == ["world", "xaa"]
    assert last.data_version == first.data_version
    for lat, lon in ((0.5, -139.8), (0.75, -138.25), (0.5, -139.0)):
        assert last.lookup(lat, lon) == first.lookup(lat, lon)
