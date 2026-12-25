"""Builds read only the bytes sources.lock.json accepts (packbuild.lockfile.verify): an input the
lockfile lacks, lists without bytes, or locks with another hash stops the build, and only a refresh
plus a lockfile change lets new bytes in. What a build read is recorded in its output folder for the
release check. Same fake registry and web as test_packbuild_archive."""

import json

import numpy as np
import pytest
from test_packbuild_archive import CSV, LAYER, ZIP, _FakeService, _lock_entry, raw, web  # noqa: F401

from packbuild import archive, fetch, layer, lockfile, sources_cli
from packbuild.sources.parks import _rest

TABLE = b"a,b\n1,2\n"  # what the fake web serves at CSV


def _sha(data):
    import hashlib

    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def lock(tmp_path, monkeypatch):
    """The check on (conftest turns it off elsewhere), with an empty lockfile tests fill."""
    path = tmp_path / "sources.lock.json"
    lockfile.dump([], path)
    monkeypatch.setenv(lockfile.ENV_LOCKFILE, str(path))
    monkeypatch.setattr(lockfile, "ENFORCE", True)
    return path


def _locked(lock, *entries):
    lockfile.dump(list(entries), lock)


def test_a_locked_input_is_read_and_recorded(tmp_path, web, lock):  # noqa: F811
    _locked(lock, _lock_entry("alpha", "table", "table/table.csv", CSV, sha=_sha(TABLE)))
    got = fetch.fetch(CSV, tmp_path / "cache")
    assert got.read_bytes() == TABLE
    assert lockfile.read() == [{"source": "alpha", "file": "table/table.csv", "sha256": _sha(TABLE)}]


def test_changed_bytes_stop_the_build_saying_how_to_accept_them(tmp_path, web, lock):  # noqa: F811
    _locked(lock, _lock_entry("alpha", "table", "table/table.csv", CSV, sha="ab" * 32))
    with pytest.raises(lockfile.LockError) as e:
        fetch.fetch(CSV, tmp_path / "cache")
    text = str(e.value)
    assert f"SHA-256 {_sha(TABLE)}" in text and f"accepts only {'ab' * 32}" in text
    assert "python -m packbuild.sources lock --refresh alpha" in text and "commit the lockfile" in text
    assert lockfile.read() == []


def test_an_input_the_lockfile_lacks_is_refused(tmp_path, web, lock):  # noqa: F811
    with pytest.raises(lockfile.LockError, match=r"is not in .*sources\.lock\.json.*builds only from locked"):
        fetch.fetch(CSV, tmp_path / "cache")


def test_an_input_locked_without_bytes_is_refused(tmp_path, web, lock):  # noqa: F811
    entry = _lock_entry("alpha", "table", "table/table.csv", CSV, sha=None, archived=False)
    _locked(lock, {**entry, "note": "Manual download needed"})
    with pytest.raises(lockfile.LockError, match=r"without accepted bytes .*Manual download needed"):
        fetch.fetch(CSV, tmp_path / "cache")


def test_no_lockfile_means_no_build(tmp_path, web, lock):  # noqa: F811
    lock.unlink()
    with pytest.raises(lockfile.LockError, match=r"no sources\.lock\.json at .*PACKBUILD_LOCKFILE"):
        fetch.fetch(CSV, tmp_path / "cache")


def test_new_bytes_need_a_refresh_and_a_lockfile_change(tmp_path, raw, web, lock):  # noqa: F811
    _locked(lock, _lock_entry("alpha", "raw", "raw/raw.zip", ZIP, sha=_sha(b"zip bytes")))
    assert fetch.fetch(ZIP, tmp_path / "a").read_bytes() == b"zip bytes"  # archived, then locked bytes
    entries, _ = sources_cli.lock(lockfile.load(lock), raw)
    _locked(lock, *entries)
    web.pages[ZIP] = b"new zip bytes"  # the upstream changes
    assert fetch.fetch(ZIP, tmp_path / "b").read_bytes() == b"zip bytes"  # the locked copy, no download
    with pytest.raises(lockfile.LockError, match="accepts only"):
        fetch.fetch(ZIP, tmp_path / "c", refresh=True)  # fetched again: archived, but not accepted
    entries, report = sources_cli.lock(lockfile.load(lock), raw, refresh={"alpha"})
    assert any(line.startswith("changed  alpha raw/raw.zip") for line in report)
    _locked(lock, *entries)  # the reviewed lockfile change
    assert fetch.fetch(ZIP, tmp_path / "d").read_bytes() == b"new zip bytes"


def test_service_pages_are_checked_by_their_folder(tmp_path, raw, lock):  # noqa: F811
    with pytest.raises(lockfile.LockError, match=r"\(parks\) is not in"):  # archived, not locked yet
        _rest.fetch_query(LAYER, "1=1", tmp_path / "cache", "parks", post=_FakeService([1, 2]))
    entries, _ = sources_cli.lock([], raw)
    _locked(lock, *(e for e in entries if e["archived"]))
    folder = _rest.fetch_query(LAYER, "1=1", tmp_path / "c2", "parks", post=_FakeService([]))
    assert archive.contains(folder) and (folder / "page-0000.json").exists()
    assert lockfile.read()[0]["file"] == "parks/parks"


