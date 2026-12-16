"""The Sandbox's coverage overlay grades countries in TypeScript (web/sandbox/src/coverage.ts, a port
of packbuild.coverage.grade), checked by web/sandbox/test/coverage.test.mjs against the answers in
web/sandbox/test/coverage-fixture.json. Those answers must be grade.py's: re-derive them here, so
the fixture can't drift from Python (regenerate with web/sandbox/scripts/coverage_fixture.py)."""

import json
from pathlib import Path

import pytest

from packbuild.coverage.grade import grades

FIXTURE = Path(__file__).resolve().parents[2] / "web" / "sandbox" / "test" / "coverage-fixture.json"


def _answers(report):
    return {code: [g.level, list(g.extras), g.hatch, g.why] for code, g in grades(report).items()}


@pytest.mark.parametrize(
    ("report", "expected"), [("report", "expected"), ("synthetic", "synthetic_expected")]
)
def test_the_fixture_is_what_grade_py_answers(report, expected):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert _answers(fixture[report]) == fixture[expected]


def test_the_synthetic_report_reaches_every_level():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    levels = {a[0] for a in fixture["synthetic_expected"].values()} | {
        a[0] for a in fixture["expected"].values()
    }
    assert levels == set(range(7))
    assert {a[2] for a in fixture["synthetic_expected"].values()} >= {"some", "most"}
