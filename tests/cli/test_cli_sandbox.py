"""`placewise sandbox` through main(argv): loopback-only binding, a missing web build, asking before it
fetches, and the server it starts serving the web app and the packs (with Range) from the options
given."""

import http.client
import json
import tempfile
import threading

import numpy as np
import pytest

from placewise.cli import main
from placewise.cli.main import _build_parser
from placewise.constants import server as server_const
from placewise.packs import LayerData, write_pack
from placewise.service import server as server_pkg
from placewise.store import net


@pytest.fixture
def web(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    return web


@pytest.fixture
def packs(tmp_path):
    spots = LayerData(
        name="spots",
        kind="point",
        columns={"id": ["t:spots:0"], "name": ["Spot"]},
        sources=("synthetic",),
        lat=np.array([1.0]),
        lon=np.array([2.0]),
    )
    write_pack(tmp_path / "packs", "test", "2026.11", [spots], created="2026-11-17T00:00:00Z")
    return tmp_path / "packs"


@pytest.fixture
def started(monkeypatch):
    """Run the server main() starts in a thread instead of blocking; yields a list it lands in."""
    servers = []

    def run(server, **_):
        servers.append(server)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    monkeypatch.setattr(server_pkg, "run", run)
    yield servers
    for server in servers:
        server.shutdown()
        server.server_close()


def _get(server, path, headers=None):
    conn = http.client.HTTPConnection(*server.server_address[:2], timeout=5)
    try:
        conn.request("GET", path, headers=headers or {})
        reply = conn.getresponse()
        return reply.status, dict(reply.headers), reply.read()
    finally:
        conn.close()


def test_defaults():
    args = _build_parser().parse_args(["sandbox"])
    assert (args.host, args.port, args.web_dir, args.decisions, args.coverage, args.open, args.packs) == (
        "127.0.0.1",
        server_const.SANDBOX_PORT,
        None,
        None,
        None,
        False,
        None,
    )


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.0.2.10", "localhost"])
def test_other_bind_addresses_are_refused(capsys, started, host):
    assert main(["sandbox", "--host", host, "--port", "0"]) == 1
    assert "only listens on loopback" in capsys.readouterr().err
    assert not started


def test_an_unbuilt_sandbox_says_how_to_build_it(capsys, started, tmp_path, packs):
    code = main(["sandbox", "--port", "0", "--web-dir", str(tmp_path / "none"), "--packs", str(packs)])
    assert code == 1 and "pnpm build" in capsys.readouterr().err
    assert not started


def test_by_default_it_asks_in_the_page_before_fetching(capsys, started, web, tmp_path, monkeypatch):
    """It used to download the world pack before serving."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(net, "_open", lambda url: pytest.fail(f"fetched {url}"))
    assert main(["sandbox", "--port", "0", "--web-dir", str(web)]) == 0
    out = capsys.readouterr().out
    assert "packs are kept in" in out and str(tmp_path) in out
    assert "Nothing is downloaded until you press start" in out
    now = json.loads(_get(started[0], "/sandbox/state")[2])
    assert (now["mode"], now["started"], now["packs"]) == ("cache", False, {})


def test_the_configured_release_and_offline_reach_the_library(started, web, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    argv = ["sandbox", "--port", "0", "--web-dir", str(web), "--index-url", "file:///release", "--offline"]
    assert main(argv) == 0
    library = started[0].library
    assert library.store.index_url == "file:///release" and library.settings.locked


def test_a_data_dir_serves_what_is_installed_there(capsys, started, web, packs, tmp_path):
    argv = ["sandbox", "--port", "0", "--web-dir", str(web), "--data-dir"]
    assert main([*argv, str(packs.parent)]) == 0  # its packs/ folder
    assert json.loads(_get(started[0], "/sandbox/state")[2])["mode"] == "local"
    assert main([*argv, str(tmp_path / "empty")]) == 1
    assert "no packs installed" in capsys.readouterr().err


def test_it_serves_the_web_app_and_range_reads_the_packs(capsys, started, web, packs):
    assert main(["sandbox", "--port", "0", "--web-dir", str(web), "--packs", str(packs)]) == 0
    (server,) = started
    assert server.server_address[0] == "127.0.0.1"
    assert server.url in capsys.readouterr().out
    assert _get(server, "/")[0] == 200
    body = (packs / "test-2026.11" / "pack.json").read_bytes()
    status, headers, got = _get(server, "/packs/test/pack.json", {"Range": "bytes=2-11"})
    assert (status, got) == (206, body[2:12])
    assert headers["Content-Range"] == f"bytes 2-11/{len(body)}"


def test_a_taken_port_moves_to_the_next_free_one(capsys, started, web, packs):
    argv = ["sandbox", "--web-dir", str(web), "--packs", str(packs), "--port"]
    assert main([*argv, "0"]) == 0
    taken = started[0].server_port
    capsys.readouterr()
    assert main([*argv, str(taken)]) == 0
    out = capsys.readouterr().out
    assert started[1].server_port > taken
    assert f"placewise sandbox: {started[1].url}/" in out and f"port {taken} is taken" in out


def test_ipv6_loopback(started, web, packs):
    code = main(["sandbox", "--host", "::1", "--port", "0", "--web-dir", str(web), "--packs", str(packs)])
    if code == 1 and not started:
        pytest.skip("no IPv6 loopback here")
    assert code == 0 and started[0].server_address[0] == "::1"
    assert _get(started[0], "/")[0] == 200


@pytest.fixture
def register(tmp_path):
    folder = tmp_path / "decisions"
    folder.mkdir()
    (folder / "index.json").write_text('{"schema_version": 1, "decisions": []}')
    (folder / "0001-x.md").write_text("# 0001")
    return folder


def test_it_serves_the_decision_register(capsys, started, web, packs, register, monkeypatch):
    monkeypatch.delenv("PLACEWISE_DECISIONS", raising=False)
    argv = ["sandbox", "--port", "0", "--web-dir", str(web), "--packs", str(packs)]
    argv += ["--decisions", str(register)]
    assert main(argv) == 0
    assert f"decisions: {register}" in capsys.readouterr().out
    assert _get(started[0], "/decisions/0001-x.md")[2] == b"# 0001"


def test_the_register_from_the_environment(started, web, packs, register, monkeypatch):
    monkeypatch.setenv("PLACEWISE_DECISIONS", str(register))
    assert main(["sandbox", "--port", "0", "--web-dir", str(web), "--packs", str(packs)]) == 0
    assert _get(started[0], "/decisions/index.json")[0] == 200


def test_a_folder_that_is_no_register_is_refused(capsys, started, web, packs, tmp_path):
    argv = ["sandbox", "--port", "0", "--web-dir", str(web), "--packs", str(packs)]
    argv += ["--decisions", str(tmp_path)]
    assert main(argv) == 1
    assert "no decision register" in capsys.readouterr().err
    assert not started


def test_it_serves_the_coverage_report(capsys, started, web, packs, tmp_path, monkeypatch):
    monkeypatch.delenv("PLACEWISE_COVERAGE", raising=False)
    report = tmp_path / "coverage-2026.12.json"
    report.write_text('{"kind": "placewise-coverage"}')
    argv = ["sandbox", "--port", "0", "--web-dir", str(web), "--packs", str(packs), "--coverage", str(report)]
    assert main(argv) == 0
    assert f"coverage: {report}" in capsys.readouterr().out
    assert _get(started[0], "/coverage/report.json")[2] == report.read_bytes()


def test_a_missing_coverage_report_is_refused(capsys, started, web, packs, tmp_path):
    argv = ["sandbox", "--port", "0", "--web-dir", str(web), "--packs", str(packs)]
    argv += ["--coverage", str(tmp_path / "none.json")]
    assert main(argv) == 1
    assert "no coverage report" in capsys.readouterr().err
    assert not started
