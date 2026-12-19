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


@pytest.mark.parametrize(
    ("before", "after", "kinds"),
    [
        ({"out": 1.0}, {"out": 1.0}, []),
        ({"out": [1.0, 2.0]}, {"out": [1.0, 2.5]}, [("value", 0.5)]),
        ({"out": 0.0}, {"out": "-0.0"}, [("value", 0.0)]),
        ({"out": 1.0}, {"out": "nan"}, [("shape", None)]),
        ({"out": 1}, {"out": 1.0}, [("value", 0.0)]),
        ({"out": [1.0]}, {"out": 1.0}, [("shape", None)]),
        ({"out": 1.0}, {"error": "ValueError", "message": "m"}, [("error", None)]),
        ({"error": "E", "message": "a"}, {"error": "E", "message": "b"}, [("message", None)]),
        ({"error": "E", "message": "a"}, {"error": "F", "message": "a"}, [("error", None)]),
        (
            {"out": {"array": "f", "shape": [2], "values": [1.0, 2.0]}},
            {"out": {"array": "i", "shape": [2], "values": [1.0, 2.0]}},
            [("shape", None)],
        ),
    ],
)
def test_differences(before, after, kinds):
    assert diff.differences(_record(**before), _record(**after)) == kinds


def test_an_entry_covers_only_what_it_names(tmp_path):
    a, b = [_record(out=1.0)], [_record(out=1.25)]
    assert len(diff.diff(a, b, []).unlisted) == 1
    assert not diff.diff(a, b, _load(tmp_path, _entry(within=0.25))).unlisted
    for wrong in (_entry(within=0.2), _entry(function="quadkey"), _entry(kind="error"), _entry(args=[[2.0]])):
        assert len(diff.diff(a, b, _load(tmp_path, wrong)).unlisted) == 1


def test_different_questions_are_refused():
    with pytest.raises(ValueError, match="different questions"):
        diff.diff([_record(out=1.0)], [_record(args=(2.0,), out=1.0)], [])


@pytest.mark.parametrize("bad", [{"reason": " "}, {"example": ""}, {"kind": "other"}, {"extra": 1}])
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


def test_geo_answers_as_before_or_as_listed(tmp_path):
    """Every answer of placewise.geo is the one before the port, or a listed deviation."""
    run.write(tmp_path / "now.jsonl.gz", BEFORE)
    report = diff.diff(run.read(BEFORE), run.read(tmp_path / "now.jsonl.gz"), diff.load(DEVIATIONS))
    assert not report.unlisted, diff.summary(report, []) + "\n" + "\n".join(map(str, report.unlisted[:10]))
