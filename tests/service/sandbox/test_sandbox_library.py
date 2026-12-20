"""What the Sandbox fetches and when: nothing before the user agrees, then the base packs and what
the page asks for, checked against the release's index, kept for the next run, and dropped with
their release. Over a synthetic release on a local web server."""

import dataclasses
import threading
import time

import pytest
from release_kit import BASE, PACKS, Host, make_release, post, state, wait_for
from server_kit import call, running

from placewise.model import DataSettings, Settings
from placewise.service.sandbox import cache_folder, make_sandbox_server


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    return make_release(tmp_path_factory.mktemp("release") / "2026.12")


@pytest.fixture
def host(release):
    host = Host(release)
    yield host
    host.close()


@pytest.fixture
def web(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    return tmp_path / "web"


@pytest.fixture
def start(web, tmp_path):
    """start(host, **data settings): a running Sandbox over the host's release, in one cache folder."""
    runs = []

    def start(host, port=0, **data):
        data = DataSettings(index_url=getattr(host, "url", host), **data)
        settings = dataclasses.replace(Settings(), data=data)
        server = make_sandbox_server(None, settings, web=web, cache=cache_folder(tmp_path), port=port)
        run = running(server)
        runs.append(run)
        return run.__enter__()

    yield start
    for run in runs:
        run.__exit__(None, None, None)


def _cached(tmp_path, name, version="2026.12"):
    return cache_folder(tmp_path) / "packs" / f"{name}-{version}.pw"


# -- consent ------------------------------------------------------------------------------------------


def test_nothing_is_fetched_before_the_user_starts_it(start, host):
    server = start(host)
    assert call(server, "GET", "/").status == 200
    assert call(server, "GET", "/packs/index.json").json["packs"] == []
    reply = post(server, "/sandbox/packs", {"names": ["can"]})
    assert reply.status == 403 and reply.error_code == "consent_required"
    lookup = call(server, "GET", "/v1/lookup?lat=1&lon=2")  # the fallback engine fetches nothing either
    assert lookup.status == 503 and lookup.error_code == "not_ready"
    time.sleep(0.1)
    now = state(server)
    assert (now["mode"], now["started"], now["packs"]) == ("cache", False, {})
    assert host.asked == []


def test_a_sandbox_moved_off_a_taken_port_still_fetches(start, host):
    taken = start(host).server_port
    server = start(host, port=taken)
    assert server.server_port > taken
    post(server, "/sandbox/start")
    wait_for(server, *BASE)


def test_a_pack_asked_for_as_the_index_arrives_is_not_dropped(start, host, monkeypatch):
    server = start(host)
    library = server.library
    plain, page = library.want, []

    def want(names, retry=False):  # the page's request comes just before the base packs are queued
        if not page:
            page.append(threading.Thread(target=plain, args=(["usa"],)))
            page[0].start()
            time.sleep(0.2)
        plain(names, retry)

    monkeypatch.setattr(library, "want", want)
    post(server, "/sandbox/start")
    wait_for(server, *BASE, "usa")


def test_the_start_screen_says_about_how_much_until_an_index_was_read(start, host):
    server = start(host)
    before = state(server)
    assert [p["name"] for p in before["start"]] == list(BASE)
    assert sum(p["size"] for p in before["start"]) > 50e6 and not any(p["exact"] for p in before["start"])
    assert "placewise-sandbox" in before["cache"]
    post(server, "/sandbox/start")
    after = wait_for(server, *BASE)
    assert all(p["exact"] and p["cached"] and p["size"] < 1e6 for p in after["start"])


def test_starting_fetches_the_base_packs_in_order_and_the_coverage_report(start, host):
    server = start(host)
    assert call(server, "GET", "/coverage/report.json").status == 404
    assert post(server, "/sandbox/start").json["started"]
    now = wait_for(server, *BASE)
    assert host.packs_asked() == list(BASE)
    assert now["release"] == "2026.12" and now["error"] is None
    assert [p["name"] for p in call(server, "GET", "/packs/index.json").json["packs"]] == sorted(BASE)
    entry = next(p for p in call(server, "GET", "/packs/index.json").json["packs"] if p["name"] == "world")
    head = {"Range": "bytes=0-3"}
    assert call(server, "GET", f"{entry['url']}{entry['file']}", headers=head).body == b"\x89PWP"
    assert call(server, "GET", "/coverage/report.json").json["kind"] == "placewise-coverage"


def test_the_catalog_says_what_there_is(start, host):
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world-admin")
    catalog = call(server, "GET", "/sandbox/catalog").json
    packs = catalog["packs"]
    assert "sources" in catalog  # the registry's entries, without the synthetic source
    assert set(packs) == set(PACKS)
    assert packs["can-zip"]["requires"] == ["can"] and packs["can"]["covers"] == ["CA"]
    assert packs["can"]["layers"] == ["spots"] and packs["can"]["size"] > 0
    assert packs["rus-sa"]["share_alike"] and not packs["can"]["share_alike"]


# -- what the page asks for ---------------------------------------------------------------------------


def test_a_pack_comes_with_what_it_requires_and_after_the_base(start, host):
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world-admin")
    assert post(server, "/sandbox/packs", {"names": ["can-zip"]}).status == 200
    wait_for(server, "can", "can-zip")
    assert host.packs_asked() == [*BASE, "can", "can-zip"]


def test_a_pack_no_longer_wanted_is_not_fetched(start, host):
    held = host.hold["world-water-2026.12.pw"] = threading.Event()
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world")
    assert post(server, "/sandbox/packs", {"names": ["can"]}).json["packs"]["can"]["state"] == "queued"
    now = post(server, "/sandbox/packs", {"names": ["usa"]}).json
    assert "can" not in now["packs"] and now["packs"]["usa"]["state"] == "queued"
    held.set()
    wait_for(server, "usa")
    assert "can" not in host.packs_asked()


def test_packs_fetched_ahead_come_after_the_wanted_ones(start, host):
    held = host.hold["world-water-2026.12.pw"] = threading.Event()
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world")
    packs = post(server, "/sandbox/packs", {"names": ["usa"], "ahead": ["can-zip"]}).json["packs"]
    assert packs["usa"] == {"state": "queued", "size": packs["usa"]["size"]}
    assert packs["can"]["ahead"] is True and packs["can-zip"]["ahead"] is True
    held.set()
    done = wait_for(server, "usa", "can", "can-zip")
    assert host.packs_asked() == [*BASE, "usa", "can", "can-zip"]
    assert "ahead" not in done["packs"]["can"]  # ready is ready, however it came


def test_a_pack_wanted_now_is_no_longer_ahead(start, host):
    held = host.hold["world-water-2026.12.pw"] = threading.Event()
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world")
    post(server, "/sandbox/packs", {"names": [], "ahead": ["can", "usa"]})
    packs = post(server, "/sandbox/packs", {"names": ["usa"], "ahead": ["can"]}).json["packs"]
    assert "ahead" not in packs["usa"] and packs["can"]["ahead"] is True
    held.set()
    wait_for(server, "usa", "can")
    assert host.packs_asked() == [*BASE, "usa", "can"]


def test_packs_no_longer_ahead_are_not_fetched(start, host):
    held = host.hold["world-water-2026.12.pw"] = threading.Event()
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world")
    post(server, "/sandbox/packs", {"names": [], "ahead": ["can"]})
    assert "can" not in post(server, "/sandbox/packs", {"names": [], "ahead": ["usa"]}).json["packs"]
    held.set()
    wait_for(server, "usa")
    assert "can" not in host.packs_asked()


def test_unknown_and_malformed_requests_are_refused(start, host):
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world-admin")
    bodies = (
        {"names": ["nope"]}, {"names": "can"}, {"names": [1]}, {}, {"names": ["can"] * 1000},
        {"names": [], "ahead": "can"}, {"names": [], "ahead": ["nope"]},
        {"names": [], "ahead": ["can"] * 1000},
    )  # fmt: skip
    for body in bodies:
        assert post(server, "/sandbox/packs", body).status == 400


def test_share_alike_packs_need_the_opt_in(start, host):
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world-admin")
    assert state(server)["packs"]["rus-sa"] == {"state": "refused"}  # the page never asks for it
    reply = post(server, "/sandbox/packs", {"names": ["rus-sa"]})
    assert reply.status == 403 and "data.share_alike" in reply.json["error"]["message"]
    opted = start(host, share_alike=True)
    post(opted, "/sandbox/start")
    wait_for(opted, "world-admin")
    post(opted, "/sandbox/packs", {"names": ["rus-sa"]})
    wait_for(opted, "rus-sa")


def test_a_failed_pack_waits_for_a_retry(start, host):
    host.broken.add("can-2026.12.pw")
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, *BASE)
    post(server, "/sandbox/packs", {"names": ["can"]})
    assert "500" in wait_for(server, "can", want="failed")["packs"]["can"]["error"]
    host.broken.clear()
    assert post(server, "/sandbox/packs", {"names": ["can"]}).json["packs"]["can"]["state"] == "failed"
    post(server, "/sandbox/packs", {"names": ["can"], "retry": True})
    wait_for(server, "can")


