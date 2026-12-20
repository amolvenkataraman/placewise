"""The Sandbox's coverage report (/coverage/report.json, read-only, gzipped on request): which report
is served by default, and what the page gets without one."""

import gzip
import hashlib
import json

import pytest
from server_kit import call, running

from placewise.service.sandbox import check_coverage, default_coverage, make_sandbox_server
from placewise.service.sandbox.coverage import fetch_report
from placewise.store.errors import StoreError

REPORT = {"kind": "placewise-coverage", "schema": 1, "version": "2026.12", "countries": {}}


@pytest.fixture
def web(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    return web


@pytest.fixture
def release(tmp_path):
    folder = tmp_path / "release"
    folder.mkdir()
    for version in ("2026.9", "2026.12.1", "2026.12"):
        (folder / f"coverage-{version}.json").write_text(json.dumps({**REPORT, "version": version}))
    (folder / "index-v3.json").write_text("{}")
    return folder


def test_default_from_the_environment_then_beside_the_packs(tmp_path, release):
    named = tmp_path / "r.json"  # an absolute path on every platform
    packs = [tmp_path / "other" / "can-2026.12.pw", release / "world-2026.12.pw"]
    assert default_coverage(packs, {"PLACEWISE_COVERAGE": str(named)}) == named
    assert default_coverage(packs, {}) == release / "coverage-2026.12.1.json"
    assert default_coverage(packs[:1], {}) is None and default_coverage((), {}) is None


def test_check_coverage(tmp_path, release):
    path = release / "coverage-2026.9.json"
    assert check_coverage(path) == path
    with pytest.raises(ValueError, match="no coverage report"):
        check_coverage(tmp_path / "none.json")
    (tmp_path / "bad.json").write_text("{")
    with pytest.raises(ValueError, match="isn't JSON"):
        check_coverage(tmp_path / "bad.json")


def test_a_computed_report_says_how_to_make_the_compact_one(tmp_path):
    path = tmp_path / "2026.12.json"
    path.write_text('{"schema": 1, "data_version": "2026.12"}')
    with pytest.raises(ValueError, match=r"python -m packbuild\.release_coverage"):
        check_coverage(path)


def test_the_report_is_served_plain_and_gzipped(fake, web, release):
    path = release / "coverage-2026.12.json"
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[], coverage=path, port=0)
    with running(server):
        plain = call(server, "GET", "/coverage/report.json")
        assert plain.status == 200 and plain.headers["Content-Type"] == "application/json"
        assert plain.json["version"] == "2026.12"
        zipped = call(server, "GET", "/coverage/report.json", headers={"Accept-Encoding": "gzip"})
        assert zipped.status == 200 and zipped.headers["Content-Encoding"] == "gzip"
        assert gzip.decompress(zipped.body) == path.read_bytes()
        assert call(server, "HEAD", "/coverage/report.json").body == b""
        assert call(server, "GET", "/coverage/coverage-2026.12.json").status == 404  # only the one path
        assert call(server, "POST", "/coverage/report.json").status == 405


# -- the report an index lists --------------------------------------------------------------------------


def _index(body, **changes):
    entry = {"url": "x", "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body), **changes}
    return {"files": {"coverage-2026.12.json": entry}}


def test_a_listed_report_is_fetched_checked_and_kept(tmp_path, release):
    body = (release / "coverage-2026.12.json").read_bytes()
    source = (release / "index-v3.json").as_uri()
    path = fetch_report(_index(body), source, tmp_path)
    assert path == tmp_path / "coverage-2026.12.json" and path.read_bytes() == body
    assert fetch_report(_index(body), "file:///nowhere/", tmp_path) == path  # the kept copy
    path.write_bytes(b"damaged")
    assert fetch_report(_index(body), source, tmp_path, offline=True) is None
    assert fetch_report(_index(body), source, tmp_path).read_bytes() == body


def test_a_copy_with_other_bytes_is_passed_over(tmp_path, release):
    body = (release / "coverage-2026.12.json").read_bytes()
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "coverage-2026.12.json").write_bytes(bytes(len(body)))
    index = {**_index(body), "mirrors": [release.as_uri() + "/"]}
    assert fetch_report(index, bad.as_uri() + "/index-v3.json", tmp_path).read_bytes() == body
    with pytest.raises(StoreError, match="isn't the file the index names"):
        fetch_report(_index(body), bad.as_uri() + "/index-v3.json", bad)


@pytest.mark.parametrize(
    "index",
    [
        {},
        {"files": []},
        {"files": {"../coverage-2026.12.json": {"sha256": "0", "size_bytes": 1}}},
        _index(b"x", size_bytes=10**9),
        _index(b"x", sha256=None),
    ],
)
def test_an_index_without_a_usable_report_gives_none(tmp_path, index):
    assert fetch_report(index, "file:///nowhere/", tmp_path) is None


def test_without_a_report_it_is_404(fake, web):
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[], port=0)
    with running(server):
        assert call(server, "GET", "/coverage/report.json").status == 404
