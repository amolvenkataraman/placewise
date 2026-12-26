"""A public Sandbox's files (placewise.tools.sandbox_site): what the static build of the page reads
in place of the server, over a synthetic release."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from release_kit import make_release

from placewise.service.sandbox.files import PAGE_CSP
from placewise.tools.sandbox_site import SiteError, build_site, main, packs_base

REGISTER = Path(__file__).parent / "decisions"


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    return make_release(tmp_path_factory.mktemp("release") / "2026.12")


@pytest.fixture
def web(tmp_path):
    (tmp_path / "web" / "assets").mkdir(parents=True)
    (tmp_path / "web" / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    (tmp_path / "web" / "assets" / "sandbox-1.js").write_text("// the page")
    return tmp_path / "web"


def _read(path):
    return json.loads(path.read_text())


def test_every_pack_is_ready_and_nothing_is_to_agree_to(release, tmp_path, web):
    out = tmp_path / "site"
    build_site([release], out, web=web, decisions=REGISTER)
    state = _read(out / "sandbox" / "state.json")
    assert state["mode"] == "static"
    assert state["started"] is True
    assert state["release"] == "2026.12"
    assert state["error"] is None
    assert {n for n, s in state["packs"].items() if s["state"] == "ready"} == {
        "world-admin", "world", "world-water", "can", "can-zip", "usa",
    }  # fmt: skip
    assert state["packs"]["rus-sa"]["state"] == "refused"  # share-alike: not published by default
    assert state["packs"]["can"]["size"] == (release / "can-2026.12.pw").stat().st_size
    catalog = _read(out / "sandbox" / "catalog.json")
    assert catalog["packs"]["can-zip"]["requires"] == ["can"]
    assert catalog["packs"]["rus-sa"]["share_alike"] is True
    assert (out / "index.html").is_file()
    assert (out / "assets" / "sandbox-1.js").is_file()


def test_the_index_points_at_the_published_files_with_their_hashes(release, tmp_path):
    out = tmp_path / "site"
    doc = build_site([release], out)
    index = _read(out / "packs" / "index.json")
    names = [p["name"] for p in index["packs"]]
    assert "rus-sa" not in names
    can = next(p for p in index["packs"] if p["name"] == "can")
    assert can["url"] == "/packs/can/"
    assert can["file"] == "can-2026.12.pw"
    assert can["size"] == (release / "can-2026.12.pw").stat().st_size
    assert can["head_bytes"] > 0
    assert can["sha256"] == hashlib.sha256((release / "can-2026.12.pw").read_bytes()).hexdigest()
    # what to upload, beside the site and never in it (it names this machine's paths)
    uploads = _read(tmp_path / "uploads.json")
    assert uploads == doc
    assert not (out / "uploads.json").exists()
    assert {f["key"] for f in uploads["files"]} == {f"packs/{n}/{n}-2026.12.pw" for n in names}
    entry = next(f for f in uploads["files"] if f["key"] == "packs/can/can-2026.12.pw")
    assert entry["sha256"] == can["sha256"]
    assert Path(entry["path"]) == (release / "can-2026.12.pw").resolve()
    # no pack is copied into the site: they go to the bucket
    assert not list(out.rglob("*.pw"))


def test_share_alike_packs_only_when_asked(release, tmp_path):
    build_site([release], tmp_path / "site", share_alike=True)
    state = _read(tmp_path / "site" / "sandbox" / "state.json")
    assert state["packs"]["rus-sa"]["state"] == "ready"
    assert "rus-sa" in [p["name"] for p in _read(tmp_path / "site" / "packs" / "index.json")["packs"]]


def test_coverage_decisions_and_attribution_are_files(release, tmp_path):
    out = tmp_path / "site"
    build_site([release], out, decisions=REGISTER)
    # the newest report beside the packs
    assert _read(out / "coverage" / "report.json")["kind"] == "placewise-coverage"
    served = sorted(p.name for p in (out / "decisions").iterdir())
    assert "index.json" in served
    assert all(n == "index.json" or n.endswith(".md") for n in served)
    assert (out / "ATTRIBUTION.md").read_text().startswith("# ")


def test_headers_carry_the_page_policy(release, tmp_path):
    out = tmp_path / "site"
    build_site([release], out)
    headers = (out / "_headers").read_text()
    assert f"Content-Security-Policy: {PAGE_CSP}" in headers
    assert "frame-ancestors 'none'" in headers
    assert "X-Content-Type-Options: nosniff" in headers
    assert "/assets/*\n  Cache-Control: public, max-age=31536000, immutable" in headers


def test_packs_on_another_host(release, tmp_path):
    out = tmp_path / "site"
    build_site([release], out, packs_url="https://packs.example.org/placewise")
    index = _read(out / "packs" / "index.json")
    assert {p["url"] for p in index["packs"] if p["name"] == "can"} == {
        "https://packs.example.org/placewise/can/"
    }
    assert "connect-src 'self' https://packs.example.org " in (out / "_headers").read_text()
    assert _read(tmp_path / "uploads.json")["packs_url"] == "https://packs.example.org/placewise/"


@pytest.mark.parametrize("url", ["packs/", "ftp://host/", "https:///x", "/packs/?a=1", "javascript:alert(1)"])
def test_a_packs_url_must_be_a_path_or_http(url):
    with pytest.raises(SiteError):
        packs_base(url)


def test_it_writes_again_only_over_its_own_folder(release, tmp_path):
    out = tmp_path / "site"
    build_site([release], out)
    build_site([release], out)  # its own: written again
    other = tmp_path / "other"
    other.mkdir()
    (other / "keep.txt").write_text("mine")
    with pytest.raises(SiteError, match="didn't write"):
        build_site([release], other)
    assert (other / "keep.txt").read_text() == "mine"


def test_the_command_line(release, tmp_path, capsys):
    assert main(["--packs", str(release), "--out", str(tmp_path / "site")]) == 0
    assert "packs" in capsys.readouterr().out
    assert main(["--packs", str(tmp_path / "nothing.pw"), "--out", str(tmp_path / "x")]) == 1
    assert "not a .pw pack" in capsys.readouterr().err


def test_a_pack_must_be_the_file_its_release_lists(release, tmp_path):
    copy = tmp_path / "release"
    shutil.copytree(release, copy)
    build_site([copy], tmp_path / "site")  # the release as published
    with (copy / "can-2026.12.pw").open("r+b") as f:
        f.seek(100)
        byte = f.read(1)
        f.seek(100)
        f.write(bytes([byte[0] ^ 0xFF]))
    with pytest.raises(SiteError, match=r"can-2026\.12\.pw isn't the file"):
        build_site([copy], tmp_path / "site")
    (copy / "can-2026.12.pw").unlink()
    (copy / "extra-2026.12.pw").write_bytes((release / "can-2026.12.pw").read_bytes())
    with pytest.raises(SiteError, match=r"extra-2026\.12\.pw isn't in"):
        build_site([copy], tmp_path / "site")
