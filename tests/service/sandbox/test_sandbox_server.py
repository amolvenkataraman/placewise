"""The Sandbox server over real sockets: loopback-only binding, the built web app, pack files with
HTTP Range, the pack index, path safety, and the /v1 API it keeps as the fallback engine."""

import errno
import re
import socket
import sys
from pathlib import Path

import numpy as np
import pytest
from server_kit import CN_TOWER, call, running

from packbuild.pack3.convert import convert
from placewise import _core
from placewise.constants import server as const
from placewise.packs import LayerData, write_pack
from placewise.service.sandbox import (
    SandboxError,
    SandboxServer,
    byte_range,
    check_loopback,
    make_sandbox_server,
)
from placewise.service.server.validation import ApiError

CREATED = "2026-11-17T00:00:00Z"


@pytest.fixture
def web(tmp_path):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    (web / "assets" / "app.js").write_text("console.log('sandbox')")
    (web / ".secret").write_text("hidden")
    (tmp_path / "outside.txt").write_text("not served")
    return web


def _spots():
    return LayerData(
        name="spots",
        kind="point",
        columns={"id": ["t:spots:0"], "name": ["Spot"]},
        sources=("synthetic",),
        lat=np.array([1.0]),
        lon=np.array([2.0]),
    )


@pytest.fixture
def pack(tmp_path):
    return write_pack(tmp_path / "packs", "test", "2026.11", [_spots()], created=CREATED)


@pytest.fixture
def sandbox(fake, web, pack):
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[pack], port=0)
    with running(server):
        yield server


# -- binding ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "[::1]"])
def test_loopback_addresses_are_accepted(host):
    assert check_loopback(host) == host.strip("[]")


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "", "192.0.2.10", "10.0.0.1", "localhost", "example.org"])
def test_every_other_bind_address_is_refused(host):
    with pytest.raises(SandboxError, match="loopback"):
        check_loopback(host)


def test_the_server_refuses_to_bind_off_loopback(fake, web, pack):
    with pytest.raises(SandboxError):
        make_sandbox_server(fake, fake.settings, web=web, packs=[pack], host="0.0.0.0", port=0)


def test_it_listens_on_loopback(sandbox):
    assert sandbox.server_address[0] == "127.0.0.1"
    assert sandbox.url.startswith("http://127.0.0.1:")


@pytest.fixture
def make(fake, web, pack):
    """Bound servers on the ports asked for, closed after the test."""
    made = []

    def make(port):
        made.append(make_sandbox_server(fake, fake.settings, web=web, packs=[pack], port=port))
        return made[-1]

    yield make
    for server in made:
        server.server_close()


def test_a_taken_port_gives_the_next_free_one(make):
    first = make(0)
    port = first.server_port
    second, third = make(port), make(port)
    assert port < second.server_port < third.server_port
    assert second.url.endswith(f":{second.server_port}")
    with running(second):
        assert call(second, "GET", "/").status == 200


def test_no_free_port_is_an_error(make, monkeypatch):
    taken = make(0).server_port
    monkeypatch.setattr(const, "SANDBOX_PORT_TRIES", 1)
    with pytest.raises(SandboxError, match="no free port"):
        make(taken)


def test_other_bind_errors_are_not_retried(make, monkeypatch):
    def bind(self):
        tried.append(self.server_address[1])
        raise OSError(errno.EADDRNOTAVAIL, "not here")

    tried = []
    monkeypatch.setattr(SandboxServer, "server_bind", bind)
    with pytest.raises(OSError, match="not here"):
        make(8771)
    assert tried == [8771]


def test_windows_codes_for_a_taken_port_move_on(make, monkeypatch):
    """There a port held exclusively is WSAEACCES, and a listening one WSAEADDRINUSE."""
    bind = SandboxServer.server_bind
    codes = [10013, 10048]

    def taken(self):
        if codes:
            raise OSError(codes.pop(), "taken")
        bind(self)

    monkeypatch.setattr(SandboxServer, "server_bind", taken)
    assert make(20000).server_port >= 20002


def test_windows_binds_its_port_exclusively(make, monkeypatch):
    """SO_REUSEADDR there would let two Sandboxes share a port: the fallback would never happen."""
    assert SandboxServer.allow_reuse_address is (sys.platform != "win32")
    if sys.platform == "win32":
        return
    asked = []

    class Socket(socket.socket):
        def setsockopt(self, *option):
            asked.append(option)

    monkeypatch.setattr(const, "WINDOWS", True)
    monkeypatch.setattr(socket, "SO_EXCLUSIVEADDRUSE", -5, raising=False)
    monkeypatch.setattr(socket, "socket", Socket)
    make(0)
    assert (socket.SOL_SOCKET, -5, 1) in asked


