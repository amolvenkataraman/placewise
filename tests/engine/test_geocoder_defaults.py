"""A Geocoder given only packs: whose settings it has, and longitude 180."""

import dataclasses

import pytest
from lookup_kit import write_world

from placewise.engine import Geocoder
from placewise.model import Settings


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
