import json
from pathlib import Path

import pytest

from placewise.tools.geodiff import diff, run
from placewise.tools.geodiff.__main__ import main

ROOT = Path(__file__).resolve().parents[3]
BEFORE = ROOT / "golden" / "geo-before.jsonl.gz"
DEVIATIONS = ROOT / "golden" / "geo-deviations.json"


def _record(f="tile", args=(1.0,), **answer):
    return {"f": f, "args": list(args), **answer}


def _entry(**changes):
    return {"function": "tile", "kind": "value", "reason": "why", "example": "a -> b"} | changes


def _load(tmp_path, *entries):
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"deviations": list(entries)}))
    return diff.load(path)


def _array(*values, kind="f"):
    return {"array": kind, "shape": [len(values)], "values": list(values)}


@pytest.mark.parametrize(
    ("before", "after", "kinds"),
    [
        ({"out": 1.0}, {"out": 1.0}, []),
        ({"out": [1.0, 2.0]}, {"out": [1.0, 2.5]}, ["value"]),
        ({"out": 0.0}, {"out": "-0.0"}, ["value"]),
        ({"out": 1}, {"out": 1.0}, ["value"]),
        ({"out": "17TPJ"}, {"out": "17TPK"}, ["value"]),
        ({"out": [1.0, 2.0]}, {"out": ["nan", 2.5]}, ["value", "nan"]),
        ({"out": [1.0]}, {"out": 1.0}, ["shape"]),
        ({"out": 1.0}, {"out": None}, ["shape"]),
        ({"out": _array(1.0, 2.0)}, {"out": _array(1.0, 2.0, kind="i")}, ["shape"]),
        ({"out": 1.0}, {"error": "ValueError", "message": "m"}, ["error"]),
        ({"error": "E", "message": "a"}, {"error": "E", "message": "b"}, ["message"]),
        ({"error": "E", "message": "a"}, {"error": "F", "message": "a"}, ["error"]),
    ],
)
def test_differences(before, after, kinds):
    assert diff.differences(_record(**before), _record(**after)) == kinds


@pytest.mark.parametrize(
    ("before", "after", "measure", "size"),
    [
        ([1.0, 2.0], [1.0, 2.5], None, 0.5),
        ([1.0, 2.0], ["nan", 2.5], None, 0.5),  # the NaN is the kind "nan"
        (359.75, 0.25, "degrees", 0.5),
        (-3.0, 3.5, "magnitude", 0.5),
        ([90.0, 0.0], [90.0, 120.0], "metres", 0.0),  # a pole at any longitude
        ([0.0, 180.0], [0.0, -180.0], "metres", 0.0),
        ([_array(0.0, 5.0), _array(0.0, 5.0)], [_array(0.0, 5.0), _array(1.0, 5.0)], "metres", 111_195.08),
        ("a", "b", None, float("inf")),
        (["a", 1.0], ["b", 1.0], None, float("inf")),
    ],
)
def test_sizes(before, after, measure, size):
    found = diff.size(_record(out=before), _record(out=after), measure)
    assert found == pytest.approx(size, abs=0.01)


def test_an_entry_covers_only_what_it_names(tmp_path):
    a, b = [_record(out=1.0)], [_record(out=1.25)]
    assert len(diff.diff(a, b, []).unlisted) == 1
    assert not diff.diff(a, b, _load(tmp_path, _entry(within=0.25))).unlisted
    for wrong in (_entry(within=0.2), _entry(function="quadkey"), _entry(kind="error"), _entry(args=[[2.0]])):
        assert len(diff.diff(a, b, _load(tmp_path, wrong)).unlisted) == 1


def test_different_questions_are_refused():
    with pytest.raises(ValueError, match="different questions"):
        diff.diff([_record(out=1.0)], [_record(args=(2.0,), out=1.0)], [])