def test_an_unreachable_release_says_so_and_starts_again(start, release):
    host = Host(release)
    server = start(host)
    host.broken.update(("index-v3.json", "index.json"))
    post(server, "/sandbox/start")
    deadline = time.monotonic() + 10
    while not (error := state(server)["error"]) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert "couldn't fetch the pack index" in error
    host.broken.clear()
    post(server, "/sandbox/start")
    wait_for(server, *BASE)
    host.close()


# -- checking, and the next run ------------------------------------------------------------------------


def test_other_bytes_are_never_served(start, host):
    host.spoiled.add("can-2026.12.pw")
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, *BASE)
    post(server, "/sandbox/packs", {"names": ["can"]})
    wait_for(server, "can", want="failed")
    assert call(server, "GET", "/packs/can/can-2026.12.pw").status == 404


def test_a_warm_cache_is_checked_and_not_fetched_again(start, host):
    first = start(host)
    post(first, "/sandbox/start")
    wait_for(first, *BASE)
    host.asked.clear()
    second = start(host)
    assert all(p["cached"] for p in state(second)["start"])
    post(second, "/sandbox/start")
    wait_for(second, *BASE)
    assert host.asked == ["index-v3.json"]


def test_a_damaged_pack_in_the_cache_is_fetched_again(start, host, release, tmp_path):
    first = start(host)
    post(first, "/sandbox/start")
    wait_for(first, *BASE)
    damaged = _cached(tmp_path, "world")
    body = bytearray(damaged.read_bytes())
    body[-1] ^= 1
    damaged.write_bytes(body)
    host.asked.clear()
    second = start(host)
    post(second, "/sandbox/start")
    wait_for(second, *BASE)
    assert host.packs_asked() == ["world"]
    assert damaged.read_bytes() == (release / "world-2026.12.pw").read_bytes()


