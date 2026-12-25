"""packbuild.state_borders: the records are sound, units join into states without seams, a state is
linked to the admin1 most of both sides' people share, and a pack holds what the record says."""

import json

import numpy as np
import pytest
from municipal_country_kit import geojson, record
from municipal_country_kit import world as town_world

from packbuild.municipal_borders import record as municipal
from packbuild.state_borders import build, dissolve, match
from packbuild.state_borders import record as rec
from placewise.constants.countries.countries import BY_ALPHA3
from placewise.model import Feature, Outline

RECORDS = sorted(p.stem for p in rec.FOLDER.glob("*.json"))
MUNICIPAL = {p.stem for p in municipal.FOLDER.glob("*.json")}


def state_record(**changes):
    given = record()
    units = given["layers"]["admin3"] | {"level": "admin3"}
    return {
        **{k: given[k] for k in ("schema", "iso3", "status", "reasons", "source", "known_limits")},
        "units": units,
        "state": {"column": "prov"},
        "type": "Province",
        "states": {"P1": {"id": "iso:ID-P1", "name": "Alpha"}, "P2": {"id": "iso:ID-P2", "name": "Gamma"}},
    } | changes


# --- the records


@pytest.mark.parametrize("iso3", RECORDS)
def test_records_are_sound(iso3):
    doc = rec.load(iso3)
    # only the maintainer approves
    assert doc["status"] in (
        municipal.DRAFT,
        municipal.REFUSED,
        municipal.DECISION,
    )
    code = BY_ALPHA3[iso3].alpha2
    for entry in doc["states"].values():
        own = entry["id"].startswith(("istat:", "rpe:")) and entry.get("why")  # the publisher's, and why
        assert own or entry["id"].startswith((f"iso:{code}-", f"ne:{iso3}", "codab:"))
    assert not set(doc["states"]) & set(doc.get("left_out", {}))


@pytest.mark.parametrize("iso3", sorted(set(RECORDS) & MUNICIPAL))
def test_states_are_made_of_the_units_that_name_the_towns(iso3):
    units = rec.load(iso3)["units"]
    layers = json.loads((municipal.FOLDER / f"{iso3}.json").read_text(encoding="utf-8"))["layers"]
    if units["level"] in layers and "sha256" in units:
        assert units["sha256"] == layers[units["level"]].get("sha256")


@pytest.mark.parametrize("status", [municipal.REFUSED, municipal.DECISION])
def test_a_refused_record_is_not_built(tmp_path, status):
    # Türkiye's borders, "for humanitarian use only", would have been built
    doc = state_record(status=status, reasons=["no licence"])
    with pytest.raises(rec.RecordError, match="no licence"):
        build.run([doc], tmp_path / "out", tmp_path, tmp_path)
    assert not (tmp_path / "out").exists()


def test_problems_are_listed():
    assert rec.problems(state_record()) == []
    twice = state_record(states={"P1": {"id": "iso:ID-P1"}, "P2": {"id": "iso:ID-P1"}})
    assert rec.problems(twice) == ["states.P2 and P1 are both iso:ID-P1"]
    assert rec.problems(state_record(states={"P1": {"id": "Alpha"}})) == [
        "states.P1: 'Alpha' is no state's id"
    ]
    move = {"units": ["codab:X001"], "to": "P9", "why": "a law"}
    assert rec.problems(state_record(moves=[move])) == ["moves[0].to 'P9' is not one of the states"]
    assert rec.problems(state_record(state={}))
    assert rec.problems(state_record(source=record()["source"] | {"licence": "ODbL-1.0"}))


# --- joining units


def square(west, south, size=1.0):
    import shapely

    return shapely.box(*(round(v * 1e7) for v in (west, south, west + size, south + size)))


def test_two_units_make_one_ring():
    pytest.importorskip("shapely")
    out = dissolve.dissolve([square(0, 0), square(1, 0), square(5, 5)], ["A", "A", None])
    assert list(out) == ["A"]
    (outline,) = out["A"]
    assert len(outline.rings) == 1


def test_a_seam_is_filled_and_a_lake_is_not():
    shapely = pytest.importorskip("shapely")
    whole = square(0, 0)
    sliver = shapely.box(2_000_000, 2_000_000, 8_000_000, 2_000_010)  # a decimetre wide
    lake = shapely.box(4_000_000, 4_000_000, 6_000_000, 6_000_000)
    (outline,) = dissolve.dissolve([whole.difference(sliver).difference(lake)], ["A"])["A"]
    assert len(outline.rings) == 2


