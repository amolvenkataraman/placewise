"""The Sandbox's decision register (/decisions/, read-only, only index.json and markdown directly in
the folder; the records' text comes in index.json) and its interim map geometry (/interim/geojson/,
GeoJSON made from the served packs)."""

import gzip
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from server_kit import call, running

from placewise.model import Feature, Outline
from placewise.packs import LayerData, write_pack
from placewise.service.sandbox import check_decisions, default_decisions, make_sandbox_server
from placewise.service.sandbox.interim import INTERIM_LAYERS

FIXTURE = Path(__file__).resolve().parent / "decisions"
CREATED = "2026-11-17T00:00:00Z"


@pytest.fixture
def register(tmp_path):
    """A copy of the fixture register, with things beside it that must never be served."""
    folder = tmp_path / "data" / "decisions"
    shutil.copytree(FIXTURE, folder)
    (folder / "sub").mkdir()
    (folder / "sub" / "0099-nested.md").write_text("nested")
    (folder / ".hidden.md").write_text("hidden")
    (folder / "notes.txt").write_text("not markdown")
    (tmp_path / "data" / "secret.md").write_text("outside the register")
    (folder / "link.md").symlink_to(tmp_path / "data" / "secret.md")
    return folder


@pytest.fixture
def web(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>Sandbox</title>")
    return web


def _square(lat, lon, half):
    south, north, west, east = lat - half, lat + half, lon - half, lon + half
    ring = np.array([[south, west], [south, east], [north, east], [north, west]])
    return Feature(outlines=(Outline((ring,)),), properties={})


@pytest.fixture
def world(tmp_path):
    """A pack with countries and a disputed area, each one square, and a point layer."""
    countries = LayerData(
        name="countries",
        kind="polygon",
        columns={"id": ["iso:UA"], "name": ["Ukraine"], "adm0_a3": ["UKR"], "adm0_a3_ru": ["UKR"]},
        sources=("synthetic",),
        features=[_square(49.0, 32.0, 3.0)],
    )
    worldviews = LayerData(
        name="worldviews",
        kind="polygon",
        columns={"id": ["area:Crimea"], "name": ["Crimea"], "adm0_a3": ["RUS"], "adm0_a3_ua": ["UKR"]},
        sources=("synthetic",),
        features=[_square(45.2, 34.2, 1.0)],
    )
    spots = LayerData(
        name="spots",
        kind="point",
        columns={"id": ["t:spots:0"], "name": ["Spot"]},
        sources=("synthetic",),
        lat=np.array([1.0]),
        lon=np.array([2.0]),
    )
    return write_pack(tmp_path / "packs", "world", "2026.11", [countries, worldviews, spots], created=CREATED)


@pytest.fixture
def sandbox(fake, web, world, register):
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[world], decisions=register, port=0)
    with running(server):
        yield server


# -- the register ---------------------------------------------------------------------------------------


def test_the_index_and_markdown_are_served(sandbox, register):
    index = call(sandbox, "GET", "/decisions/index.json")
    assert index.status == 200 and index.headers["Content-Type"] == "application/json"
    doc = index.json
    assert doc["schema_version"] == 2 and [d["id"] for d in doc["decisions"]] == ["0001", "0014"]
    assert doc["view_codes"]["GB"]["name"] == "United Kingdom"
    assert doc["decisions"][1]["markdown"].startswith("# 0014: ")  # the entry's text is in the index
    page = call(sandbox, "GET", "/decisions/INDEX.md")
    assert page.status == 200 and page.body == (register / "INDEX.md").read_bytes()
    assert call(sandbox, "GET", "/decisions/0014-crimea.pkl").status == 404  # records are not served


@pytest.mark.parametrize(
    "path",
    [
        "/decisions/",
        "/decisions/sub/0099-nested.md",
        "/decisions/.hidden.md",
        "/decisions/notes.txt",
        "/decisions/../secret.md",
        "/decisions/%2e%2e/secret.md",
        "/decisions/..%2fsecret.md",
        "/decisions/link.md",  # a symlink out of the register
        "/decisions/missing.md",
    ],
)
def test_nothing_else_is_served(sandbox, path):
    assert call(sandbox, "GET", path).status == 404


def test_the_register_is_read_only(sandbox):
    for method in ("POST", "PUT", "DELETE"):
        reply = call(sandbox, method, "/decisions/INDEX.md", body=b"status: approved")
        assert reply.status == 405 and reply.headers["Allow"] == "GET, HEAD"


def test_the_register_is_for_localhost_only(sandbox):
    assert call(sandbox, "GET", "/decisions/index.json", headers={"Host": "evil.example"}).status == 403


def test_without_a_register_there_is_nothing_under_decisions(fake, web, world):
    server = make_sandbox_server(fake, fake.settings, web=web, packs=[world], port=0)
    with running(server):
        assert call(server, "GET", "/decisions/index.json").status == 404


def test_the_default_register(tmp_path):
    assert default_decisions({"PLACEWISE_DECISIONS": "/some/where"}) == Path("/some/where")
    checkout = tmp_path / "placewise"
    checkout.mkdir()
    assert default_decisions({}, checkout=checkout) is None  # not a checkout
    (checkout / "pyproject.toml").write_text("")
    assert default_decisions({}, checkout=checkout) is None  # no placewise-data beside it
    shutil.copytree(FIXTURE, tmp_path / "placewise-data" / "decisions")
    assert default_decisions({}, checkout=checkout) == tmp_path / "placewise-data" / "decisions"


def test_a_folder_without_an_index_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no decision register"):
        check_decisions(tmp_path)
    assert check_decisions(FIXTURE) == FIXTURE


# -- interim geometry -------------------------------------------------------------------------------------


def test_the_interim_layers_the_packs_hold(sandbox):
    assert call(sandbox, "GET", "/interim/geojson/index.json").json == {"layers": ["countries", "worldviews"]}


def test_a_layer_as_geojson_with_every_view(sandbox):
    reply = call(sandbox, "GET", "/interim/geojson/worldviews.json")
    assert reply.status == 200 and reply.headers["Content-Type"] == "application/geo+json"
    (feature,) = json.loads(reply.body)["features"]
    want = {"id": "area:Crimea", "name": "Crimea", "adm0_a3": "RUS", "adm0_a3_ua": "UKR"}
    assert feature["properties"] == want
    assert feature["geometry"]["type"] == "Polygon"
    lons = [p[0] for p in feature["geometry"]["coordinates"][0]]
    assert min(lons) == pytest.approx(33.2) and max(lons) == pytest.approx(35.2)


def test_a_layer_is_gzipped_for_a_browser_that_takes_it(sandbox):
    plain = call(sandbox, "GET", "/interim/geojson/worldviews.json").body
    reply = call(sandbox, "GET", "/interim/geojson/worldviews.json", headers={"Accept-Encoding": "gzip, br"})
    assert reply.headers["Content-Encoding"] == "gzip" and reply.headers["Vary"] == "Accept-Encoding"
    assert gzip.decompress(reply.body) == plain


@pytest.mark.parametrize("name", ["admin1", "spots", "nope", "countries", "../countries"])
def test_layers_not_served_are_404(sandbox, name):
    path = f"/interim/geojson/{name}" + ("" if name == "countries" else ".json")
    assert call(sandbox, "GET", path).status == 404
    assert "admin1" in INTERIM_LAYERS