@pytest.mark.parametrize(
    "bad", [{"reason": " "}, {"example": ""}, {"kind": "other"}, {"extra": 1}, {"measure": "x"}]
)
def test_bad_entries_are_refused(tmp_path, bad):
    with pytest.raises(ValueError, match="deviation 0"):
        _load(tmp_path, _entry(**bad))


def test_a_release_needs_a_persons_approval(tmp_path, capsys):
    args = ["diff", str(BEFORE), str(BEFORE), "--deviations", str(tmp_path / "d.json")]
    _load(tmp_path, _entry())
    assert main(args) == 0
    assert main([*args, "--release"]) == 1
    assert "wait for a person's approval" in capsys.readouterr().out
    _load(tmp_path, _entry(approved_by="someone"))  # no link to the approval
    assert main([*args, "--release"]) == 1
    _load(tmp_path, _entry(approved_by="someone", approval="https://example.org/1"))
    assert main([*args, "--release"]) == 0


def test_arguments_survive_recording():
    import numpy as np

    args = (float("inf"), -0.0, 3, "17TPJ", ((43, 1), (38, 1)), np.array([1.0, -0.0]))
    again = run.restored(run.plain(args))
    assert run.plain(again) == run.plain(args)
    assert str(again[1]) == "-0.0"


# Functions still computed with NumPy, whose sin, cos and friends differ in the last bits from one
# CPU and system to the next, so the recording's bits are only its own machine's. Each leaves this
# list as it moves to geocoordinates (#44), whose answers are the same bits everywhere.
NUMPY = {
    "to_utm", "from_utm", "to_ups", "from_ups", "to_utm_ups", "from_utm_ups", "to_ecef", "from_ecef",
    "ecef_to_enu", "enu_to_ecef", "aer", "to_web_mercator", "from_web_mercator", "tile_bounds",
    "tile", "to_mgrs", "from_mgrs",
}  # fmt: skip
ROUNDING = 1e-6
# ... and they cast NaN to whole numbers (tile(nan, 0, 0)), which gives any huge one, by the CPU
NAN_AS_INT = 2.0**60


def test_geo_answers_as_before_or_as_listed(tmp_path):
    """Every answer of placewise.geo is the one before the port, or a listed deviation."""
    run.write(tmp_path / "now.jsonl.gz", BEFORE)
    before, after = run.read(BEFORE), run.read(tmp_path / "now.jsonl.gz")
    listed = diff.load(DEVIATIONS)
    wrong = {}  # (function, kind) -> (count, largest difference, its arguments)
    for a, b in zip(before, after, strict=True):
        name = a["f"].removesuffix("[]")
        for kind in diff.differences(a, b):
            size = diff.size(a, b)
            rounding = name in NUMPY and kind == "value" and not ROUNDING < size < NAN_AS_INT
            if rounding or any(d.covers(a, b, kind) for d in listed):
                continue
            n, most, args = wrong.get((a["f"], kind), (0, -1.0, None))
            worse = size > most
            wrong[a["f"], kind] = (n + 1, max(most, size), str(a["args"])[:90] if worse else args)
    assert not wrong, "\n".join(f"{k}: {v}" for k, v in sorted(wrong.items()))


def _pick(answer, i):
    """Row i of an array answer."""
    if isinstance(answer, dict):
        return answer["values"][i]
    return [_pick(v, i) for v in answer] if isinstance(answer, list) else answer


def test_arrays_answer_as_single_calls(tmp_path):
    """Why the deviations of array calls ("*[]") need no list of their own."""
    run.write(tmp_path / "now.jsonl.gz", BEFORE)
    single, checked = {}, 0
    for r in run.read(tmp_path / "now.jsonl.gz"):
        name = r["f"].removesuffix("[]")
        if name == r["f"]:
            single[name, json.dumps(r["args"])] = r
        elif name not in NUMPY and "out" in r:
            for i, args in enumerate(zip(*(c["values"] for c in r["args"]), strict=True)):
                assert single[name, json.dumps(list(args))]["out"] == _pick(r["out"], i), (name, args)
                checked += 1
    assert checked > 5000