def feature(*boxes):
    """A placewise Feature with one outline per (west, south, east, north), in degrees."""
    rings = [((s, w), (s, e), (n, e), (n, w)) for w, s, e, n in boxes]
    return Feature(tuple(Outline((r,)) for r in rings), {}, "codab:X")


def test_a_city_given_as_its_wards_keeps_its_ground():
    """Yokohama lost a fifth of its ground: mended as one shape, a ward ringed by others is a hole."""
    pytest.importorskip("shapely")
    wards = [(x, y, x + 1, y + 1) for x in range(3) for y in range(3)]
    assert dissolve.polygon(feature(*wards)).area == pytest.approx(9e14)


def test_a_unit_whose_outlines_lose_ground_is_refused():
    pytest.importorskip("shapely")
    with pytest.raises(rec.RecordError, match=r"codab:X: 90\.0% of its outlines' ground"):
        dissolve.polygon(feature((0, 0, 3, 3), (1, 1, 2, 2)))


def test_an_island_with_a_narrow_neck_is_kept():
    """Awaji was dropped from Hyogo: rounding cut the island in two at a neck, and beside a stray line
    the union held the two halves as one part, a MultiPolygon."""
    shapely = pytest.importorskip("shapely")
    u = 10_000_000
    neck = [(u, 5.0), (2 * u, 5.0), (2 * u, u), (3 * u, u), (3 * u, 0), (2 * u, 0), (2 * u, 4.7), (u, 4.7)]
    island = shapely.Polygon([(0, 0), (0, u), (u, u), *neck, (u, 0)])
    line = shapely.LineString([(9 * u, 0), (9 * u, u)])
    out = dissolve.dissolve([shapely.GeometryCollection([island, line])], ["A"])["A"]
    assert len(out) == 2


def test_a_state_that_lost_ground_is_refused(monkeypatch):
    pytest.importorskip("shapely")
    whole = dissolve._polygons
    monkeypatch.setattr(dissolve, "_polygons", lambda shape: whole(shape)[:1])
    with pytest.raises(rec.RecordError, match=r"50\.0% of its units' ground"):
        dissolve.dissolve([square(0, 0), square(5, 5)], ["A", "A"])


def test_a_unit_without_a_code_goes_to_the_parent_holding_most_of_it():
    pytest.importorskip("shapely")
    parents = [square(0, 0), square(1, 0)]
    shapes = [square(0.7, 0.2, 0.5), square(0.9, 0.2, 0.5), square(8, 8)]
    assert dissolve._within(shapes, parents) == [0, 1, None]


def test_a_parent_is_known_by_its_column_or_its_id(monkeypatch):
    pytest.importorskip("shapely")
    from types import SimpleNamespace as Row

    parents = [Row(id="Ogre", attributes={"name": "1 Ogre"}), Row(id="Riga", attributes={"name": "2 Riga"})]
    feats = [feature((0, 0, 1, 1)), feature((1, 0, 2, 1))]
    monkeypatch.setattr(dissolve, "units", lambda *a: (parents, feats))
    shapes = [dissolve.polygon(feature((1.2, 0.2, 1.4, 0.4)))]
    for rule, key in (({}, "Riga"), ({"column": "name", "matches": r"^(\d)"}, "2")):
        doc = {"state": {"within": {"level": "admin1"}} | rule}
        assert dissolve.state_of(doc, [Row(id="u", attributes={})], shapes, None, None) == [key]


def test_the_ids_a_state_may_have():
    good = ("iso:SI-092", "ne:LVA-4850", "codab:VN75", "istat:113", "rpe:obcina:92")
    assert all(rec.STATE_ID.fullmatch(i) for i in good)
    assert not any(rec.STATE_ID.fullmatch(i) for i in ("iso:92", "ne:92", "istat:", "Genova"))


# --- which admin1 a state is


def test_links_need_most_people_of_both_sides():
    states = ["A"] * 4 + ["B"] * 4 + [None]
    rows = np.array([0, 0, 0, 1, 1, 1, 2, 2, 2])
    found = match.pairs(states, rows, np.ones(9))
    linked = match.links(found)
    assert linked["A"].row == 0
    assert linked["B"].row == 1  # half of its people, two thirds of the admin1's
    assert match.links(match.pairs(["C"] * 3, np.array([0, 1, 2]), np.ones(3))) == {}


