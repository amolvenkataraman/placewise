"""Names units measured for the planner (packbuild.localnames.ship.measure): each unit is its share
of its language's names pack, search index included, so a planned names pack is the size the
writer writes. On the synthetic world of tests/search (invented places, nothing real)."""

import gzip
import json
import tempfile
from pathlib import Path

import pytest

from packbuild import names as index_names
from packbuild import searchnames
from packbuild.localnames.ship import measure
from packbuild.localnames.ship import packs as names_packs
from packbuild.localnames.ship import search as ship_search
from packbuild.planner import report
from packbuild.planner.plan import plan
from packbuild.planner.units import MIB, NAMES_PACK_BYTES, Policy, Thresholds, unit_from_dict
from placewise import _core
from placewise.packs import write_pack
from tests.search.search_kit import CREATED, world_layers

VERSION = "2026.11"
# (pack, layer, id, region, tag, text, kind, source, where): names-pack names of three cities in
# two countries, in German and Japanese
ROWS = [
    (
        "world",
        "cities",
        f"geonames:{i}",
        cc,
        tag,
        f"{text} {i}",
        "local",
        "wikidata",
        "names",
    )
    for i, cc in ((1, "XA"), (3, "XB"), (4, "XA"))
    for tag, text in (("de", "Stadt Nummer"), ("ja", "都市番号"), ("de", "Ort"))
]


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    root = tmp_path_factory.mktemp("measure")
    layers = world_layers()
    world = write_pack(
        root / "loc", "world", VERSION, layers, created=CREATED, names=index_names.for_pack("world", layers)
    )
    names = root / f"names-{VERSION}.tsv.gz"
    with gzip.open(names, "wt", encoding="utf-8") as f:
        f.write("\t".join(searchnames.COLUMNS) + "\n")
        for r in ROWS:
            f.write("\t".join(r) + "\n")
    (root / "decisions.json").write_text(json.dumps({"decisions": {"world": {}}}))
    index = root / "index-v3.json"
    index.write_text(json.dumps({"schema": 3, "version": VERSION, "packs": {"world": {"covers": ["*"]}}}))
    return root, world.parent, names, index


def _units(release, search=True, thin=0):
    """The units measured; `thin` 0: every language a pack of its own."""
    root, loc, names, index = release
    out = root / f"units-{search}-{thin}.json"
    measure.write_units(names, index, out, threads=2, search_from=loc if search else None, thin=thin)
    return {u["id"]: u for u in json.loads(out.read_text())}


def _written(release, units, name="world-names-de"):
    """Write the names pack of `units` as the writer does; (pack path, its sections' stored bytes)."""
    root, loc, names, index = release
    doc = {
        "version": VERSION,
        "packs": {name: {"class": "names", "covers": ["XA", "XB"], "requires": ["world"], "units": units}},
    }
    plan_path = root / f"plan-{name}.json"
    plan_path.write_text(json.dumps(doc))
    out = Path(tempfile.mkdtemp(dir=root))
    (path,) = names_packs.write_packs(names, plan_path, index, out, search_from=loc)
    stored = sum(s[5] for s in _core.Pack(str(path)).sections() if s[0] != "manifest")
    return path, stored


def test_units_are_shares_of_their_language_with_its_search_index(release):
    units = _units(release)
    assert set(units) == {
        "names/world/de/XA",
        "names/world/de/XB",
        "names/world/ja/XA",
        "names/world/ja/XB",
    }
    de = units["names/world/de/XA"]
    assert de["languages"] == {"de": 4} and de["features"] == 2 and de["provenance"] == "measured"
    # Germany's language written as one pack, its search index included: the units add up to it
    _, stored = _written(release, ["names/world/de/XA", "names/world/de/XB"])
    assert units["names/world/de/XA"]["bytes"] + units["names/world/de/XB"]["bytes"] == stored
    # two features of three: the larger share
    assert units["names/world/de/XA"]["bytes"] > units["names/world/de/XB"]["bytes"]


