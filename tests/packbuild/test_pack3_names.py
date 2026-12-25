"""Names tables in schema-3 packs (docs/pack-format.md, "Names tables"): a location pack converted
with a names table file, names units measured for the planner, names packs written from a plan,
and the release check on the decisions they cite."""

import gzip
import json
import struct
import tempfile
from pathlib import Path

import numpy as np
import pytest
from test_release import _pack, lock  # noqa: F401 - lock: an autouse fixture

from packbuild import decisions, release
from packbuild.localnames.ship import measure as names_measure
from packbuild.localnames.ship import packs as names_packs
from packbuild.localnames.ship.tables import COLUMNS
from packbuild.pack3 import names as nm
from packbuild.pack3.convert import Converter, Source, convert, fids
from placewise import _core

POLICY = {"JP": ["ja"], "CA": ["en", "fr"], "CA-QC": ["fr"]}


def _table(path, rows, decisions_doc=None):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("\t".join(COLUMNS) + "\n")
        for r in rows:
            f.write("\t".join(r) + "\n")
    if decisions_doc is not None:
        (path.parent / nm.DECISIONS_FILE).write_text(json.dumps({"decisions": decisions_doc}))
    return path


ROWS = [  # world's two spots: synthetic:world:0 at (10, 30.25), synthetic:world:1 at (-20.5, -40)
    ("world", "spots", "synthetic:world:0", "CA-QC", "en", "Spot A", "local", "wikidata", "location"),
    ("world", "spots", "synthetic:world:0", "CA-QC", "fr", "Endroit A", "local", "cldr", "location"),
    ("world", "spots", "synthetic:world:0", "CA-QC", "fr", "A", "abbreviation", "geonames", "location"),
    ("world", "spots", "synthetic:world:0", "CA-QC", "ja", "スポットA", "local", "wikidata", "names"),
    ("world", "spots", "synthetic:world:1", "JP", "ja", "スポットB", "official", "override", "location"),
    ("world", "spots", "synthetic:world:1", "JP", "de", "Ort B", "local", "wikidata", "names"),
    ("world", "spots", "synthetic:world:1", "JP", "de-CH", "Ort B", "local", "wikidata", "names"),
]


def _raw_sections(path):
    """{name: bytes} of an inflated `.pw` (every section raw), read as docs/pack-format.md lays
    the file out."""
    data = Path(path).read_bytes()
    (count,) = struct.unpack_from("<I", data, 64)
    entries, names = 64 + 16, 64 + 16 + 96 * count
    out = {}
    for i in range(count):
        e = entries + 96 * i
        off, length = struct.unpack_from("<IH", data, e)
        name = data[names + off : names + off + length].decode()
        (offset,) = struct.unpack_from("<Q", data, e + 28)
        (raw,) = struct.unpack_from("<Q", data, e + 44)
        out[name] = data[offset : offset + raw]
    return out


_INFLATED = {}


def _array(path, name):
    """A section's raw bytes, from the inflated form of the `.pw` at `path`."""
    key = str(path)
    if key not in _INFLATED:
        target = Path(tempfile.mkdtemp()) / "inflated.pw"
        _core.Pack(key).inflate(str(target))
        _INFLATED[key] = _raw_sections(target)
    return _INFLATED[key][name]


def _strings(blob, offsets):
    return [blob[o : blob.index(b"\0", o)].decode() for o in offsets]


