"""Compares two recordings, query by query, against the listed deviations.

An entry of the deviations file covers a difference when its `function` (a glob), `kind` and, when
given, `args` and `within` (the largest difference of two numbers) match. `kind` is:

- "value": a number, string or boolean differs;
- "shape": the answer's structure or array type differs;
- "error": one side raised, or raised another type;
- "message": the same exception type, worded differently.

Each entry needs `reason` and `example`. `approved_by` and `approval` (a link) are filled in only
when a person has approved it; a release needs both.
"""

import json
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

KINDS = ("value", "shape", "error", "message")
REQUIRED = {"function", "kind", "reason", "example"}
OPTIONAL = {"within", "args", "approved_by", "approval"}


@dataclass
class Deviation:
    function: str
    kind: str
    reason: str
    example: str
    within: float | None = None
    args: list | None = None
    approved_by: str | None = None
    approval: str | None = None
    used: int = 0

    @property
    def approved(self):
        return bool(self.approved_by and self.approval)

    def covers(self, name, args, kind, size):
        return (
            kind == self.kind
            and fnmatchcase(name, self.function)
            and (self.args is None or args in self.args)
            and (self.within is None or (size is not None and size <= self.within))
        )


@dataclass
class Report:
    queries: int = 0
    differing: int = 0
    unlisted: list = field(default_factory=list)  # (function, args, kind, before, after)


def load(path):
    out = []
    for i, entry in enumerate(json.loads(Path(path).read_text(encoding="utf-8"))["deviations"]):
        if missing := sorted(k for k in REQUIRED if not str(entry.get(k) or "").strip()):
            raise ValueError(f"{path}: deviation {i} needs {', '.join(missing)}")
        if unknown := sorted(set(entry) - REQUIRED - OPTIONAL):
            raise ValueError(f"{path}: deviation {i}: unknown key(s) {', '.join(unknown)}")
        if entry["kind"] not in KINDS:
            raise ValueError(f"{path}: deviation {i}: kind must be one of {', '.join(KINDS)}")
        out.append(Deviation(**entry))
    return out


def differences(a, b):
    """[(kind, size of a numeric difference or None)] between two records of one query."""
    if "error" in a or "error" in b:
        if a.get("error") != b.get("error"):
            return [("error", None)]
        return [] if a["message"] == b["message"] else [("message", None)]
    return _values(a["out"], b["out"])


def _values(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys() or any(a[k] != b[k] for k in ("array", "shape") if k in a):
            return [("shape", None)]
        return [d for k in a if k not in ("array", "shape") for d in _values(a[k], b[k])]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [("shape", None)]
        return [d for x, y in zip(a, b, strict=True) for d in _values(x, y)]
    if type(a) is type(b) and a == b:
        return []
    x, y = _number(a), _number(b)
    if x is not None and y is not None:
        return [("value", abs(x - y))]
    return [("value" if type(a) is type(b) else "shape", None)]


def _number(v):
    """A recorded number; "-0.0" is one, NaN and the infinities are not comparable by size."""
    if v == "-0.0":
        return 0.0
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def diff(before, after, deviations):
    """The Report of `after` against `before` (lists of records asking the same queries)."""
    keys = [[(r["f"], json.dumps(r["args"])) for r in side] for side in (before, after)]
    if keys[0] != keys[1]:
        raise ValueError("the recordings ask different questions: record both with the same cases")
    report = Report(queries=len(before))
    for a, b in zip(before, after, strict=True):
        found = differences(a, b)
        report.differing += bool(found)
        for kind, size in found:
            entry = next((d for d in deviations if d.covers(a["f"], a["args"], kind, size)), None)
            if entry is None:
                report.unlisted.append((a["f"], a["args"], kind, _short(a), _short(b)))
                break  # one line per query
            entry.used += 1
    return report


def _short(record):
    text = json.dumps(
        record.get("out", f"{record.get('error')}: {record.get('message')}"), ensure_ascii=False
    )
    return text if len(text) <= 160 else text[:157] + "..."


def summary(report, deviations):
    lines = [f"{report.queries:,} queries, {report.differing:,} differ, {len(report.unlisted):,} not listed"]
    for d in deviations:
        state = f"approved by {d.approved_by}" if d.approved else "NOT APPROVED"
        lines.append(f"  {d.used:>7,}  {d.function} {d.kind} ({state}): {d.reason}")
    return "\n".join(lines)
