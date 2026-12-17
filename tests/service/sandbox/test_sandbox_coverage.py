"""The Sandbox's coverage report (/coverage/report.json, read-only, gzipped on request): which report
is served by default, and what the page gets without one."""

import gzip
import json

import pytest
from server_kit import call, running

from placewise.service.sandbox import check_coverage, default_coverage, make_sandbox_server
from placewise.service.sandbox.coverage import newest_report

REPORT = {"schema": 1, "data_version": "2026.11.1", "worldviews": {"de_facto": {"countries": {}}}}


@pytest.fixture
def web(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    return web


@pytest.fixture
def computed(tmp_path):
    folder = tmp_path / "placewise-data" / "coverage" / "computed"
    folder.mkdir(parents=True)
    for name in ("2026.9.json", "2026.11.1.json", "2026.11.json", "admin2-sources.json", "osm-sa-study.json"):
        (folder / name).write_text(json.dumps({**REPORT, "file": name}))
    (folder / "2026.11.1.md").write_text("# not a report")
    return folder


def test_the_newest_release_report_is_chosen(computed):
    assert newest_report(computed).name == "2026.11.1.json"
    assert newest_report(computed.parent / "missing") is None


def test_default_from_the_environment_then_beside_the_checkout(tmp_path, computed):
    named = tmp_path / "r.json"  # an absolute path on every platform
    assert default_coverage({"PLACEWISE_COVERAGE": str(named)}) == named
    checkout = tmp_path / "placewise"
    checkout.mkdir()
    assert default_coverage({}, checkout) is None  # not a source checkout
    (checkout / "pyproject.toml").write_text("")
    assert default_coverage({}, checkout) == computed / "2026.11.1.json"
    (tmp_path / "placewise-data").rename(tmp_path / "elsewhere")
    assert default_coverage({}, checkout) is None


def test_check_coverage(tmp_path, computed):
    assert check_coverage(computed / "2026.9.json") == computed / "2026.9.json"
    with pytest.raises(ValueError, match="no coverage report"):
        check_coverage(tmp_path / "none.json")


def test_the_report_is_served_plain_and_gzipped(fake, web, computed):
    path = computed / "2026.11.1.json"
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[], coverage=path, port=0)
    with running(server):
        plain = call(server, "GET", "/coverage/report.json")
        assert plain.status == 200 and plain.headers["Content-Type"] == "application/json"
        assert json.loads(plain.body)["file"] == "2026.11.1.json"
        zipped = call(server, "GET", "/coverage/report.json", headers={"Accept-Encoding": "gzip"})
        assert zipped.status == 200 and zipped.headers["Content-Encoding"] == "gzip"
        assert gzip.decompress(zipped.body) == path.read_bytes()
        assert call(server, "GET", "/coverage/2026.11.1.json").status == 404  # only the one path
        assert call(server, "POST", "/coverage/report.json").status == 405


def test_without_a_report_it_is_404(fake, web):
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[], port=0)
    with running(server):
        assert call(server, "GET", "/coverage/report.json").status == 404
