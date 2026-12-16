"""The decision gate (packbuild.decisions): a pack built from an input a record of the decision
register depends on is released only when that record is approved and its approval holds. Synthetic
register, lockfile and packs; the statuses are recomputed here, not read from the index."""

import hashlib
import json

import pytest
from test_release import _pack
from test_release_blocks import _entry

from packbuild import decisions, lockfile, release

NE = ("naturalearth", "disputed_areas/ne_10m_admin_0_disputed_areas.zip")
CLDR = ("cldr", "common/cldr-common-49.zip")
OLD, NEW = "aa" * 32, "bb" * 32


@pytest.fixture
def data(tmp_path, monkeypatch):
    """A placewise-data checkout: sources.lock.json, a dataset file, and the register's path."""
    root = tmp_path / "placewise-data"
    (root / "datasets" / "names").mkdir(parents=True)
    (root / "datasets" / "names" / "admin1.json").write_text("{}\n")
    lock = root / "sources.lock.json"
    lockfile.dump([_entry(*NE, OLD), _entry(*CLDR, OLD)], lock)
    monkeypatch.setenv(lockfile.ENV_LOCKFILE, str(lock))
    index = root / "decisions" / decisions.NAME
    monkeypatch.setenv(decisions.ENV_DECISIONS, str(index))
    return root


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dep(kind, ref, sha):
    return {"kind": kind, "key": f"{kind} {ref}", "ref": ref, "pinned": sha, "current": sha}


def _record(id_, inputs=(), datasets=(), depends_on=(), approved=None, data=None):
    """An index.json record as placewise-data's index.pkl gives it. `approved`: a snapshot
    {key: hash} (None: proposed). Current hashes are the data checkout's."""
    locked = {(e["source"], e["file"]): e["sha256"] for e in lockfile.load(data / "sources.lock.json")}
    deps = [_dep("input", f"{s}/{f}", locked[(s, f)]) for s, f in inputs]
    deps += [_dep("dataset", p, _sha(data / p)) for p in datasets]
    deps += [_dep("decision", d, None) for d in depends_on]
    for d in deps:
        d["approved"] = None if approved is None else approved[d["key"]]
    entry = {"id": id_, "title": f"Record {id_}", "recorded_status": "approved" if approved else "proposed",
             "dependencies": deps}  # fmt: skip
    entry["approval"] = {"fingerprint": decisions.fingerprint(entry)} if approved else None
    entry["status"] = entry["recorded_status"]
    return entry


def _write(data, *entries):
    by_id = {e["id"]: e for e in entries}
    for e in entries:  # a decision dependency's current hash is its fingerprint
        for d in e["dependencies"]:
            if d["kind"] == "decision" and by_id[d["ref"]]["approval"]:
                d["current"] = by_id[d["ref"]]["approval"]["fingerprint"]
    path = data / "decisions" / decisions.NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": decisions.SCHEMA, "decisions": list(entries)}))


def _approve(data, id_, inputs=(), datasets=(), depends_on=(), approvals=None):
    """A record approved against the data as it is now (`approvals`: fingerprints by id)."""
    draft = _record(id_, inputs, datasets, depends_on, data=data)
    snapshot = {d["key"]: d["pinned"] for d in draft["dependencies"] if d["kind"] != "decision"}
    snapshot |= {f"decision {d}": approvals[d] for d in depends_on}
    return _record(id_, inputs, datasets, depends_on, approved=snapshot, data=data)


def _world(tmp_path, *inputs):
    used = [{"source": s, "file": f, "sha256": OLD} for s, f in inputs]
    return _pack(tmp_path / "built", "world", inputs=used)


def test_refuses_a_pack_whose_strings_a_proposed_decision_decides(tmp_path, data):
    _write(data, _record("0014", inputs=[NE], data=data))
    with pytest.raises(ValueError, match=r"decision 0014 \(Record 0014\).*0014 is proposed"):
        release.prepare_release([_world(tmp_path, NE)], tmp_path / "release")


def test_releases_a_pack_whose_decisions_are_approved(tmp_path, data):
    _write(data, _approve(data, "0014", inputs=[NE], datasets=["datasets/names/admin1.json"]))
    release.prepare_release([_world(tmp_path, NE)], tmp_path / "release")


def test_a_decision_on_inputs_the_pack_did_not_use_does_not_hold_it_back(tmp_path, data):
    _write(data, _record("0039", inputs=[CLDR], data=data))
    release.prepare_release([_world(tmp_path, NE)], tmp_path / "release")


def test_rejected_and_superseded_decisions_decide_nothing(tmp_path, data):
    rejected = _record("0021", inputs=[NE], data=data) | {"recorded_status": "rejected", "status": "rejected"}
    _write(data, rejected)
    release.prepare_release([_world(tmp_path, NE)], tmp_path / "release")


def test_an_approval_expires_when_an_input_changes(tmp_path, data):
    _write(data, _approve(data, "0014", inputs=[NE]))
    lockfile.dump([_entry(*NE, NEW), _entry(*CLDR, OLD)], data / "sources.lock.json")
    doc = decisions.load(data / "decisions" / decisions.NAME)
    computed, stale = decisions.statuses(doc, lockfile.load(data / "sources.lock.json"), data)
    assert computed["0014"] == ("expired", [f"input {NE[0]}/{NE[1]} changed since approval"])
    assert stale  # and the committed index no longer says what the lockfile holds
    with pytest.raises(ValueError, match="stale"):
        release.prepare_release([_pack(tmp_path / "built", "world", inputs=[])], tmp_path / "release")


