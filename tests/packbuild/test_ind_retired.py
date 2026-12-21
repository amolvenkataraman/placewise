"""India's retired-id table (packbuild.ind.retired): the committed table is well formed and complete
in what it says, and its `retired/*` sections are what docs/pack-format.md, "Retired ids", says."""

import copy

import pytest

from packbuild.ind import retired

PREFIXES = ("lgd:state:", "lgd:district:", "lgd:ulb:")
TO_PREFIXES = {"iso": ("iso:IN-",), "pin-areas": ("indiapost:district:",)}


def _table(*entries, **head):
    out = {"format": 1, "pack": "ind", "since": "2026.11.1", "release": "2026.12.1", "until": "2027.12"}
    out.update(head)
    out["entries"] = [dict(zip(("id", "to", "rule", "note"), e, strict=True)) for e in entries]
    return out


def test_the_committed_table_is_as_derive_writes_it():
    table = retired.load()
    assert retired.TABLE.read_text(encoding="utf-8") == retired.dumps(table)


def test_every_retired_id_is_an_lgd_id_with_one_successor_or_a_reason():
    entries = retired.load()["entries"]
    assert len(entries) == 1773
    for e in entries:
        assert e["id"].startswith(PREFIXES), e
        if e["to"] is None:
            assert e["note"], e
        elif e["id"].startswith("lgd:ulb:"):
            assert e["to"].startswith("geonames:"), e
        else:
            assert e["to"].startswith(TO_PREFIXES.get(e["rule"], ("indiapost:district:",))), e


def test_the_states_and_the_districts_answered_in_the_changelog():
    by_id = {e["id"]: e["to"] for e in retired.load()["entries"]}
    assert by_id["lgd:state:29"] == "iso:IN-KA"
    assert by_id["lgd:district:525"] == "indiapost:district:IN-KA:bengaluru-urban"
    # a district carved from one (Anakapalli, from Visakhapatnam) answers as its parent ...
    assert by_id["lgd:district:744"] == "indiapost:district:IN-AP:visakhapatnam"
    # ... and one carved from two (Annamayya: Chittoor and YSR Kadapa) has none
    assert by_id["lgd:district:753"] is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda t: t["entries"].reverse(), "ascending"),
        (lambda t: t["entries"].append(dict(t["entries"][0])), "unique"),
        (lambda t: t["entries"][0].update(to=None, note=""), "says why"),
        (lambda t: t["entries"][0].update(rule="guess"), "rule"),
        (lambda t: t["entries"][0].pop("note"), "exactly the keys"),
        (lambda t: t.update(until="2026.12"), "since < release <= until"),
        (lambda t: t.update(release="2026-12"), "data version"),
        (lambda t: t.update(format=2), "format"),
    ],
)
def test_check_refuses_a_malformed_table(change, message):
    table = _table(("a:1", "b:1", "iso", ""), ("a:2", None, "name-state", "ambiguous"))
    retired.check(copy.deepcopy(table))
    change(table)
    with pytest.raises(ValueError, match=message):
        retired.check(table)


def _text(blob, at):
    return blob[at : blob.index(b"\0", at)].decode()


def test_sections_hold_each_id_its_successor_and_note():
    table = _table(("a:1", "b:1", "iso", ""), ("a:2", None, "name-state", "ambiguous"))
    keys, s = retired.sections(table, "ind", "2026.12.2")
    assert keys == {"retired": {"since": "2026.11.1", "release": "2026.12.1", "until": "2027.12", "count": 2}}
    blob = s["retired/strings"]
    assert blob[:1] == b"\0"
    rows = [
        (_text(blob, i), _text(blob, t) or None, _text(blob, n))
        for i, t, n in zip(s["retired/id"], s["retired/to"], s["retired/note"], strict=True)
    ]
    assert rows == [("a:1", "b:1", ""), ("a:2", None, "ambiguous")]
    assert {s[k].dtype.str for k in ("retired/id", "retired/to", "retired/note")} == {"<u4"}


@pytest.mark.parametrize(("pack", "version"), [("world", "2026.12.2"), ("ind", "2028.01")])
def test_no_sections_for_another_pack_or_past_the_window(pack, version):
    table = _table(("a:1", "b:1", "iso", ""))
    assert retired.sections(table, pack, version) == ({}, {})
    assert retired.sections(table, "ind", "2027.12")[0]  # `until` itself still carries it
