"""Static mirrors (#18): copies of a release's files, as URLs, file:// URLs or plain directories,
tried in order (the caller's, then data.mirrors, then the index's own URL, then the index's
`mirrors`), each download checked against the index whatever host sent it."""

import json
import shutil
import socket
from pathlib import Path

import pytest
from store_kit import LocalServer, Release, leftovers

from placewise.cli import main
from placewise.model import DataSettings
from placewise.store import DownloadError, Store, net

ARCHIVE = "world-2026.11.tar.xz"


def refused_url():
    """An http URL on 127.0.0.1 nothing listens on: connection refused."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}/release/index.json"


def copy_of(release, path, *, corrupt=False):
    shutil.copytree(release.root, path)
    if corrupt:
        archive = path / ARCHIVE
        data = bytearray(archive.read_bytes())
        data[len(data) // 2] ^= 0xFF
        archive.write_bytes(bytes(data))
    return path


@pytest.fixture
def published(release):
    release.add("world", "2026.11")
    return release


def test_with_the_primary_unreachable_install_comes_from_a_local_directory(data_dir, published, tmp_path):
    """The acceptance case: the primary host blocked, `placewise data install world` reads the
    index and the pack from a plain directory holding a copy of the release."""
    copy = copy_of(published, tmp_path / "copy of release")
    argv = ["--data-dir", str(data_dir), "--index-url", refused_url()]
    code = main([*argv, "data", "install", "world", "--mirror", str(copy)])
    assert code == 0
    store = Store(data_dir, index_url=refused_url())
    assert store.installed() == {"world": ["2026.11"]}
    assert store.verify() == []
    cached = json.loads((data_dir / "index.json").read_text())
    assert cached["source"] == (copy / "index.json").as_uri()


def test_a_corrupt_copy_is_refused_then_the_primary_404s_then_the_index_mirror_serves(
    data_dir, published, tmp_path
):
    served = tmp_path / "served"
    good = copy_of(published, tmp_path / "good")
    bad = copy_of(published, tmp_path / "bad", corrupt=True)
    primary = copy_of(published, served / "release")
    (primary / ARCHIVE).unlink()  # the primary answers 404 for the pack
    doc = json.loads((primary / "index.json").read_text())
    (primary / "index.json").write_text(json.dumps({**doc, "mirrors": [good.as_uri() + "/"]}))
    with LocalServer(served) as server:
        store = Store(data_dir, index_url=server.url + "release/index.json", mirrors=[bad.as_uri()])
        assert store._get_index().core.candidates("world", [net.mirror_base(m) for m in store.mirrors]) == [
            bad.as_uri() + "/" + ARCHIVE,
            server.url + "release/" + ARCHIVE,
            good.as_uri() + "/" + ARCHIVE,
        ]
        assert store.install("world").name == "world-2026.11"
    assert store.verify() == []
    assert leftovers(data_dir) == []


def test_every_copy_failing_is_one_error_naming_each_place_tried(data_dir, published, tmp_path):
    bad = copy_of(published, tmp_path / "bad", corrupt=True)
    primary = Release(tmp_path / "primary")
    primary.packs = dict(published.packs)
    primary.write()  # the index, but not the archive: the primary's copy is missing
    store = Store(
        data_dir,
        DataSettings(mirrors=(refused_url(),)),
        index_url=primary.index_url,
        mirrors=[str(bad)],
    )
    with pytest.raises(DownloadError) as caught:
        store.install("world")
    message = str(caught.value)
    assert "none of 3 locations" in message
    for tried in (bad.as_uri() + "/" + ARCHIVE, primary.root.as_uri() + "/" + ARCHIVE, "127.0.0.1"):
        assert tried in message
    assert "sha256" in message  # the corrupt copy says why it was refused
    assert store.installed() == {}
    assert leftovers(data_dir) == []


def test_the_callers_mirrors_come_before_the_settings_and_duplicates_go():
    store = Store(
        "unused",
        DataSettings(mirrors=("https://b.example/r/", "https://a.example/r/")),
        mirrors=["https://a.example/r/"],
    )
    assert store.mirrors == ("https://a.example/r/", "https://b.example/r/")


def test_mirrors_from_the_environment(monkeypatch, tmp_path):
    from placewise.config import load_settings

    monkeypatch.setenv("PLACEWISE_DATA_MIRRORS", f"https://m.example/r/,{tmp_path}")
    assert Store("unused", load_settings().data).mirrors == ("https://m.example/r/", str(tmp_path))


def test_local_paths_become_file_urls(tmp_path, monkeypatch):
    assert net.as_url("https://m.example/r") == "https://m.example/r"
    assert net.as_url("file:///srv/r/") == "file:///srv/r/"
    assert net.as_url(tmp_path) == tmp_path.as_uri()
    assert net.as_url(f"{tmp_path}/") == tmp_path.as_uri() + "/"
    monkeypatch.chdir(tmp_path)
    assert net.as_url("rel") == (tmp_path / "rel").as_uri()
    assert net.mirror_base(str(tmp_path / "a copy")) == (tmp_path / "a copy").as_uri() + "/"
    assert net.index_locations(str(tmp_path))[-1] == (tmp_path / "index.json").as_uri()
    assert net.as_url("~/r") == (Path.home() / "r").as_uri()


def test_mirrors_still_apply_to_an_index_read_from_the_cache(data_dir, published, tmp_path):
    """Auto and locked modes plan from the cached index: its packs come from the same places."""
    mine = tmp_path / "mine"
    store = Store(data_dir, index_url=published.index_url, mirrors=[str(mine)])
    store.fetch_index()
    again = Store(data_dir, DataSettings(mode="locked"), index_url=published.index_url)
    fresh, cached = (s._get_index().core.candidates("world", [mine.as_uri()]) for s in (store, again))
    assert fresh == cached and len(fresh) > 1 and fresh[0].startswith(mine.as_uri())
