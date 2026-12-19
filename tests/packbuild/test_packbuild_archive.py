"""Archive mode (packbuild.archive), the lockfile (packbuild.lockfile) and `python -m
packbuild.sources fetch --all | lock | add` (packbuild.sources_cli), on a fake registry and a fake
web: inputs land once in <archive>/<source>/<retrieved>/<download>/<file> with a sidecar, builds
read links to them, nothing deletes them, and the lockfile's hashes are checked."""

import hashlib
import io
import json
import os
import urllib.error

import pytest

from packbuild import archive, fetch, lockfile, sources_cli
from packbuild import sources as registry_module
from packbuild.sources.parks import _rest
from placewise.model import Source

ZIP = "https://example.org/data/raw.zip"
CSV = "https://example.org/data/table.csv"
PREFIX = "https://example.org/json/main/"
LAYER = "https://example.org/arcgis/rest/services/Parks/FeatureServer/0"
SHARED = "https://example.org/arcgis/rest/services/Shared/MapServer"


def _source(sid, downloads):
    return Source(
        id=sid, name=sid, url="https://example.org", licence="CC-BY-4.0", credit=sid, downloads=downloads
    )


REGISTRY = {
    "alpha": _source("alpha", {"raw": ZIP, "table": CSV, "dates": PREFIX, "service": SHARED}),
    "beta": _source("beta", {"parks": LAYER, "service": SHARED}),
}


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@pytest.fixture
def web(monkeypatch):
    """{url: bytes} the fake web serves; a URL missing from it is a 403. `calls` lists requests."""
    pages = {ZIP: b"zip bytes", CSV: b"a,b\n1,2\n", PREFIX + "en/ca.json": b"{}"}
    calls = []

    def urlopen(request, timeout=None):
        calls.append(request.full_url)
        if request.full_url not in pages:
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, None)
        return _Response(pages[request.full_url])

    monkeypatch.setattr(fetch.urllib.request, "urlopen", urlopen)
    pages_calls = type("Web", (), {"pages": pages, "calls": calls})()
    return pages_calls


@pytest.fixture
def raw(tmp_path, monkeypatch):
    """Archive mode on, at tmp/raw, with the fake registry."""
    root = tmp_path / "raw"
    monkeypatch.setenv(archive.ENV_ARCHIVE, str(root))
    monkeypatch.setattr(registry_module, "SOURCES", REGISTRY)
    return root


def _day(root, source):
    (day,) = [d.name for d in (root / source).iterdir()]
    return day


def test_archive_mode_downloads_once_into_the_archive_and_links_it_into_the_cache(tmp_path, raw, web):
    cache = tmp_path / "cache"
    got = fetch.fetch(ZIP, cache)
    day = _day(raw, "alpha")
    stored = raw / "alpha" / day / "raw" / "raw.zip"
    assert got == cache / "raw.zip" and got.read_bytes() == b"zip bytes"
    assert os.path.samefile(got, stored)  # a hard link, not a second copy
    meta = json.loads(archive.sidecar(stored).read_text())
    assert meta["source"] == "alpha" and meta["download"] == "raw" and meta["file"] == "raw/raw.zip"
    assert meta["licence"] == "CC-BY-4.0" and meta["kind"] == "file" and meta["url"] == ZIP
    assert meta["retrieved"] == day and meta["size"] == 9 and meta["sha256"] == archive.digest(stored)[0]
    assert not os.access(stored, os.W_OK)  # read-only
    # a second build, with an empty cache, reads the archived copy: no download
    fetch.fetch(ZIP, tmp_path / "other-cache")
    assert web.calls == [ZIP]


def test_delete_downloads_never_deletes_archived_inputs(tmp_path, raw, web):
    cache = tmp_path / "cache"
    got = fetch.fetch(ZIP, cache)
    stored = raw / "alpha" / _day(raw, "alpha") / "raw" / "raw.zip"
    args = type("Args", (), {"cache_dir": cache, "out": cache / "out", "keep_downloads": False})()
    deleted = fetch.delete_downloads(args)
    assert got in deleted and not got.exists()
    assert stored.read_bytes() == b"zip bytes" and archive.sidecar(stored).exists()


def test_an_archive_inside_the_cache_is_never_deleted(tmp_path, monkeypatch, web):
    cache = tmp_path / "cache"
    root = cache / "raw"
    monkeypatch.setenv(archive.ENV_ARCHIVE, str(root))
    monkeypatch.setattr(registry_module, "SOURCES", REGISTRY)
    folder = _rest.fetch_query(LAYER, "1=1", cache, "parks", post=_FakeService([1, 2]))
    assert root in folder.parents
    args = type("Args", (), {"cache_dir": cache, "out": cache / "out", "keep_downloads": False})()
    fetch.delete_downloads(args)
    assert folder.is_dir() and list(folder.glob("page-*.json"))


