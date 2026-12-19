"""A Geocoder in auto mode over an index-v3.json release (#38): the regional packs its points and
searches need are resolved by kind, country and language, and the installed ones are opened. The
releases are file:// directories of synthetic packs (regional_kit)."""

import logging
import os
import shutil

import pytest
from lookup_kit import write_world
from regional_kit import AUSTRALIA, GERMANY, JAPAN, VERSION, write_release

from placewise.engine import Geocoder, _ondemand
from placewise.model import DataSettings, NameSettings, Settings
from placewise.store import Store, net


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("regional")
    with pytest.MonkeyPatch.context() as monkeypatch:
        write_release(root, monkeypatch)
    return root / "release"


@pytest.fixture
def release(tmp_path, built):
    return shutil.copytree(built, tmp_path / "release")


@pytest.fixture(autouse=True)
def _no_real_network_or_home(tmp_path, monkeypatch):
    monkeypatch.setenv("PLACEWISE_INDEX_URL", (tmp_path / "no-index-here" / "index.json").as_uri())
    monkeypatch.setenv("PLACEWISE_DATA_DIR", str(tmp_path / "env-data"))


@pytest.fixture
def geocoder(tmp_path, release):
    def make(names=None, **data):
        settings = Settings(data=DataSettings(**{"mode": "auto", **data}), names=names or NameSettings())
        store = Store(tmp_path / "data", settings.data, index_url=(release / "index.json").as_uri())
        return Geocoder(settings=settings, store=store)

    return make


def _installed(tmp_path):
    return set(Store(tmp_path / "data").installed())


def _no_network(monkeypatch):
    def refuse(url):
        raise AssertionError(f"tried to fetch {url}")

    monkeypatch.setattr(net, "_open", refuse)


def test_a_point_in_japan_gets_the_japanese_postal_pack(tmp_path, geocoder, caplog):
    geo = geocoder(auto_packs=("postal",))
    with caplog.at_level(logging.INFO, logger="placewise.store"):
        r = geo.lookup(*JAPAN)
    assert r.postal.name == "A100" and r.sources["postal"].startswith("jpn-postal/")
    assert _installed(tmp_path) == {"world", "jpn-postal"}
    assert any("downloading jpn-postal" in rec.getMessage() for rec in caplog.records)


def test_each_country_gets_its_regions_packs_or_the_pools(tmp_path, geocoder):
    geo = geocoder(auto_packs=("country", "postal"))
    de, au = geo.lookup_many(*zip(GERMANY, AUSTRALIA, strict=True))
    assert de.admin2.name == "Beta Kreis" and de.sources["postal"].startswith("western-europe-postal/")
    assert au.sources["postal"].startswith("world-postal/") and au.admin2 is None  # no pack has it
    assert _installed(tmp_path) == {"world", "western-europe", "western-europe-postal", "world-postal"}


def test_country_packs_are_the_default(tmp_path, geocoder):
    r = geocoder().lookup(*JAPAN)
    assert r.admin2.name == "Alpha District" and r.postal is None
    assert _installed(tmp_path) == {"world", "jpn"}


def test_a_new_geocoder_opens_the_regional_packs_installed(geocoder, monkeypatch):
    geo = geocoder(auto_packs=("country", "postal"))
    first = geo.lookup_many(*zip(GERMANY, JAPAN, AUSTRALIA, strict=True), languages=["de"])
    _no_network(monkeypatch)
    for mode in ("locked", "manual"):
        fresh = geocoder(mode=mode)
        assert fresh.data_version == geo.data_version and "jpn-postal" in fresh.data_version
        assert fresh.lookup_many(*zip(GERMANY, JAPAN, AUSTRALIA, strict=True), languages=["de"]) == first


def test_names_packs_follow_the_languages_asked_for(tmp_path, geocoder):
    geo = geocoder(auto_packs=())
    assert geo.lookup(*JAPAN).city.name == "Alpha City"
    assert _installed(tmp_path) == {"world"}
    assert geo.lookup(*GERMANY, languages=["de"]).country.name == "Betaland"  # it covers JP only
    assert _installed(tmp_path) == {"world"}
    assert geo.lookup(*JAPAN, languages=["de"]).city.name == "Alphastadt"
    assert _installed(tmp_path) == {"world", "world-names-de"}


def test_the_names_settings_count_as_asking(geocoder):
    geo = geocoder(names=NameSettings(languages=("de", "local")), auto_packs=())
    assert geo.lookup(*JAPAN).city.name == "Alphastadt"