def test_thin_languages_are_measured_in_their_pool(release):
    units = _units(release, thin=None)  # the planner's own: both languages are thin
    _, stored = _written(release, sorted(units), name="world-names-misc")
    assert sum(u["bytes"] for u in units.values()) == stored
    alone = _units(release)
    assert sum(u["bytes"] for u in units.values()) < sum(u["bytes"] for u in alone.values())


def test_the_search_index_is_measured(release):
    with_index, without = _units(release), _units(release, search=False)
    for uid, unit in with_index.items():
        assert unit["bytes"] > without[uid]["bytes"], uid
        assert unit["installed_bytes"] > without[uid]["installed_bytes"], uid


def test_a_planned_names_pack_is_its_units_and_its_own_bytes(release):
    units = _units(release, thin=None)
    location = {"id": "world", "kind": "base", "region": "*", "bytes": 10_000, "installed_bytes": 20_000}
    result = plan(VERSION, [unit_from_dict(location), *(unit_from_dict(u) for u in units.values())])
    (pack,) = [p for p in result.packs if p.cls == "names"]  # thin languages: one pool
    assert pack.bytes == sum(u["bytes"] for u in units.values()) + NAMES_PACK_BYTES


def test_compare_reports_packs_beyond_the_tolerance(release, tmp_path):
    path, _ = _written(release, ["names/world/de/XA", "names/world/de/XB"], name="world-names-x")
    size = path.stat().st_size
    doc = {
        "version": VERSION,
        "packs": {
            "world-names-x": {"class": "names", "size_bytes": round(size / 1.04)},
            "world-names-y": {"class": "names", "size_bytes": 1},  # not written: left out
        },
    }
    rows, failures = report.compare(doc, path.parent)
    assert [r[0] for r in rows] == ["world-names-x"] and not failures
    doc["packs"]["world-names-x"]["size_bytes"] = round(size / 1.06)
    rows, failures = report.compare(doc, path.parent)
    assert failures == rows and failures[0][4] == pytest.approx(0.06, abs=1e-3)
    assert "world-names-x" in report.comparison(rows, failures, 0.05)


def test_a_key_several_languages_give_is_shared_among_them(release):
    # a country named alike in 500 languages: each pays its share of the key, not the whole of it
    _, loc, _, _ = release

    def counts(tags):
        rows = [
            {"layer": "cities", "id": "geonames:1", "tag": t, "text": "Gemeinsam", "kind": "local"}
            for t in tags
        ]
        out = {}
        ship_search.names_pack_sections(loc / f"world-{VERSION}", rows, counts=out)
        return out

    alone, shared = counts(["de"]), counts(["de", "nl"])
    de, nl = shared[("cities", "geonames:1", "de")], shared[("cities", "geonames:1", "nl")]
    assert de == nl and de + nl == pytest.approx(alone[("cities", "geonames:1", "de")])


def test_units_measured_again_in_their_planned_packs_are_what_is_written(release):
    root, loc, names, index = release
    units = _units(release, thin=1)  # every language its own pack: planned with `own` 1 too
    location = {"id": "world", "kind": "base", "region": "*", "bytes": 10_000, "installed_bytes": 20_000}
    policy = Policy(names=Thresholds(own=1, pool=4 * MIB))
    first = plan(VERSION, [unit_from_dict(location), *(unit_from_dict(u) for u in units.values())], policy)
    plan_path = root / "plan-first.json"
    report.write(first, plan_path)
    again = root / "units-planned.json"
    measure.write_units(names, index, again, threads=2, search_from=loc, plan=plan_path)
    again = {u["id"]: u for u in json.loads(again.read_text())}
    assert set(again) == set(units)
    for pack in (p for p in first.packs if p.cls == "names"):
        _, stored = _written(release, list(pack.units), name=pack.name)
        assert sum(again[u]["bytes"] for u in pack.units) == stored, pack.name
