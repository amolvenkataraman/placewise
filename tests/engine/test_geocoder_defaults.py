"""A Geocoder given only packs: whose settings it has."""

import pytest
from lookup_kit import write_world

from placewise.engine import Geocoder
from placewise.model import Settings


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return write_world(tmp_path_factory.mktemp("defaults"))


def test_the_users_settings_are_the_default(world, tmp_path, monkeypatch):
    """placewise.toml and PLACEWISE_* apply to a plain Geocoder(), not only to the CLI."""
    (tmp_path / "placewise.toml").write_text('[worldview]\norder = ["IN"]\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLACEWISE_DATA_MODE", "locked")
    mine = Geocoder(packs=[world]).settings
    assert (tuple(mine.worldview.order), mine.data.mode) == (("IN",), "locked")
    assert Geocoder(packs=[world], settings=Settings()).settings == Settings()