def test_a_file_given_by_hand_must_match_a_locked_input_of_its_source(tmp_path, lock):
    hand = tmp_path / "official.csv"
    hand.write_bytes(b"official")
    _locked(lock, _lock_entry("alpha", "table", "table/table.csv", CSV, sha=_sha(b"official")))
    assert lockfile.verify(hand, None, "alpha") == hand
    with pytest.raises(lockfile.LockError, match="is not in"):
        lockfile.verify(hand, None, "beta")
    hand.write_bytes(b"edited")
    with pytest.raises(lockfile.LockError, match="accepts only"):
        lockfile.verify(hand, None, "alpha")


def test_the_pack_records_what_it_was_built_from(tmp_path, web, lock):  # noqa: F811
    _locked(lock, _lock_entry("alpha", "table", "table/table.csv", CSV, sha=_sha(TABLE)))
    fetch.fetch(CSV, tmp_path / "cache")
    lockfile.narrow("alpha", "table/table.csv", ["MAR"])
    spots = layer.LayerData(
        name="spots", kind="point", columns={"id": ["t:0"], "name": ["A"]}, sources=("naturalearth",),
        lat=np.array([1.0]), lon=np.array([2.0]),
    )  # fmt: skip
    pack = layer.write_pack(tmp_path / "out", "demo", "2026.12", [spots], created="2026-12-15T00:00:00Z")
    record = json.loads(lockfile.inputs_path(pack).read_text())
    assert record == {
        "pack": "demo-2026.12",
        "inputs": [{"source": "alpha", "file": "table/table.csv", "sha256": _sha(TABLE), "parts": ["MAR"]}],
    }
    assert lockfile.inputs_path(pack) == pack.parent / ".inputs" / "demo-2026.12.json"  # not in the pack
    assert list(pack.parent.glob("demo-*")) == [pack]  # nor where a glob for packs looks


def test_reading_a_whole_input_after_part_of_it_records_the_whole(tmp_path, lock):
    f = tmp_path / "x.csv"
    f.write_bytes(b"x")
    _locked(lock, _lock_entry("alpha", "table", "table/table.csv", CSV, sha=_sha(b"x")))
    lockfile.verify(f, CSV, parts=["CHN"])
    lockfile.verify(f, CSV, parts=["TJK"])
    assert lockfile.read()[0]["parts"] == ["CHN", "TJK"]
    lockfile.verify(f, CSV)
    assert "parts" not in lockfile.read()[0]


def test_hashes_are_of_the_bytes_not_the_sidecar(tmp_path, raw, lock):  # noqa: F811
    target = raw / "alpha" / "2026-01-01" / "raw" / "raw.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"tampered")
    archive.sidecar(target).write_text(json.dumps({"url": ZIP, "sha256": _sha(b"zip bytes"), "size": 9}))
    _locked(lock, _lock_entry("alpha", "raw", "raw/raw.zip", ZIP, sha=_sha(b"zip bytes")))
    with pytest.raises(lockfile.LockError, match="accepts only"):
        fetch.fetch(ZIP, tmp_path / "cache")


def test_lists_says_whether_the_lockfile_has_an_entry(lock, monkeypatch):
    _locked(lock, _lock_entry("alpha", "table", "table/table.csv", CSV))
    assert lockfile.lists(CSV, "alpha") and not lockfile.lists(CSV, "beta")
    assert not lockfile.lists("https://example.org/other.csv")
    monkeypatch.setattr(lockfile, "ENFORCE", False)
    assert lockfile.lists("https://example.org/other.csv")


def test_an_optional_input_archived_but_not_locked_is_left_out(lock, monkeypatch):
    # the names build's QLever lookups: archived by one run, not yet reviewed into the lockfile
    from packbuild.localnames.sources import inputs

    monkeypatch.setattr(inputs, "url", lambda source, download: CSV)
    monkeypatch.setattr(inputs, "path", lambda *a, **k: pytest.fail("an unlocked input was read"))
    assert inputs.optional("alpha", "table") is None


def test_an_input_row_takes_the_lockfile_s_name_for_the_same_bytes(tmp_path, lock):
    _locked(lock, _lock_entry("alpha", "table", "table/table.csv", CSV, sha=_sha(TABLE)))
    row = lockfile.input_row("alpha", "xxx/table.csv", _sha(TABLE), ["XXX"])
    assert row == {"source": "alpha", "file": "table/table.csv", "sha256": _sha(TABLE), "parts": ["XXX"]}
    pack = tmp_path / "xxx-2026.12"
    lockfile.write_inputs(pack, [row])
    assert lockfile.release_problems(pack, lockfile.load(lock)) == []
    other = lockfile.input_row("alpha", "xxx/table.csv", "ab" * 32)
    assert other["file"] == "xxx/table.csv" and other["parts"] is None
    lockfile.write_inputs(pack, [other])
    assert "does not accept" in lockfile.release_problems(pack, lockfile.load(lock))[0]


def test_states_of_a_pack_are_made_from_that_pack_s_own_inputs(tmp_path, lock):
    from packbuild.state_borders import build

    (tmp_path / "xxx-2026.12.pw").write_bytes(b"pack")
    doc = {"iso3": "XXX", "source": {"id": "alpha"}, "units": {"format": "pack", "pack": "xxx"}}
    assert [r["file"] for r in build._inputs(doc, tmp_path)] == ["xxx/xxx-2026.12.pw"]  # refused: not raw
    rows = [{"source": s, "file": f"{s}.csv", "sha256": "0a" * 32} for s in ("alpha", "beta")]
    lockfile.write_inputs(tmp_path / "xxx-2026.12", rows)
    assert build._inputs(doc, tmp_path) == [{**rows[0], "parts": ["XXX"]}]
