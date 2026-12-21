"""A set of packs of several releases (#53): release 2026.12.2 lists the world pack and jpn from
2026.12.1, which published them, and its own jpn-postal. A reader opens, a pin holds and the
resolver keeps each pack at the version the index lists."""

import json

import pytest

from placewise import _core
from placewise.model import DataSettings
from placewise.store import PackNotInstalled, Store

OLD, NEW = "2026.12.1", "2026.12.2"
PACKS = {
    "world": ("base", ["*"], OLD),
    "jpn": ("country", ["JP"], OLD),
    "jpn-postal": ("postal", ["JP"], NEW),
}


def _index():
    packs = {
        name: {"path": f"{v}/{name}-{v}.pw", "version": v, "sha256": "0" * 64, "size_bytes": 1, "kind": kind,
               "covers": covers, "requires": [], "fallback": [] if kind == "base" else ["world"]}
        for name, (kind, covers, v) in PACKS.items()
    }  # fmt: skip
    return {"schema": 3, "version": NEW, "assets": {"count": 4, "budget": 800}, "packs": packs}


def _pw(data_dir, name, version):
    kind, covers, _ = PACKS[name]
    manifest = {
        "schema": 3,
        "name": name,
        "version": version,
        "kind": kind,
        "covers": covers,
        "requires": [],
        "fallback": [] if kind == "base" else ["world"],
        "sources": ["synthetic"],
        "layers": {},
    }
    path = data_dir / "packs" / f"{name}-{version}.pw"
    path.parent.mkdir(parents=True, exist_ok=True)
    _core.write_pw(json.dumps(manifest), [], str(path), compress=False)
    return path


@pytest.fixture
def mirror(tmp_path):
    """The mirror's base, holding release 2026.12.2's index; its index.json URL."""
    release = tmp_path / "mirror" / NEW
    release.mkdir(parents=True)
    (release / "index-v3.json").write_text(json.dumps(_index()))
    (release / "index.json").write_text(json.dumps({"schema": 1, "packs": {}}))
    return (release / "index.json").as_uri()


@pytest.fixture
def installed(data_dir):
    """Every pack at the version 2026.12.2 lists it, and jpn and jpn-postal at the other release too."""
    for name, (_, _, version) in PACKS.items():
        _pw(data_dir, name, version)
    _pw(data_dir, "jpn", NEW)
    _pw(data_dir, "jpn-postal", OLD)
    return data_dir


def _store(data_dir, url, **settings):
    return Store(data_dir, DataSettings(**{"mode": "manual", **settings}), index_url=url)


def test_a_reader_opens_each_pack_at_the_version_the_cached_index_lists(installed, mirror):
    store = _store(installed, mirror)
    # no index cached: the world pack's release alone
    assert [p.name for p in store.regional(OLD, {"world"})] == [f"jpn-{OLD}.pw", f"jpn-postal-{OLD}.pw"]
    store.fetch_index()  # caches 2026.12.2's, whose world is the one open
    assert [p.name for p in store.regional(OLD, {"world"})] == [f"jpn-{OLD}.pw", f"jpn-postal-{NEW}.pw"]


def test_a_pin_holds_each_pack_at_the_version_its_release_lists(installed, mirror):
    _store(installed, mirror).fetch_index()
    pinned = _store(installed, mirror, pin=NEW)
    assert {n: pinned.current(n).name for n in PACKS} == {
        "world": f"world-{OLD}.pw", "jpn": f"jpn-{OLD}.pw", "jpn-postal": f"jpn-postal-{NEW}.pw"
    }  # fmt: skip
    assert pinned.update() == []  # nothing the pinned release holds is replaced
    # the cached index isn't 2026.12.1's: that pin takes each pack at 2026.12.1 itself
    assert _store(installed, mirror, pin=OLD).current("jpn-postal").name == f"jpn-postal-{OLD}.pw"


def test_ensure_installs_the_version_the_pinned_release_lists(data_dir, mirror):
    _pw(data_dir, "jpn-postal", NEW)
    store = _store(data_dir, mirror, pin=NEW)
    with pytest.raises(PackNotInstalled, match=f"version {NEW}"):
        store.current("world")  # no index cached yet: nothing says world is of an earlier release
    installs = []
    store.install = lambda name, version=None, **_: installs.append((name, version))
    store.ensure("world")  # reads the pinned release's index first: world is 2026.12.1's
    assert installs == [("world", OLD)]


def test_the_resolver_keeps_each_pack_at_the_version_the_index_lists(installed, mirror):
    from placewise.store.resolve import Preferences

    prefs = Preferences.make(regions=["JP"], kinds=["base", "country", "postal"])
    resolution = _store(installed, mirror).resolve(prefs)
    assert {(c.name, c.action) for c in resolution.packs} == {
        ("world", "keep"), ("jpn", "keep"), ("jpn-postal", "keep")
    }  # fmt: skip


def test_a_pin_of_another_release_than_the_index_fetches_nothing(installed, mirror):
    (installed / "packs" / f"jpn-postal-{NEW}.pw").unlink()
    (installed / "packs" / f"jpn-postal-{OLD}.pw").unlink()
    auto = {"mode": "auto", "auto_packs": ("postal",)}
    assert _store(installed, mirror, **auto).plan(countries={"JP"}, release=OLD) == ["jpn-postal"]
    assert _store(installed, mirror, pin=NEW, **auto).plan(countries={"JP"}, release=OLD) == ["jpn-postal"]
    # pinned to 2026.12.1: its world is the file 2026.12.2 lists, but its other packs aren't
    assert _store(installed, mirror, pin=OLD, **auto).plan(countries={"JP"}, release=OLD) == []