def test_an_unbuilt_web_app_is_an_error(fake, tmp_path, pack):
    with pytest.raises(SandboxError, match="isn't built"):
        make_sandbox_server(fake, fake.settings, web=tmp_path / "nothing", packs=[pack], port=0)


# -- the web app --------------------------------------------------------------------------------------


def test_the_page_and_its_assets(sandbox):
    page = call(sandbox, "GET", "/")
    assert page.status == 200 and b"Sandbox" in page.body
    assert page.headers["Content-Type"].startswith("text/html")
    assert "worker-src 'self' blob:" in page.headers["Content-Security-Policy"]
    script = call(sandbox, "GET", "/assets/app.js")
    assert script.status == 200 and script.headers["Content-Type"] == "text/javascript"


@pytest.mark.parametrize(
    "path", ["/missing.js", "/.secret", "/../outside.txt", "/assets/../../outside.txt", "/%2e%2e/outside.txt"]
)
def test_nothing_outside_the_mounts(sandbox, path):
    assert call(sandbox, "GET", path).status == 404


def test_a_symlink_out_of_a_mount_is_not_followed(sandbox, web, tmp_path):
    (web / "link.txt").symlink_to(tmp_path / "outside.txt")
    assert call(sandbox, "GET", "/link.txt").status == 404


def test_only_get_and_head_for_files(sandbox):
    reply = call(sandbox, "POST", "/index.html", body=b"x")
    assert reply.status == 405 and reply.headers["Allow"] == "GET, HEAD"


def test_requests_must_be_addressed_to_localhost(sandbox):
    # the API's DNS-rebinding guard covers the files too
    assert call(sandbox, "GET", "/", headers={"Host": "evil.example"}).status == 403
    assert call(sandbox, "GET", "/packs/index.json", headers={"Host": "evil.example"}).status == 403


# -- packs, with Range ----------------------------------------------------------------------------------


def test_the_pack_index(sandbox):
    index = call(sandbox, "GET", "/packs/index.json").json
    expected = {"name": "test", "version": "2026.11", "url": "/packs/test/", "layers": ["spots"],
                "sources": ["synthetic"], "layer_sources": {"spots": ["synthetic"]}}  # fmt: skip
    assert index["packs"] == [expected]
    # the sources' registry entries, for the inspector's licences: the packs' (none registered
    # here) and the names tables'
    assert "synthetic" not in index["sources"]
    cldr = index["sources"]["cldr"]
    assert cldr["licence"] and cldr["licence_name"] and cldr["name"] and cldr["url"]
    assert index["country_names"] == []  # no world pack: the wasm engine's labels use the layer's names


def test_share_alike_packs_are_served_only_with_the_opt_in(fake, web, pack):
    from placewise.service.sandbox.mounts import pack_mounts

    sa = write_pack(pack.parent, "rus-sa", "2026.11", [_spots()], created=CREATED)
    assert sorted(pack_mounts([pack, sa])) == ["test"]
    assert sorted(pack_mounts([pack, sa], share_alike=True)) == ["rus-sa", "test"]


def test_source_info_names_share_alike_licences():
    from placewise.service.sandbox.mounts import source_info

    osm = source_info({"openstreetmap", "not-a-source"})
    assert list(osm) == ["openstreetmap"]
    assert osm["openstreetmap"]["licence"] == "ODbL-1.0" and osm["openstreetmap"]["family"] == "share-alike"


def test_a_schema_3_pack_is_one_file_with_what_opening_it_needs(fake, web, pack):
    pw = pack.parent / "test-2026.11.pw"
    convert(pack, pw, threads=1)
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[pw], port=0)
    with running(server):
        entry = call(server, "GET", "/packs/index.json").json["packs"][0]
        head = _core.Pack(str(pw)).head_bytes
        assert entry == {"name": "test", "version": "2026.11", "url": "/packs/test/", "layers": ["spots"],
                         "file": pw.name, "size": pw.stat().st_size, "head_bytes": head,
                         "sources": ["synthetic"], "layer_sources": {"spots": ["synthetic"]}}  # fmt: skip
        reply = call(server, "GET", f"/packs/test/{pw.name}", headers={"Range": f"bytes=0-{head - 1}"})
        assert reply.status == 206 and reply.body == pw.read_bytes()[:head]
        assert call(server, "GET", "/packs/test/pack.json").status == 404
        assert call(server, "GET", "/packs/test/other.pw").status == 404


def test_the_page_may_compile_webassembly(sandbox):
    csp = call(sandbox, "GET", "/").headers["Content-Security-Policy"]
    assert "script-src 'self' 'wasm-unsafe-eval';" in csp
    assert "unsafe-eval'" not in csp.replace("wasm-unsafe-eval", "")  # no JavaScript eval


