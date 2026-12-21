"""Packs the Sandbox fetched can be removed again (the Data tab's "Remove fetched packs"), so a cold
start can be measured as often as a warm one: the files leave the cache and the mounts, and the
next time the page asks for them they are downloaded again. The base packs the map is drawn from
stay. Over a synthetic release on a local web server."""

import dataclasses
import threading

import pytest
from release_kit import BASE, Host, make_release, post, state, wait_for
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
def server(host, tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    settings = dataclasses.replace(Settings(), data=DataSettings(index_url=host.url))
    made = make_sandbox_server(None, settings, web=tmp_path / "web", cache=cache_folder(tmp_path), port=0)
    with running(made) as server:
        yield server


def _file(tmp_path, name):
    return cache_folder(tmp_path) / "packs" / f"{name}-2026.12.pw"


def test_removed_packs_leave_the_cache_and_are_fetched_again_when_asked(server, host, tmp_path):
    post(server, "/sandbox/start")
    wait_for(server, *BASE)
    post(server, "/sandbox/packs", {"names": ["can-zip", "usa"]})
    wait_for(server, "can", "can-zip", "usa")
    assert call(server, "GET", "/packs/can/can-2026.12.pw").status == 200

    reply = post(server, "/sandbox/forget", {"names": ["can", "can-zip", "usa"]})

    assert reply.status == 200
    assert not {"can", "can-zip", "usa"} & reply.json["packs"].keys()  # absent again
    assert not any(_file(tmp_path, n).exists() for n in ("can", "can-zip", "usa"))
    assert call(server, "GET", "/packs/can/can-2026.12.pw").status == 404
    assert [p["name"] for p in call(server, "GET", "/packs/index.json").json["packs"]] == sorted(BASE)
    post(server, "/sandbox/packs", {"names": ["usa"]})
    wait_for(server, "usa")
    assert host.packs_asked().count("usa") == 2  # a cold fetch, not the old file


def test_the_base_packs_stay(server):
    post(server, "/sandbox/start")
    wait_for(server, *BASE)
    reply = post(server, "/sandbox/forget", {"names": ["world"]})
    assert reply.status == 400 and "base" in reply.json["error"]["message"]
    assert state(server)["packs"]["world"]["state"] == "ready"


def test_a_queued_pack_is_no_longer_fetched(server, host):
    held = host.hold["world-water-2026.12.pw"] = threading.Event()
    post(server, "/sandbox/start")
    wait_for(server, "world")
    assert post(server, "/sandbox/packs", {"names": ["usa"]}).json["packs"]["usa"]["state"] == "queued"
    assert "usa" not in post(server, "/sandbox/forget", {"names": ["usa"]}).json["packs"]
    held.set()
    wait_for(server, "world-water")
    assert "usa" not in host.packs_asked()


def test_unknown_and_malformed_requests_are_refused(server):
    post(server, "/sandbox/start")
    wait_for(server, *BASE)
    for body in ({"names": ["nope"]}, {"names": "can"}, {}, {"names": ["can"] * 1000}):
        assert post(server, "/sandbox/forget", body).status == 400


def test_only_its_own_page_may_remove_packs(server):
    post(server, "/sandbox/start")
    wait_for(server, *BASE)
    post(server, "/sandbox/packs", {"names": ["usa"]})
    wait_for(server, "usa")
    assert post(server, "/sandbox/forget", {"names": ["usa"]}, Origin="https://evil.example").status == 403
    assert call(server, "GET", "/sandbox/forget").status == 405
    assert state(server)["packs"]["usa"]["state"] == "ready"


def test_packs_on_this_machine_are_never_removed(release, host, tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<!doctype html>")
    settings = dataclasses.replace(Settings(), data=DataSettings(index_url=host.url))
    packs = [release / "world-2026.12.pw", release / "usa-2026.12.pw"]
    with running(make_sandbox_server(None, settings, web=tmp_path / "web", packs=packs, port=0)) as server:
        reply = post(server, "/sandbox/forget", {"names": ["usa"]})
        assert reply.status == 409 and reply.error_code == "not_cached"
    assert (release / "usa-2026.12.pw").is_file()
