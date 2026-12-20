"""What every test runs without: the developer's own settings. A Geocoder or Store given none reads
placewise.toml and the environment, so a test's answers would depend on the machine."""

import os

import pytest


@pytest.fixture(autouse=True)
def _no_settings_of_the_developers(tmp_path_factory, monkeypatch):
    for name in [n for n in os.environ if n.startswith("PLACEWISE_")]:
        if name not in KEPT:
            monkeypatch.delenv(name)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.getbasetemp() / "no-config"))


# what the CI jobs and local runs point tests at, not settings
KEPT = {"PLACEWISE_PACKS", "PLACEWISE_GOLDEN", "PLACEWISE_CANON_BIN", "PLACEWISE_COUNTRY_NAMES"}
