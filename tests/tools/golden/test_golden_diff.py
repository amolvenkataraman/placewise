"""Diffing corpora: per-field counts, exact ids and names, tolerant measures, records only one side
has, and approved deviations with their reasons."""

import json

import pytest

from placewise.tools.golden import corpus
from placewise.tools.golden import diff as golden_diff
from placewise.tools.golden.__main__ import main

HEADER = {"placewise": "0", "data_version": "world-2026.11", "packs": ["world-2026.11"], "args": {}}
P1 = {"op": "lookup_many", "set": "uniform", "lat": 10.5, "lon": -149.5}
P2 = {"op": "lookup_many", "set": "uniform", "lat": 10.5, "lon": -148.5}
FIND = {"op": "find", "set": "search", "text": "Alpha", "options": {}}


def answer(name="Alphaland", km=1.5, near=("Alpha City",)):
    return {
        "country": {"id": "iso:XA", "name": name},
        "airport": {"distance_km": km, "bearing_deg": 90.0},
        "near": [{"place": {"name": n}, "distance_km": 0.25} for n in near],
    }


def write(path, records):
    with corpus.Writer(path, HEADER) as w:
        for q, r in records:
            w.write_line(corpus.record_line(q, r))
    return path


def run_diff(tmp_path, a, b, deviations=()):
    lines = []
    report = golden_diff.diff(
        write(tmp_path / "a.gz", a), write(tmp_path / "b.gz", b), deviations, out=lines.append
    )
    return report, lines


def test_the_same_corpus_has_no_differences(tmp_path):
    records = [(P1, answer()), (FIND, [answer()])]
    report, lines = run_diff(tmp_path, records, records)
    assert report.compared == 2 and report.unapproved == 0 and lines == []


def test_counts_per_field_with_the_point_listed(tmp_path):
    a = [(P1, answer()), (P2, answer())]
    b = [(P1, answer(name="Alpha Land")), (P2, answer(near=("Alpha City", "Beta Town")))]
    report, lines = run_diff(tmp_path, a, b)
    assert report.counts == {
        "country.name": [1, 0],
        "near[].place.name": [1, 0],
        "near[].distance_km": [1, 0],
    }
    assert report.records_differ == 2 and report.unapproved == 3
    assert "lookup_many uniform (10.5, -149.5)  country.name: 'Alphaland' -> 'Alpha Land'" in lines
    assert "lookup_many uniform (10.5, -148.5)  near[1].place.name: '<missing>' -> 'Beta Town'" in lines


def test_measures_have_a_tolerance_and_names_dont(tmp_path):
    a = [(P1, answer(km=1.5))]
    report, _ = run_diff(tmp_path, a, [(P1, answer(km=1.5 * (1 + 1e-12)))])
    assert report.unapproved == 0
    report, _ = run_diff(tmp_path, a, [(P1, answer(km=1.5 * (1 + 1e-6)))])
    assert report.counts == {"airport.distance_km": [1, 0]}
    assert not golden_diff.same("country.name", "a", "A", 1.0)
    assert not golden_diff.same("country.population", 1, 2, 1.0)  # exact unless a measure


def test_records_out_of_step_are_matched_and_the_rest_reported(tmp_path):
    a = [(P1, answer()), (P2, answer())]
    b = [(P2, answer()), (FIND, [])]
    report, lines = run_diff(tmp_path, a, b)
    assert report.compared == 1
    assert report.counts == {golden_diff.RECORD: [2, 0]}
    assert any(line.endswith("only in A") for line in lines) and any(
        line.endswith("only in B") for line in lines
    )


def test_approved_deviations_need_a_reason_and_can_be_narrowed(tmp_path):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps({"deviations": [
        {"field": "country.name", "set": "uniform", "points": [[10.5, -149.5]], "reason": "renamed upstream"},
        {"field": "near[]*", "op": "find", "reason": "never matches a lookup"},
    ]}))  # fmt: skip
    deviations = golden_diff.load_deviations(path)
    a = [(P1, answer()), (P2, answer())]
    b = [(P1, answer(name="Alpha Land")), (P2, answer(name="Alpha Land"))]
    report, lines = run_diff(tmp_path, a, b, deviations)
    assert report.counts == {"country.name": [2, 1]} and report.unapproved == 1
    assert lines[0].endswith("[approved: renamed upstream]")
    assert "unused approval: near[]* (never matches a lookup)" in golden_diff.summary(report, deviations)


def test_an_approval_within_a_bound_lets_only_smaller_differences_through(tmp_path):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps({"deviations": [{"field": "*_km", "within": 1e-6, "reason": "last bits"}]}))
    deviations = golden_diff.load_deviations(path)
    a = [(P1, answer(km=1.5)), (P2, answer(km=1.5))]
    b = [(P1, answer(km=1.5 + 5e-7)), (P2, answer(km=1.5 + 2e-6))]
    report, lines = run_diff(tmp_path, a, b, deviations)
    assert report.counts == {"airport.distance_km": [2, 1]} and report.unapproved == 1
    assert lines[0].endswith("[approved: last bits]") and "approved" not in lines[1]


