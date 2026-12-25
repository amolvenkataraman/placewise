"""Release blocks (packbuild.lockfile): a pack is released only with the record of its inputs, all
of them bytes sources.lock.json accepts, none of them blocked from publishing. Synthetic packs and
a synthetic lockfile; nothing touches the network."""

import pytest
from test_release import LOCKED, _pack, _release

from packbuild import lockfile


def _entry(source, file, sha, **extra):
    return {
        "source": source, "download": file.split("/")[0], "file": file, "kind": "file",
        "url": f"https://example.org/{file}", "sha256": sha, "size": 1, "retrieved": "2026-12-15",
        "licence": "CC-BY-3.0-IGO", "archived": True, **extra,
    }  # fmt: skip


BLOCK = {
    "status": "blocked",
    "reason": "FAO GAUL provenance unclear.",
    "decision": "maintainer sign-off pending (research/admin2-sources.md)",
}
CHN, GLOBAL = "chn/chn_admin_boundaries.shp.zip", "global_admin2/global_admin2.gdb.zip"


def _cod_ab(out, name, *inputs):
    return _pack(out, name, sources=("ocha-cod-ab",), inputs=inputs)


def test_refuses_a_pack_built_from_a_blocked_input(tmp_path, lock):
    lockfile.dump([_entry("ocha-cod-ab", CHN, "aa" * 32, publish=BLOCK)], lock)
    pack = _cod_ab(tmp_path / "built", "chn", {"source": "ocha-cod-ab", "file": CHN, "sha256": "aa" * 32})
    with pytest.raises(ValueError, match=r"(?s)refusing to release.*chn-2026\.12: input ocha-cod-ab chn/.*"
                       r"publishing is blocked \(the whole input\): FAO GAUL provenance unclear\. "
                       r"Decision: maintainer sign-off pending"):  # fmt: skip
        _release([pack], tmp_path / "release")
    assert not (tmp_path / "release").exists()  # nothing written


def test_a_block_on_some_countries_catches_only_packs_using_them(tmp_path, lock):
    block = {**BLOCK, "parts": ["CHN", "CUB", "MAR", "TJK"]}
    lockfile.dump([LOCKED, _entry("ocha-cod-ab", GLOBAL, "bb" * 32, publish=block)], lock)
    used = {"source": "ocha-cod-ab", "file": GLOBAL, "sha256": "bb" * 32}
    out = tmp_path / "built"
    clean = _cod_ab(out, "kor", {**used, "parts": ["KOR"]})
    world = _pack(out, "world")  # kor falls back to it
    assert _release([world, clean], tmp_path / "ok").packs == ("world", "kor")
    for name, inp in (("mar", {**used, "parts": ["MAR", "DZA"]}), ("world-admin2", used)):  # whole file
        pack = _cod_ab(out, name, inp)
        with pytest.raises(ValueError, match="publishing is blocked") as e:
            _release([pack], tmp_path / f"r-{name}")
        assert ("(MAR)" in str(e.value)) if name == "mar" else ("(CHN, CUB, MAR, TJK)" in str(e.value))


def test_refuses_a_pack_with_no_inputs_record(tmp_path):
    pack = _pack(tmp_path / "built", "world")
    lockfile.inputs_path(pack).unlink()
    with pytest.raises(ValueError, match=r"no inputs record \(.*\.inputs/world-2026\.12\.json\)"):
        _release([pack], tmp_path / "release")


def test_refuses_a_pack_whose_inputs_record_is_empty(tmp_path):
    """The drawn packs of 2026-12-25 said they were built from nothing, and passed."""
    pack = _pack(tmp_path / "built", "hu-towns", inputs=[])
    with pytest.raises(ValueError, match=r"hu-towns-2026\.12: its inputs record is empty"):
        _release([pack], tmp_path / "release")


def test_refuses_a_pack_built_from_bytes_the_lockfile_does_not_accept(tmp_path, lock):
    lockfile.dump([_entry("ocha-cod-ab", CHN, "aa" * 32)], lock)
    pack = _cod_ab(tmp_path / "built", "chn", {"source": "ocha-cod-ab", "file": CHN, "sha256": "cc" * 32})
    with pytest.raises(ValueError, match=r"built from bytes .* sources\.lock\.json does not accept"):
        _release([pack], tmp_path / "release")


def test_refuses_without_a_lockfile(tmp_path, built, lock):
    lock.unlink()
    with pytest.raises(ValueError, match=r"no sources\.lock\.json at .*publish blocks"):
        _release(built, tmp_path / "release")


def test_the_lockfile_refuses_a_malformed_block(tmp_path, lock):
    for bad in ({"status": "blocked"}, {**BLOCK, "status": "maybe"}, {**BLOCK, "parts": ["cn"]}, "blocked"):
        lockfile.dump([_entry("ocha-cod-ab", CHN, "aa" * 32, publish=bad)], lock)
        with pytest.raises(ValueError, match="publish"):
            lockfile.load(lock)


@pytest.fixture(autouse=True)
def lock(tmp_path, monkeypatch):
    path = tmp_path / "sources.lock.json"
    lockfile.dump([], path)
    monkeypatch.setenv(lockfile.ENV_LOCKFILE, str(path))
    return path


@pytest.fixture
def built(tmp_path):
    return [_pack(tmp_path / "built", "world")]