def test_the_page_may_reach_the_imagery_hosts_and_no_others(sandbox):
    csp = dict(
        part.strip().split(" ", 1)
        for part in call(sandbox, "GET", "/").headers["Content-Security-Policy"].split(";")
    )
    hosts = {f"https://{h}" for h in const.SANDBOX_IMAGERY_HOSTS}
    for directive in ("connect-src", "img-src"):
        allowed = set(csp[directive].split())
        assert hosts <= allowed
        assert not {
            a for a in allowed - hosts if a.startswith(("http", "*")) or "*" in a
        }  # no other site, no wildcard


def test_the_imagery_hosts_are_the_maps_own():
    """The hosts the page may reach are those of the map's imagery sources (web/map/src/imagery.ts)."""
    source = (Path(__file__).parents[3] / "web/map/src/imagery.ts").read_text(encoding="utf-8")
    assert set(re.findall(r'tiles:\s*"https://([a-z0-9.-]+)/', source)) == set(const.SANDBOX_IMAGERY_HOSTS)


def test_a_whole_pack_file(sandbox, pack):
    body = (pack / "pack.json").read_bytes()
    reply = call(sandbox, "GET", "/packs/test/pack.json")
    assert reply.status == 200 and reply.body == body
    assert reply.headers["Accept-Ranges"] == "bytes"
    assert int(reply.headers["Content-Length"]) == len(body)


@pytest.mark.parametrize(
    ("spec", "start", "stop"),
    [("bytes=0-9", 0, 10), ("bytes=5-", 5, None), ("bytes=-7", -7, None), ("bytes=3-3", 3, 4)],
)
def test_a_range_of_a_pack_file(sandbox, pack, spec, start, stop):
    body = (pack / "pack.json").read_bytes()
    reply = call(sandbox, "GET", "/packs/test/pack.json", headers={"Range": spec})
    want = body[start:stop]
    assert reply.status == 206 and reply.body == want
    first = len(body) + start if start < 0 else start
    assert reply.headers["Content-Range"] == f"bytes {first}-{first + len(want) - 1}/{len(body)}"


def test_a_range_past_the_end_is_416(sandbox, pack):
    size = (pack / "pack.json").stat().st_size
    reply = call(sandbox, "GET", "/packs/test/pack.json", headers={"Range": f"bytes={size}-"})
    assert reply.status == 416 and reply.headers["Content-Range"] == f"bytes */{size}"


def test_a_stale_if_range_gets_the_whole_file(sandbox):
    current = call(sandbox, "HEAD", "/packs/test/pack.json")
    assert current.body == b""
    fresh = {"Range": "bytes=0-1", "If-Range": current.headers["ETag"]}
    assert call(sandbox, "GET", "/packs/test/pack.json", headers=fresh).status == 206
    stale = {"Range": "bytes=0-1", "If-Range": '"old"'}
    assert call(sandbox, "GET", "/packs/test/pack.json", headers=stale).status == 200


def test_an_unknown_pack_is_404(sandbox):
    assert call(sandbox, "GET", "/packs/nope/pack.json").status == 404


def test_byte_range_parsing():
    assert byte_range(None, 100) is None
    assert byte_range("bytes=0-99", 100) == (0, 100)
    assert byte_range("bytes=50-500", 100) == (50, 100)  # clamped to the file
    assert byte_range("bytes=-500", 100) == (0, 100)
    for ignored in ("items=0-1", "bytes=0-1,5-6", "bytes=x-1", "bytes=5-2", "bytes=-", "bytes=1-2-3"):
        assert byte_range(ignored, 100) is None
    for unsatisfiable in ("bytes=100-", "bytes=-0"):
        with pytest.raises(ApiError) as caught:
            byte_range(unsatisfiable, 100)
        assert caught.value.status == 416


# -- the fallback engine (/v1) ----------------------------------------------------------------------------


def test_the_api_answers_under_v1(sandbox):
    lat, lon = CN_TOWER
    reply = call(sandbox, "GET", f"/v1/lookup?lat={lat}&lon={lon}")
    assert reply.status == 200 and "country" in reply.json
    assert call(sandbox, "GET", "/v1/nope").status == 404


def test_a_pack_folder_is_as_big_as_its_files(sandbox, pack):
    """A schema-2 pack is a folder: its size is what its files take, not none (Data > Packs added
    the missing sizes up to "1 KB of packs")."""
    files = sum(f.stat().st_size for f in pack.rglob("*") if f.is_file())
    assert call(sandbox, "GET", "/sandbox/catalog").json["packs"]["test"]["size"] == files > 0