def test_another_releases_packs_are_dropped(start, host, tmp_path):
    first = start(host)
    post(first, "/sandbox/start")
    wait_for(first, *BASE)
    only = {n: PACKS[n] for n in ("world-admin", "world")}
    newer = Host(make_release(tmp_path / "2027.01", "2027.01", only))
    second = start(newer)
    post(second, "/sandbox/start")
    now = wait_for(second, "world-admin", "world")
    newer.close()
    assert now["release"] == "2027.01"
    kept = {p.name for p in cache_folder(tmp_path).joinpath("packs").iterdir()}
    assert kept == {"world-admin-2027.01.pw", "world-2027.01.pw"}


def test_offline_serves_what_an_earlier_run_kept(start, host):
    offline = start(host, offline=True)
    post(offline, "/sandbox/start")
    deadline = time.monotonic() + 10
    while not (error := state(offline)["error"]) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert "offline" in error and host.asked == []
    first = start(host)
    post(first, "/sandbox/start")
    wait_for(first, *BASE)
    host.asked.clear()
    again = start(host, offline=True)
    post(again, "/sandbox/start")
    now = wait_for(again, *BASE)
    assert now["offline"] and host.asked == []
    post(again, "/sandbox/packs", {"names": ["can"]})
    wait_for(again, "can", want="failed")
    assert call(again, "GET", "/coverage/report.json").status == 200


def test_stopping_in_the_middle_of_a_download_leaves_nothing_locked(start, host, tmp_path):
    held = host.hold["world-2026.12.pw"] = threading.Event()
    server = start(host)
    post(server, "/sandbox/start")
    wait_for(server, "world", want="fetching")
    threading.Timer(0.2, held.set).start()
    server.library.close()
    assert not (cache_folder(tmp_path) / ".lock").exists()


# -- who may ask ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/sandbox/start", "/sandbox/packs"])
@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Origin": "https://evil.example"}, 403),
        ({"Origin": "null"}, 403),
        ({"Origin": ""}, 403),
        ({"Origin": "http://127.0.0.1:1"}, 403),  # another server on this machine
        ({"Sec-Fetch-Site": "cross-site"}, 403),
        ({"Sec-Fetch-Site": "same-site"}, 403),
        ({"Host": "evil.example", "Origin": "http://evil.example"}, 403),  # DNS rebinding
        ({"X-Forwarded-For": "203.0.113.9"}, 403),
        ({"Content-Type": "text/plain"}, 415),  # what a form or a no-cors fetch can send
    ],
)
def test_only_its_own_page_may_make_it_fetch(start, host, path, headers, status):
    server = start(host)
    reply = post(server, path, {"names": ["can"]}, **headers)
    assert reply.status == status
    assert "Access-Control-Allow-Origin" not in reply.headers
    assert not state(server)["started"] and host.asked == []


def test_the_two_actions_take_only_posts(start, host):
    server = start(host)
    for path in ("/sandbox/start", "/sandbox/packs"):
        reply = call(server, "GET", path)
        assert reply.status == 405 and reply.headers["Allow"] == "POST"
    assert not state(server)["started"]


# -- packs on this machine -------------------------------------------------------------------------------


def test_given_packs_need_no_consent_and_no_network(web, release, host, tmp_path):
    settings = dataclasses.replace(Settings(), data=DataSettings(index_url=host.url))
    packs = [release / "world-2026.12.pw", release / "rus-sa-2026.12.pw"]
    with running(make_sandbox_server(None, settings, web=web, packs=packs, port=0)) as server:
        now = state(server)
        assert (now["mode"], now["started"]) == ("local", True)
        assert {n: s["state"] for n, s in now["packs"].items()} == {"world": "ready", "rus-sa": "refused"}
        catalog = call(server, "GET", "/sandbox/catalog").json["packs"]
        assert catalog["world"]["covers"] == ["*"] and catalog["rus-sa"]["share_alike"]
        assert post(server, "/sandbox/start").status == 200
        assert call(server, "GET", "/packs/rus-sa/rus-sa-2026.12.pw").status == 404
    assert host.asked == []
