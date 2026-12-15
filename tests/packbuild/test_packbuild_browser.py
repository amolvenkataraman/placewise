"""Browser downloads (packbuild.browser): a lockfile entry whose `fetch` names a recipe goes through
the same archive path, sidecar and lockfile as an HTTP download; a human check or a refusal stops
it as a failed fetch. The last tests drive a real headless Chromium against a local server and are
skipped where Playwright or its browser isn't installed (the optional `browser` group)."""

import http.server
import json
import threading
import types
import typing

import pytest

from packbuild import archive, browser, sources_cli
from packbuild import sources as registry_module

URL = "https://example.org/files/boundaries.zip"


def _entry(url=URL, recipe="fake", **args):
    return {
        "source": "alpha", "download": "raw", "file": "raw/boundaries.zip", "kind": "file", "url": url,
        "sha256": None, "size": None, "retrieved": None, "licence": "CC-BY-4.0", "archived": False,
        "fetch": {"method": "browser", "recipe": recipe, **args},
    }  # fmt: skip


class _FakeSession:
    def __init__(self, timeout=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """A recipe "fake" that writes bytes, or raises what `fake.error` holds; no browser."""
    state = types.SimpleNamespace(error=None, calls=[])

    def download(session, url, dest, **args):
        state.calls.append((url, args))
        if state.error:
            raise state.error
        dest.write_bytes(b"zip bytes")

    module = types.SimpleNamespace(download=download)
    monkeypatch.setattr(browser, "recipe_module", lambda name: module)
    monkeypatch.setattr(browser, "Session", _FakeSession)
    monkeypatch.setenv(archive.ENV_ARCHIVE, str(tmp_path / "raw"))
    monkeypatch.setattr(registry_module, "SOURCES", {})
    return state


def test_a_browser_download_is_archived_and_locked_like_any_other(tmp_path, fake):
    root = tmp_path / "raw"
    ((entry, status, _),) = sources_cli.fetch_all([_entry(page="https://example.org/")], root)
    assert status == sources_cli.NEW
    assert fake.calls == [(URL, {"page": "https://example.org/"})]
    (stored,) = [p for p in root.rglob("boundaries.zip")]
    meta = json.loads(archive.sidecar(stored).read_text())
    assert stored.read_bytes() == b"zip bytes" and not (stored.stat().st_mode & 0o222)
    assert meta["sha256"] == archive.digest(stored)[0] and meta["url"] == URL and "manual" not in meta
    assert meta["fetch"] == {"method": "browser", "recipe": "fake", "page": "https://example.org/"}
    locked, _ = sources_cli.lock([entry], root, registry={})
    (row,) = locked
    assert row["archived"] and row["sha256"] == meta["sha256"] and row["fetch"]["recipe"] == "fake"
    # fetched again: the archived copy has the locked hash
    ((_, status, _),) = sources_cli.fetch_all(locked, root)
    assert status == sources_cli.OK


@pytest.mark.parametrize(
    "error", [browser.HumanChallengeError("verify you are human"), browser.RefusedError("HTTP 403")]
)
def test_a_human_check_or_a_refusal_fails_and_leaves_nothing(tmp_path, fake, error):
    fake.error = error
    ((_, status, detail),) = sources_cli.fetch_all([_entry()], tmp_path / "raw")
    assert status == sources_cli.FAILED and str(error) in detail
    assert not [p for p in (tmp_path / "raw").rglob("*") if p.is_file()]


def test_a_manual_copy_keeps_the_recipe_it_will_be_fetched_with_again(tmp_path):
    prev = _entry(recipe="statcan")
    meta = {"url": URL, "sha256": "x", "size": 1, "file": "raw/boundaries.zip", "download": "raw",
            "manual": True}  # fmt: skip
    entry = sources_cli._entry("alpha", "2026-12-15", meta, {}, prev)
    assert entry["manual"] and entry["fetch"] == {"method": "browser", "recipe": "statcan"}


def test_every_recipe_is_a_module_with_a_download():
    for name in browser.RECIPES:
        assert callable(browser.recipe_module(name).download)
    with pytest.raises(ValueError, match="no browser recipe"):
        browser.recipe_module("nope")


# --- a real headless Chromium against a local server ---


def _chromium():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
    except Exception:
        return False
    return True


needs_chromium = pytest.mark.skipif(not _chromium(), reason=f"no Playwright Chromium ({browser.INSTALL})")


class _Handler(http.server.BaseHTTPRequestHandler):
    seen: typing.ClassVar[list] = []

    def do_GET(self):
        self.seen.append((self.path, self.headers.get("User-Agent"), self.headers.get("Referer")))
        if self.path == "/":
            links = (
                b'<a id="f" href="/files/data.zip">zip</a>'
                b' <a id="tab" href="/files/data.zip" target="_blank">zip</a>'
                b' <a id="gone" href="/files/gone.zip" target="_blank">gone</a>'
            )
            body, kind, extra = links, "text/html", {}
        elif self.path == "/files/data.zip":
            body, kind = b"PK zip bytes", "application/zip"
            extra = {"Content-Disposition": 'attachment; filename="data.zip"'}
        else:
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Handler.seen = []
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@needs_chromium
def test_a_real_browser_downloads_from_the_page_politely(tmp_path, site):
    with browser.Session(timeout=20, delay=0.2) as session:
        session.visit(site + "/")
        got = session.download(site + "/files/data.zip", tmp_path / "data.zip", link="#f")
        assert got.read_bytes() == b"PK zip bytes"
        with pytest.raises(browser.RefusedError, match="403"):
            session.download(site + "/files/gone.zip", tmp_path / "gone.zip")
        # links that open a new tab (data.gov.tw's): the download, or the refusal, is seen there
        session.visit(site + "/")  # back from the error page
        got = session.download(site + "/files/data.zip", tmp_path / "tab.zip", link="#tab")
        assert got.read_bytes() == b"PK zip bytes"
        with pytest.raises(browser.RefusedError, match="403"):
            session.download(site + "/files/gone.zip", tmp_path / "gone.zip", link="#gone")
    agents = {ua for _, ua, _ in _Handler.seen}
    assert all(ua.endswith(" placewise-build") and "Chrome" in ua for ua in agents)
    assert ("/files/data.zip", next(iter(agents)), site + "/") in _Handler.seen  # sent from its page


@needs_chromium
@pytest.mark.parametrize("recipe", ["datagovin", "tgos"])
def test_page_recipes_follow_the_page_s_own_link(tmp_path, site, recipe):
    module = browser.recipe_module(recipe)
    with browser.Session(timeout=20, delay=0.2) as session:
        got = module.download(session, site + "/files/data.zip", tmp_path / "data.zip", page=site + "/")
        assert got.read_bytes() == b"PK zip bytes"
        with pytest.raises(browser.RefusedError, match="403"):  # data.gov.in's answer from Canada
            module.download(session, site + "/files/gone.zip", tmp_path / "gone.zip", page=site + "/")
        with pytest.raises(browser.RefusedError, match="403"):
            module.download(session, site + "/files/data.zip", tmp_path / "x.zip", page=site + "/denied")
    # the page's relative link was clicked: the file was asked for with the page as referrer
    assert any(p == "/files/data.zip" and ref == site + "/" for p, _, ref in _Handler.seen)