def test_convert_adds_location_names_in_row_order(tmp_path):
    src = _pack(tmp_path / "built", "world", sources=("naturalearth",))
    path = _table(tmp_path / "names.tsv.gz", ROWS, {"world": {"0005": "proposed"}})
    tables = nm.read(path, {"world"}, where="location")
    out = tmp_path / "world.pw"
    convert(src, out, names=(tables["world"], POLICY, nm.decisions(path, "world")))
    pack = _core.Pack(str(out))
    m = json.loads(pack.manifest)
    assert m["languages"] == {"en": 1, "fr": 2, "ja": 1}
    names = m["names"]
    assert names["tags"] == ["en", "fr", "ja"] and names["kinds"][0] == "official"
    assert names["sources"] == ["cldr", "geonames", "override", "wikidata"]
    assert names["regions"] == ["", "CA-QC", "JP"]
    assert names["policy"] == {"CA": ["en", "fr"], "CA-QC": ["fr"], "JP": ["ja"]}
    assert names["layers"] == {"spots": {"entries": 4}} and names["decisions"] == {"0005": "proposed"}
    assert m["sources"] == ["naturalearth", "cldr", "geonames", "wikidata"]  # attributed
    rows = [pack.id("spots", r) for r in range(2)]
    start = np.frombuffer(_array(out, "spots/names/start"), "<u4")
    region = np.frombuffer(_array(out, "spots/names/region"), "<u2")
    tag = np.frombuffer(_array(out, "spots/names/tag"), "<u2")
    text = np.frombuffer(_array(out, "spots/names/text"), "<u4")
    kind = np.frombuffer(_array(out, "spots/names/kind"), "<u1")
    blob = _array(out, "spots/names/strings")
    assert blob[:1] == b"\0"
    assert pack.has("spots/names/start") and not pack.has("spots/names/none")
    got = {}
    for r, ident in enumerate(rows):
        es = range(start[r], start[r + 1])
        got[ident] = (
            names["regions"][region[r]],
            [(names["tags"][tag[e]], _strings(blob, [text[e]])[0], names["kinds"][kind[e]]) for e in es],
        )
    assert got == {
        "synthetic:world:0": (
            "CA-QC",
            [("en", "Spot A", "local"), ("fr", "Endroit A", "local"), ("fr", "A", "abbreviation")],
        ),
        "synthetic:world:1": ("JP", [("ja", "スポットB", "official")]),
    }


def test_convert_without_names_is_unchanged(tmp_path):
    src = _pack(tmp_path / "built", "world")
    convert(src, tmp_path / "a.pw")
    convert(src, tmp_path / "b.pw", names=({}, POLICY, {}))
    assert (tmp_path / "a.pw").read_bytes() == (tmp_path / "b.pw").read_bytes()


def test_names_for_a_missing_layer_are_refused(tmp_path):
    src = _pack(tmp_path / "built", "world")
    with pytest.raises(ValueError, match="layer"):
        Converter(
            Source(src), names=({"nowhere": {"x": ("", [("en", "X", "local", "cldr")])}}, POLICY, {})
        ).convert()


def test_keyed_tables_run_by_fid_with_fences():
    enc = nm.Encoder()
    table = {
        f"id:{i}": ("", [("de", f"Name {i}", "local", "wikidata"), ("de", f"Alt {i}", "alias", "wikidata")])
        for i in range(5000)
    }
    enc.add("cities", table)
    s = enc.keyed(table, fids)
    fid = s["names/fid"]
    assert len(fid) == 10_000 and np.all(np.diff(fid.astype(np.uint64)) >= 0)
    assert list(s["names/fid.fence"]) == list(fid[::4096])
    assert "names/start" not in s and "names/region" not in s


def _index(tmp_path, world_pw):
    entry, _ = __import__("packbuild.pack3.index", fromlist=["entry"]).entry(world_pw)
    doc = {"schema": 3, "version": "2026.12", "packs": {"world": entry}}
    path = tmp_path / "index-v3.json"
    path.write_text(json.dumps(doc))
    return path


@pytest.fixture
def world_pw(tmp_path):
    src = _pack(tmp_path / "built", "world")
    out = tmp_path / "pw" / "world-2026.12.pw"
    out.parent.mkdir()
    convert(src, out)
    return out


def test_units_are_measured_per_target_language_and_country(tmp_path, world_pw):
    path = _table(tmp_path / "names.tsv.gz", ROWS, {"world": {}})
    units_path = tmp_path / "units.json"
    assert names_measure.write_units(path, _index(tmp_path, world_pw), units_path, threads=2) == 2
    units = {u["id"]: u for u in json.loads(units_path.read_text())}
    assert set(units) == {"names/world/ja/CA", "names/world/de/JP"}
    de = units["names/world/de/JP"]
    assert de["languages"] == {"de": 1, "de-CH": 1} and de["features"] == 1 and de["target"] == "world"
    assert de["provenance"] == "measured" and 0 < de["bytes"] and de["installed_bytes"] > 0
    assert de["layers"] == ["spots"] and de["sources"] == ["wikidata"]