def test_an_approval_by_decision_covers_only_answers_that_decision_governs(tmp_path):
    path = tmp_path / "approved.json"
    entry = {"field": "country.name", "decisions": ["0014"], "reason": "decided"}
    path.write_text(json.dumps({"deviations": [entry]}))
    deviations = golden_diff.load_deviations(path)
    traced = answer() | {"sources": {"worldview": "world/worldview:0014"}}
    a = [(P1, answer()), (P2, answer())]
    b = [(P1, traced | {"country": {"id": "iso:XA", "name": "X"}}), (P2, answer(name="X"))]
    report, lines = run_diff(tmp_path, a, b, deviations)
    # the new sources.worldview field is not covered: only the decided field
    assert report.counts == {"country.name": [2, 1], "sources.worldview": [1, 0]}
    assert any(line.endswith("[approved: decided]") and "10.5, -149.5" in line for line in lines)


def test_an_approval_by_view_covers_only_queries_under_that_view(tmp_path):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps({"deviations": [{"field": "country.name", "views": ["XB"], "reason": "XB"}]}))
    deviations = golden_diff.load_deviations(path)
    a = [(P1 | {"worldview": "XB"}, answer()), (P2, answer())]
    b = [(P1 | {"worldview": "XB"}, answer(name="X")), (P2, answer(name="X"))]
    report, _ = run_diff(tmp_path, a, b, deviations)
    assert report.counts == {"country.name": [2, 1]}


def test_an_approval_by_near_covers_only_queries_asked_so(tmp_path):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps({"deviations": [{"field": "country.name", "near": False, "reason": "n"}]}))
    deviations = golden_diff.load_deviations(path)
    a = [(P1 | {"near": False}, answer()), (P2, answer())]
    b = [(P1 | {"near": False}, answer(name="X")), (P2, answer(name="X"))]
    report, _ = run_diff(tmp_path, a, b, deviations)
    assert report.counts == {"country.name": [2, 1]}


def test_a_pending_deviation_passes_the_diff_and_says_so(tmp_path, capsys):
    path = tmp_path / "approved.json"
    entry = {"field": "country.name", "points": [[10.5, None]], "pending": True, "reason": "new"}
    path.write_text(json.dumps({"deviations": [entry]}))
    deviations = golden_diff.load_deviations(path)
    elsewhere = P1 | {"lat": -10.5}
    a = [(P1, answer()), (elsewhere, answer())]
    b = [(P1, answer(name="X")), (elsewhere, answer(name="X"))]
    report, lines = run_diff(tmp_path, a, b, deviations)
    assert report.counts == {"country.name": [2, 1]}  # any longitude, but that latitude only
    assert lines[0].endswith("[NOT YET APPROVED: new]")
    assert "waits for a person's approval: country.name (new)" in golden_diff.summary(report, deviations)
    write(tmp_path / "a.gz", a[:1])
    write(tmp_path / "b.gz", b[:1])
    args = ["diff", str(tmp_path / "a.gz"), str(tmp_path / "b.gz"), "--approved", str(path)]
    assert main(args) == 0


def test_an_added_deviation_covers_only_what_was_missing(tmp_path):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps({"deviations": [{"field": "country.name", "added": True, "reason": "new"}]}))
    deviations = golden_diff.load_deviations(path)
    without = answer()
    del without["country"]["name"]
    assert run_diff(tmp_path, [(P1, without)], [(P1, answer())], deviations)[0].unapproved == 0
    assert run_diff(tmp_path, [(P1, answer())], [(P1, without)], deviations)[0].unapproved == 1
    assert run_diff(tmp_path, [(P1, answer())], [(P1, answer(name="X"))], deviations)[0].unapproved == 1


@pytest.mark.parametrize(
    "entry",
    [
        {"field": "x"},
        {"field": "x", "reason": " "},
        {"field": "x", "reason": "r", "bad": 1},
        {"field": "x", "reason": "r", "within": "1"},
        {"field": "x", "reason": "r", "within": -1},
        {"field": "x", "reason": "r", "decisions": "0014"},
        {"field": "x", "reason": "r", "views": [1]},
        {"field": "x", "reason": "r", "near": "no"},
        {"field": "x", "reason": "r", "pending": "yes"},
    ],
)
def test_malformed_approvals_are_refused(tmp_path, entry):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps({"deviations": [entry]}))
    with pytest.raises(ValueError):
        golden_diff.load_deviations(path)


def test_the_command_fails_only_on_unapproved_differences(tmp_path, capsys):
    a = write(tmp_path / "a.gz", [(P1, answer())])
    b = write(tmp_path / "b.gz", [(P1, answer(name="Alpha Land"))])
    assert main(["diff", str(a), str(a)]) == 0
    assert main(["diff", str(a), str(b), "--quiet"]) == 1
    assert "1 unapproved difference(s)" in capsys.readouterr().out
    approved = tmp_path / "approved.json"
    approved.write_text(json.dumps({"deviations": [{"field": "country.name", "reason": "renamed upstream"}]}))
    assert main(["diff", str(a), str(b), "--approved", str(approved)]) == 0