def test_archive_mode_refuses_urls_the_registry_does_not_list(tmp_path, raw, web):
    with pytest.raises(ValueError, match="not a download"):
        fetch.fetch("https://example.org/elsewhere.zip", tmp_path / "cache")
    with pytest.raises(ValueError, match="several sources"):
        archive.locate(SHARED)
    assert archive.locate(SHARED, source="beta", name="lyr_e").file == "service/lyr_e"


def test_a_prefix_download_keeps_the_rest_of_the_url_as_its_path(tmp_path, raw, web):
    fetch.fetch(PREFIX + "en/ca.json", tmp_path / "cache")
    stored = raw / "alpha" / _day(raw, "alpha") / "dates" / "en" / "ca.json"
    assert stored.read_bytes() == b"{}"
    assert json.loads(archive.sidecar(stored).read_text())["file"] == "dates/en/ca.json"


def test_the_copy_the_lockfile_pins_wins_over_a_newer_one(tmp_path, raw, web, monkeypatch):
    for day, body in (("2026-01-01", b"old"), ("2026-06-01", b"new")):
        target = raw / "alpha" / day / "raw" / "raw.zip"
        target.parent.mkdir(parents=True)
        target.write_bytes(body)
        archive.sidecar(target).write_text(json.dumps({"url": ZIP, "sha256": "x", "size": 3}))
    assert fetch.fetch(ZIP, tmp_path / "a").read_bytes() == b"new"
    lock = tmp_path / "sources.lock.json"
    entry = _lock_entry("alpha", "raw", "raw/raw.zip", ZIP, retrieved="2026-01-01")
    lockfile.dump([entry], lock)
    monkeypatch.setenv(lockfile.ENV_LOCKFILE, str(lock))
    assert fetch.fetch(ZIP, tmp_path / "b").read_bytes() == b"old"
    assert web.calls == []


class _FakeService:
    def __init__(self, ids):
        self.ids = ids

    def __call__(self, url, params):
        if params.get("returnIdsOnly") == "true":
            return json.dumps({"objectIds": self.ids}).encode()
        batch = [int(i) for i in params["objectIds"].split(",")]
        ring = [[0, 0], [0, 1], [1, 1], [0, 0]]
        return json.dumps({"features": [{"attributes": {"OBJECTID": i}, "geometry": {"rings": [ring]}}
                                        for i in batch]}).encode()  # fmt: skip


def test_service_pages_are_one_archived_input_with_their_recipe(tmp_path, raw):
    folder = _rest.fetch_query(
        LAYER, "1=1", tmp_path / "cache", "parks", page_size=1, post=_FakeService([1, 2])
    )
    day = _day(raw, "beta")
    assert folder == raw / "beta" / day / "parks" / "parks"
    meta = json.loads(archive.sidecar(folder).read_text())
    assert meta["kind"] == "pages" and meta["file"] == "parks/parks" and meta["pages"] == 2
    assert archive.digest(folder) == (meta["sha256"], meta["size"])
    assert meta["fetch"]["method"] == "arcgis-query" and meta["fetch"]["page_size"] == 1
    # reused from the archive: the service isn't asked again
    again = _rest.fetch_query(LAYER, "1=1", tmp_path / "c2", "parks", post=_FakeService([]))
    assert again == folder


def _lock_entry(source, download, file, url, retrieved="2026-01-01", sha="x", archived=True):
    return {
        "source": source, "download": download, "file": file, "kind": "file", "url": url, "sha256": sha,
        "size": 3, "retrieved": retrieved, "licence": "CC-BY-4.0", "archived": archived,
    }  # fmt: skip