def test_names_packs_are_written_from_the_plan(tmp_path, world_pw):
    path = _table(tmp_path / "names.tsv.gz", ROWS, {"world": {"0053": "proposed"}})
    plan = {
        "version": "2026.12",
        "packs": {
            "world": {"class": "location", "units": ["world"]},
            "world-names-misc": {
                "class": "names",
                "covers": ["CA", "JP"],
                "requires": ["world"],
                "units": ["names/world/de/JP", "names/world/ja/CA"],
            },
        },
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan))
    (out,) = names_packs.write_packs(path, plan_path, _index(tmp_path, world_pw), tmp_path / "out")
    assert out.name == "world-names-misc-2026.12.pw"
    pack = _core.Pack(str(out))
    m = json.loads(pack.manifest)
    assert (m["kind"], m["requires"], m["targets"], m["layers"]) == (
        "names",
        ["world"],
        {"spots": "world"},
        {},
    )
    assert m["languages"] == {"de": 1, "de-CH": 1, "ja": 1} and m["names"]["decisions"] == {
        "0053": "proposed"
    }
    fid = np.frombuffer(_array(out, "spots/names/fid"), "<u8")
    world = _core.Pack(str(world_pw))
    expect = sorted([world.fid("spots", r) for r in range(2)])
    assert sorted(set(fid.tolist())) == expect and list(fid) == sorted(fid)


def test_release_refuses_names_citing_an_unapproved_decision(tmp_path, monkeypatch):
    register = tmp_path / "data" / "decisions" / decisions.NAME
    register.parent.mkdir(parents=True)
    entry = {
        "id": "0053",
        "title": "Palestine in Hebrew",
        "recorded_status": "proposed",
        "status": "proposed",
        "approval": None,
        "dependencies": [],
    }
    register.write_text(json.dumps({"schema_version": decisions.SCHEMA, "decisions": [entry]}))
    monkeypatch.setenv(decisions.ENV_DECISIONS, str(register))
    manifest = {"kind": "names", "names": {"decisions": {"0053": "proposed"}}}
    problems = decisions.check_names({tmp_path / "world-names-he-2026.12.pw": manifest}, [])
    assert len(problems) == 1 and "0053" in problems[0] and "proposed" in problems[0]
    assert decisions.check_names({tmp_path / "x.pw": {"names": {"decisions": {}}}}, []) == []
    entry["recorded_status"] = entry["status"] = "approved"
    entry["approval"] = {"fingerprint": decisions.fingerprint(entry)}
    for d in entry["dependencies"]:
        d["approved"] = d["current"]
    register.write_text(json.dumps({"schema_version": decisions.SCHEMA, "decisions": [entry]}))
    assert decisions.check_names({tmp_path / "x.pw": manifest}, []) == []


def test_release_takes_a_names_pack_without_a_schema_2_form(tmp_path, world_pw, monkeypatch):
    src = world_pw.parent.parent / "built" / "world-2026.12"
    path = _table(tmp_path / "names.tsv.gz", ROWS, {"world": {}})
    plan = {
        "version": "2026.12",
        "packs": {
            "world-names-de": {
                "class": "names",
                "covers": ["JP"],
                "requires": ["world"],
                "units": ["names/world/de/JP"],
            }
        },
    }
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    (names_pw,) = names_packs.write_packs(
        path, tmp_path / "plan.json", _index(tmp_path, world_pw), tmp_path / "o"
    )
    monkeypatch.setattr(decisions, "check_release", lambda *a, **k: [])
    out = release.prepare_release([src], tmp_path / "release", pw=[world_pw, names_pw])
    v3 = json.loads(out.index_v3.read_text())
    assert v3["packs"]["world-names-de"]["requires"] == ["world"]
    assert v3["packs"]["world-names-de"]["targets"] == {"spots": "world"}


def test_attributed_leaves_out_what_the_build_computes():
    from packbuild.localnames.english import fallback

    assert nm.COMPUTED_PREFIX == fallback.PREFIX
    sources = ["wikidata", "override", "pack:world", f"{fallback.PREFIX}ua-national-2010", "cldr"]
    assert nm.attributed(sources) == ["cldr", "wikidata"]