def test_an_approval_expires_when_a_dataset_file_changes(tmp_path, data):
    _write(data, _approve(data, "0008", inputs=[NE], datasets=["datasets/names/admin1.json"]))
    (data / "datasets" / "names" / "admin1.json").write_text('{"changed": true}\n')
    doc = decisions.load(data / "decisions" / decisions.NAME)
    computed, _ = decisions.statuses(doc, lockfile.load(data / "sources.lock.json"), data)
    assert computed["0008"] == ("expired", ["dataset datasets/names/admin1.json changed since approval"])


def test_expiry_runs_down_depends_on(tmp_path, data):
    """0043 reads the disputed areas; 0014 applies 0043 and reads only CLDR. The disputed areas
    change: 0043 expires, so 0014 does, and a pack built from CLDR alone is refused."""
    rule = _approve(data, "0043", inputs=[NE])
    approvals = {"0043": rule["approval"]["fingerprint"]}
    case = _approve(data, "0014", inputs=[CLDR], depends_on=["0043"], approvals=approvals)
    lockfile.dump([_entry(*NE, NEW), _entry(*CLDR, OLD)], data / "sources.lock.json")
    for d in rule["dependencies"]:
        d["current"] = NEW  # the index rebuilt after the change: current, not stale
    _write(data, rule, case)
    with pytest.raises(ValueError) as err:
        release.prepare_release([_world(tmp_path, CLDR)], tmp_path / "release")
    assert "0014 is expired (decision 0043 is expired)" in str(err.value)


def test_a_decision_approved_again_expires_its_dependents(tmp_path, data):
    rule = _approve(data, "0043", inputs=[NE])
    case = _approve(data, "0014", inputs=[CLDR], depends_on=["0043"], approvals={"0043": "cc" * 32})
    _write(data, rule, case)
    doc = decisions.load(data / "decisions" / decisions.NAME)
    computed, _ = decisions.statuses(doc, lockfile.load(data / "sources.lock.json"), data)
    assert computed["0014"] == ("expired", ["decision 0043 was approved again since"])


def test_refuses_without_a_register(tmp_path, data):
    with pytest.raises(ValueError, match="no decision register"):
        release.prepare_release([_world(tmp_path, NE)], tmp_path / "release")


def test_refuses_a_register_of_another_schema(tmp_path, data):
    path = data / "decisions" / decisions.NAME
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"schema_version": 1, "decisions": []}))
    with pytest.raises(ValueError, match="schema_version 1"):
        release.prepare_release([_world(tmp_path, NE)], tmp_path / "release")


def test_a_tampered_approval_is_stale(tmp_path, data):
    entry = _approve(data, "0014", inputs=[NE])
    entry["approval"]["fingerprint"] = "dd" * 32
    _write(data, entry)
    with pytest.raises(ValueError, match="approval fingerprint does not match"):
        release.prepare_release([_world(tmp_path, NE)], tmp_path / "release")


# --- worldview tables: the decisions their manifest names ----------------------------------------

ADMIN1 = "datasets/names/admin1.json"


def _tables(tmp_path, data, decision="0014"):
    """Built-in style worldview tables (packbuild.worldviews.tables) applying `decision`, compiled
    from the data checkout's ADMIN1 file as it is now."""
    from packbuild.worldviews import tables

    docs = {
        "areas": {"areas": {"ne:1": {"holder": "XA", "claimants": ["XA", "XB"], "decision": decision,
                                     "views": {"XB": {"country": "XB"}}}}},
        "units": {"units": {}},
        "subdivisions": {"subdivisions": {}, "view_only": {}},
        "names": {"names": {}},
    }  # fmt: skip
    out = tmp_path / "worldviews.pw"
    tables.write_builtin(tables.compile_tables(docs), out, {ADMIN1: _sha(data / ADMIN1)})
    return out


def test_refuses_builtin_tables_applying_a_proposed_decision(tmp_path, data):
    _write(data, _record("0014", datasets=[ADMIN1], data=data))
    problems = decisions.check_builtin(lockfile.load(), builtin=_tables(tmp_path, data))
    assert len(problems) == 1 and "apply decision 0014 (Record 0014), which is proposed" in problems[0]


def test_releases_builtin_tables_whose_decisions_are_approved(tmp_path, data):
    _write(data, _approve(data, "0014", datasets=[ADMIN1]))
    assert decisions.check_builtin(lockfile.load(), builtin=_tables(tmp_path, data)) == []


def test_refuses_tables_applying_a_decision_the_register_lacks(tmp_path, data):
    _write(data, _approve(data, "0014", datasets=[ADMIN1]))
    problems = decisions.check_builtin(lockfile.load(), builtin=_tables(tmp_path, data, "0099"))
    assert problems == ["the built-in worldview tables: its worldview tables apply decision 0099, "
                        "which the register lacks"]  # fmt: skip


def test_refuses_tables_compiled_from_other_dataset_files(tmp_path, data):
    builtin = _tables(tmp_path, data)
    (data / ADMIN1).write_text('{"changed": true}\n')
    _write(data, _approve(data, "0014", datasets=[ADMIN1]))  # approved against the new file
    [problem] = decisions.check_builtin(lockfile.load(), builtin=builtin)
    assert f"compiled from another {ADMIN1}" in problem


def test_refuses_a_schema_3_pack_whose_tables_apply_a_proposed_decision(tmp_path, data):
    _write(data, _record("0014", datasets=[ADMIN1], data=data))
    problems = decisions.check_release([], lockfile.load(), pw=[_tables(tmp_path, data)])
    assert len(problems) == 1 and "worldviews.pw: its worldview tables apply decision 0014" in problems[0]
