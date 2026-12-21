"""Finding the release through releases.json (#57, docs/pack-format.md, "releases.json"): an address
that isn't one release's reads it and takes the newest release whose schema the store reads; one
release's address, or a base without releases.json (data up to 2026.12.1), reads the index beside
it. No network: the releases are file:// copies."""

import json

import pytest

from placewise import _core
from placewise.model import DataSettings
from placewise.store import DownloadError, Store, StoreError, net
from tests.store.resolve.resolve_kit import index

LATEST = "https://github.com/o/r/releases/latest/download/"


def _release(base, version):
    doc = index()
    doc["version"] = version
    for name, entry in doc["packs"].items():
        entry.update(url=f"{name}.pw", sha256="0" * 64, sources=["synthetic"])
    (base / version).mkdir(parents=True)
    (base / version / "index-v3.json").write_text(json.dumps(doc))


def _releases(base, *listed):
    doc = {"schema": 1, "releases": [{"version": v, "schema": s, "index": f"{v}/{f}"} for v, s, f in listed]}
    (base / "releases.json").write_text(json.dumps(doc))


@pytest.fixture
def base(tmp_path):
    base = tmp_path / "mirror"
    _release(base, "2026.12.2")
    _release(base, "2027.01")
    _releases(
        base,
        ("2026.12.2", 3, "index-v3.json"),
        ("2027.04", 4, "index-v4.json"),  # a schema this store doesn't read, not published here
        ("2027.01", 3, "index-v3.json"),
    )
    return base


@pytest.mark.parametrize("address", ["{base}", "{base}/", "{base}/releases.json"])
def test_a_base_reads_the_newest_release_of_a_schema_it_reads(base, data_dir, address):
    store = Store(data_dir, index_url=address.format(base=base.as_uri()))
    assert store.fetch_index()["world"].version == "2027.01"
    assert store._index.source == (base / "2027.01" / "index-v3.json").as_uri()
    # the cached index is one this address leads to, so auto mode plans from it
    assert Store(data_dir, DataSettings(mode="auto"), index_url=store.index_url)._read_cache(False)
    assert not Store(data_dir, DataSettings(mode="auto"), index_url=base.parent.as_uri())._read_cache(False)


def test_one_releases_address_is_pinned(base, data_dir):
    store = Store(data_dir, index_url=(base / "2026.12.2").as_uri() + "/")
    assert store.fetch_index()["world"].version == "2026.12.2"


def test_without_releases_json_the_index_beside_the_address_is_read(base, data_dir):
    (base / "releases.json").unlink()
    (base / "index-v3.json").write_text((base / "2026.12.2" / "index-v3.json").read_text())
    assert Store(data_dir, index_url=base.as_uri()).fetch_index()["world"].version == "2026.12.2"


def test_a_mirror_is_read_the_same_way(base, data_dir, tmp_path):
    store = Store(data_dir, index_url=(tmp_path / "unreachable").as_uri(), mirrors=[str(base)])
    assert store.fetch_index()["world"].version == "2027.01"


@pytest.mark.parametrize(
    ("doc", "says"),
    [
        ("{", "not valid JSON"),
        ({"schema": 1, "releases": [{"version": "2027.01", "schema": 3, "index": "../x.json"}]}, "'..'"),
        ({"schema": 1, "releases": [{"version": "2027.04", "schema": 4, "index": "a.json"}]}, "no release"),
    ],
)
def test_a_broken_releases_json_is_that_addresss_failure(base, data_dir, doc, says):
    (base / "releases.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))
    with pytest.raises(DownloadError, match=says) as e:
        Store(data_dir, index_url=base.as_uri()).fetch_index()
    assert "index-v3.json" not in str(e.value)  # not read past it to another release's index


def test_where_releases_json_is_and_the_base_under_it():
    assert net.releases_location(LATEST) == LATEST + "releases.json"
    assert net.releases_location("https://m.example/pw") == "https://m.example/pw/releases.json"
    for pinned in (
        "https://m.example/pw/2027.01/",
        "https://m.example/pw/2027.01/index-v3.json",
        LATEST + "index.json",
    ):
        assert net.releases_location(pinned) is None
    # GitHub serves each release at releases/download/<tag>/, not beside the latest one's files
    assert net.releases_base(LATEST + "releases.json") == "https://github.com/o/r/releases/download/"
    assert net.releases_base("https://m.example/pw/2027.01/releases.json") == "https://m.example/pw/"
    assert net.index_locations("https://m.example/pw/releases.json") == [
        "https://m.example/pw/index-v3.json",
        "https://m.example/pw/index.json",
    ]
    assert net.index_read_through("https://github.com/o/r/releases/download/2027.01/index-v3.json", LATEST)
    assert not net.index_read_through(
        "https://github.com/o/s/releases/download/2027.01/index-v3.json", LATEST
    )


def test_the_compiled_releases():
    doc = b"""{"schema": 1, "releases": [
        {"version": "2026.11.1", "schema": 2, "index": "2026.11.1/index.json"},
        {"version": "2027.01", "schema": 3, "index": "2027.01/index-v3.json"}]}"""
    releases = _core.Releases.parse(doc)
    assert releases.entries() == [
        ("2027.01", 3, "2027.01/index-v3.json"),
        ("2026.11.1", 2, "2026.11.1/index.json"),
    ]
    assert releases.newest_index("file:///m/") == ("2027.01", 3, "file:///m/2027.01/index-v3.json")
    assert releases.newest_index("file:///m/", [2]) == ("2026.11.1", 2, "file:///m/2026.11.1/index.json")
    assert releases.newest_index("file:///m/", [4]) is None
    with pytest.raises(StoreError, match="listed twice"):
        _core.Releases.parse(doc.replace(b"2026.11.1", b"2027.01"))