def test_an_archived_page_folder_is_one_every_user_can_read(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir(mode=0o700)  # as tempfile.mkdtemp makes it
    (pages / "page-0000.json").write_text("{}")
    archive.protect(pages)
    assert pages.stat().st_mode & 0o777 == 0o755
    assert not (pages / "page-0000.json").stat().st_mode & 0o222


def test_lock_lists_every_archived_input_and_every_unarchived_download(tmp_path, raw, web):
    fetch.fetch(ZIP, tmp_path / "cache")
    entries, report = sources_cli.lock([], raw, registry=REGISTRY)
    by_file = {(e["source"], e["file"]): e for e in entries}
    zip_entry = by_file[("alpha", "raw/raw.zip")]
    assert (
        zip_entry["archived"]
        and zip_entry["sha256"] == archive.digest(archive.find(raw, archive.locate(ZIP)))[0]
    )
    table = by_file[("alpha", "table/table.csv")]
    assert not table["archived"] and table["sha256"] is None and table["url"] == CSV and table["note"]
    assert by_file[("beta", "service/MapServer")]["kind"] == "pages"
    assert any(line.startswith("added") for line in report)
    assert any(line.startswith("unarchived alpha table") for line in report)
    # written sorted and read back unchanged
    path = tmp_path / "sources.lock.json"
    lockfile.dump(entries, path)
    assert lockfile.load(path) == entries


def test_lock_keeps_the_locked_copy_unless_refreshed(tmp_path, raw):
    for day, body in (("2026-01-01", b"old"), ("2026-06-01", b"new")):
        target = raw / "alpha" / day / "raw" / "raw.zip"
        target.parent.mkdir(parents=True)
        target.write_bytes(body)
        sha, size = archive.digest(target)
        meta = {"url": ZIP, "sha256": sha, "size": size, "source": "alpha", "download": "raw",
                "file": "raw/raw.zip"}  # fmt: skip
        archive.sidecar(target).write_text(json.dumps(meta))
    old = archive.digest(raw / "alpha" / "2026-01-01" / "raw" / "raw.zip")[0]
    locked = [{**_lock_entry("alpha", "raw", "raw/raw.zip", ZIP, sha=old), "note": "reviewed"}]
    kept, report = sources_cli.lock(locked, raw, registry=REGISTRY)
    entry = next(e for e in kept if e["file"] == "raw/raw.zip")
    assert entry["retrieved"] == "2026-01-01" and entry["note"] == "reviewed"
    assert any(line.startswith("newer") for line in report)
    moved, report = sources_cli.lock(locked, raw, refresh={"alpha"}, registry=REGISTRY)
    entry = next(e for e in moved if e["file"] == "raw/raw.zip")
    assert entry["retrieved"] == "2026-06-01" and entry["sha256"] != old and entry["note"] == "reviewed"
    assert any(line.startswith("changed") for line in report)


def test_fetch_all_checks_every_hash(tmp_path, raw, web):
    fetch.fetch(ZIP, tmp_path / "cache")
    entries, _ = sources_cli.lock([], raw, registry=REGISTRY)
    entries = [e for e in entries if e["source"] == "alpha" and e["download"] in ("raw", "table")]
    table = next(e for e in entries if e["download"] == "table")
    assert table["sha256"] is None  # not archived yet: nothing locked to compare with
    results = {e["download"]: status for e, status, _ in sources_cli.fetch_all(entries, raw)}
    assert results == {"raw": sources_cli.OK, "table": sources_cli.NEW}
    # the lockfile accepted other bytes than the web serves now: changed
    table.update(sha256=hashlib.sha256(b"locked bytes").hexdigest(), retrieved="2000-01-01", archived=True)
    statuses = {e["download"]: s for e, s, _ in sources_cli.fetch_all(entries, raw)}
    assert statuses["table"] == sources_cli.CHANGED
    # a host that refuses scripts: failed, with the URL to fetch by hand
    blocked = _lock_entry("alpha", "raw", "raw/blocked.zip", "https://example.org/data/blocked.zip", sha=None,
                          archived=False)  # fmt: skip
    ((_, status, detail),) = sources_cli.fetch_all([blocked], raw)
    assert status == sources_cli.FAILED and "403" in detail


def test_fetch_all_finds_corrupted_archives(tmp_path, raw, web):
    fetch.fetch(ZIP, tmp_path / "cache")
    entries, _ = sources_cli.lock([], raw, registry=REGISTRY)
    entry = next(e for e in entries if e["download"] == "raw")
    stored = raw / "alpha" / entry["retrieved"] / "raw" / "raw.zip"
    stored.chmod(0o644)
    stored.write_bytes(b"bit rot")
    ((_, status, _),) = sources_cli.fetch_all([entry], raw)
    assert status == sources_cli.CORRUPT


def test_add_archives_a_file_downloaded_by_hand(tmp_path, raw):
    by_hand = tmp_path / "table.csv"
    by_hand.write_bytes(b"x,y\n")
    target = sources_cli.add("alpha", "table", by_hand, raw, registry=REGISTRY)
    meta = json.loads(archive.sidecar(target).read_text())
    assert target.read_bytes() == b"x,y\n" and meta["manual"] and meta["url"] == CSV
    assert meta["file"] == "table/table.csv"
    entries, _ = sources_cli.lock([], raw, registry=REGISTRY)
    entry = next(e for e in entries if e["file"] == "table/table.csv")
    assert entry["archived"] and entry["manual"]
    with pytest.raises(ValueError, match="prefix"):
        sources_cli.add("alpha", "dates", by_hand, raw, registry=REGISTRY)


def test_lock_rewrites_the_generated_block_of_research_docs(tmp_path):
    docs = tmp_path / "research" / "sources"
    docs.mkdir(parents=True)
    doc = docs / "alpha.md"
    doc.write_text(
        f"# Alpha\n\n## Archived inputs\n\n{sources_cli.MARK_BEGIN}\nold\n{sources_cli.MARK_END}\n"
    )
    entry = _lock_entry("alpha", "raw", "raw/raw.zip", ZIP, sha="ab" * 32)
    assert sources_cli.write_research_tables([entry], docs) == [doc]
    text = doc.read_text()
    assert "old" not in text and "`raw/raw.zip` | 2026-01-01 | 3 | `" + "ab" * 32 in text
    assert sources_cli.write_research_tables([entry], docs) == []  # already current


def test_the_command_line_needs_an_archive(capsys, monkeypatch):
    with pytest.raises(SystemExit):
        sources_cli.main(["lock"])
    assert "no archive" in capsys.readouterr().err