def test_a_link_against_the_overlap_must_say_why():
    found = match.pairs(["A"] * 4, np.array([0, 1, 1, 1]), np.ones(4))
    ids = ["iso:ID-P1", "iso:ID-P2"]
    doc = {"states": {"A": {"id": "iso:ID-P1"}}}
    assert match.problems(doc, found, ids) == ["A is iso:ID-P1, but 75% of its people are in iso:ID-P2"]
    doc["states"]["A"]["why"] = "the law of 2025"
    assert match.problems(doc, found, ids) == []


# --- a whole build


@pytest.fixture
def country(tmp_path):
    pytest.importorskip("pyogrio")
    pytest.importorskip("shapely")
    cache = tmp_path / "cache"
    (cache / "files").mkdir(parents=True)
    raw = cache / "files" / "raw.geojson"
    sha, size = geojson(raw)
    raw.rename(cache / "files" / f"{sha[:16]}.geojson")
    doc = state_record()
    doc["units"] |= {"sha256": sha, "size": size}
    packs = tmp_path / "packs"
    packs.mkdir()
    return doc, cache, town_world(packs)


class World(dict):
    """A stand-in for the world pack's admin1, which has only the first state."""

    def __init__(self):
        columns = {"id": ["iso:ID-P1"], "name": ["Alpha, as the world has it"], "code": ["P1"]}
        super().__init__(admin1=type("Layer", (), {"column": staticmethod(columns.get)}))


def test_states_of_a_record(country):
    doc, cache, packs = country
    outlines, counts = build.states(doc, cache, packs)
    assert counts == {"P1": 2, "P2": 2}
    assert [len(o.rings) for key in outlines for o in outlines[key]] == [1, 1]
    data = build.layer(doc, outlines, World())
    assert data.name == "states"
    assert data.columns["country"] == ["ID", "ID"]
    assert data.columns["in_world"] == ["1", ""]
    assert data.columns["code"] == ["P1", "P2"]
    assert "method" not in data.columns


def test_a_law_moves_units_and_a_state_can_be_left_out(country):
    doc, cache, packs = country
    doc["moves"] = [{"units": ["codab:X002"], "to": "P2", "why": "a law"}]
    assert build.states(doc, cache, packs)[1] == {"P1": 1, "P2": 3}
    del doc["states"]["P1"]
    with pytest.raises(rec.RecordError, match="not in the record"):
        build.states(doc, cache, packs)
    doc["left_out"] = {"P1": "outdated"}
    outlines, counts = build.states(doc, cache, packs)
    assert list(outlines) == ["P2"]
    assert counts[None] == 1


def test_units_a_record_filters_out_are_in_no_state(country):
    doc, cache, packs = country
    doc["filter"] = {"drop": [{"column": "code", "equals": "X002", "why": "water"}]}
    assert rec.problems(doc) == []
    assert build.states(doc, cache, packs)[1] == {"P1": 1, "P2": 2}


def test_the_admin1s_a_state_replaced(country):
    doc, cache, packs = country
    doc["states"]["P1"]["id"] = "iso:ID-NEW"
    assert rec.problems(doc | {"replaced": {"ids": ["iso:ID-P2"], "why": "x"}}) == [
        "replaced: 'iso:ID-P2' is still a state"
    ]
    doc["replaced"] = {"ids": ["iso:ID-P1"], "why": "a law"}
    outlines, _ = build.states(doc, cache, packs)
    world = World()
    world["admin1"].feature = lambda row: feature((-1, -1, 1, 0.005))  # P1's ground, and a strip of P2's
    assert build.layer(doc, outlines, world).columns["replaces"] == ["iso:ID-P1", ""]
    world["admin1"].feature = lambda row: feature((50, 50, 51, 51))
    with pytest.raises(rec.RecordError, match="no state took the ground of iso:ID-P1"):
        build.layer(doc, outlines, world)


def test_a_state_the_world_lacks_needs_a_name(country):
    doc, cache, packs = country
    outlines, _ = build.states(doc, cache, packs)
    del doc["states"]["P2"]["name"]
    with pytest.raises(rec.RecordError, match="iso:ID-P2 is not in the world pack and has no name"):
        build.layer(doc, outlines, World())