def test_a_search_in_a_language_gets_its_names_packs(tmp_path, geocoder):
    geo = geocoder(auto_packs=())
    geo.find("Alpha City")
    assert _installed(tmp_path) == {"world"}
    geo.find("Alpha City", languages=["de"])
    assert _installed(tmp_path) == {"world", "world-names-de"}


def test_a_search_gets_its_kinds_packs(tmp_path, geocoder):
    geo = geocoder(auto_packs=())
    geo.find("A100", kinds="postal_code", country="JP")
    assert _installed(tmp_path) == {"world", "jpn-postal"}
    assert geo.lookup(*JAPAN).postal.name == "A100"


def test_with_nothing_missing_a_lookup_resolves_nothing(tmp_path, geocoder, monkeypatch):
    geo = geocoder(auto_packs=("country", "postal"))
    geo.lookup_many(*zip(GERMANY, JAPAN, AUSTRALIA, strict=True))
    packs = tmp_path / "data" / "packs"
    os.utime(packs, (packs.stat().st_atime, packs.stat().st_mtime - 60))  # settled a minute ago
    geo.lookup(*JAPAN)  # the last choice, kept from here on
    calls = []
    monkeypatch.setattr(Store, "installed", lambda self: calls.append("installed"))
    monkeypatch.setattr(_ondemand, "point_countries", lambda *a, **k: calls.append("countries"))
    _no_network(monkeypatch)
    for point in (JAPAN, GERMANY, AUSTRALIA):
        geo.lookup(*point)
    assert calls == []


def test_a_country_with_everything_installed_resolves_nothing(tmp_path, geocoder, monkeypatch):
    geo = geocoder()
    geo.lookup(*JAPAN)  # Germany's pack is still missing
    monkeypatch.setattr(geo._store, "fetch_for", lambda **kwargs: pytest.fail(f"asked for {kwargs}"))
    geo.lookup(*JAPAN)


@pytest.mark.parametrize("mode", ["manual", "locked"])
def test_manual_and_locked_never_download(tmp_path, geocoder, monkeypatch, caplog, mode):
    geocoder()  # the world pack and the cached index
    _no_network(monkeypatch)
    geo = geocoder(mode=mode, auto_packs=("postal",))
    with caplog.at_level(logging.INFO, logger="placewise.store"):
        assert geo.lookup(*JAPAN).postal is None
        geo.lookup(*JAPAN)
    assert sum("placewise data install jpn-postal" in r.getMessage() for r in caplog.records) == 1
    assert _installed(tmp_path) == {"world"}


def test_packs_of_two_releases_are_never_used_together(tmp_path, geocoder, caplog, monkeypatch):
    old = write_world(tmp_path / "old")  # the same pack, as an older release's
    manifest = (old / "pack.json").read_text().replace(VERSION, "2026.10")
    for codes in (("XA", "JP"), ("XB", "DE")):
        manifest = manifest.replace(*codes)
    (old / "pack.json").write_text(manifest)
    shutil.copytree(old, tmp_path / "data" / "packs" / "world-2026.10")
    monkeypatch.setattr(_ondemand, "point_countries", lambda *a, **k: {"JP"})  # its codes are invented
    geo = geocoder(auto_packs=("country", "postal"))
    with caplog.at_level(logging.INFO, logger="placewise.store"):
        geo.lookup(*JAPAN)
        geo.lookup(*JAPAN)
    assert _installed(tmp_path) == {"world"} and geo.data_version == "world-2026.10"
    held = [r.getMessage() for r in caplog.records if "placewise data update" in r.getMessage()]
    assert len(held) == 1 and "2026.10" in held[0] and VERSION in held[0]
    Store(tmp_path / "data", index_url=geo._store.index_url).update()
    assert geocoder(auto_packs=("postal",)).lookup(*JAPAN).postal.name == "A100"


def test_a_failed_download_is_left_out_and_not_retried(tmp_path, release, geocoder, caplog):
    (release / f"jpn-postal-{VERSION}.pw").write_bytes(b"not the pack")
    geo = geocoder(auto_packs=("country", "postal"))
    with caplog.at_level(logging.INFO, logger="placewise.store"):
        r = geo.lookup(*JAPAN)
        geo.lookup(*JAPAN)
    assert r.admin2.name == "Alpha District" and r.postal is None
    assert sum("downloading jpn-postal" in rec.getMessage() for rec in caplog.records) == 1


def test_offline_the_lookup_goes_on_with_what_is_installed(tmp_path, release, geocoder):
    geo = geocoder()
    release.rename(tmp_path / "gone")
    r = geo.lookup(*JAPAN)
    assert r.country.name == "Alphaland" and r.admin2 is None
