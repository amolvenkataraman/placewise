"""Compares two recordings, query by query, against the listed deviations.

An entry of the deviations file covers a difference when its `function` (a glob), `kind` and, when
given, `args` (the only arguments it is about) and `within` (the largest difference of the answers'
numbers) match. `kind` is:

- "value": numbers, strings or booleans differ;
- "nan": a number became NaN, or NaN a number;
- "shape": the answer's structure or array type differs;
- "error": one side raised, or raised another type;
- "message": the same exception type, worded differently.

`measure` says how `within` is measured: plainly (the default), in "degrees" (359.9 and 0.1 are 0.2
apart), as a "magnitude" (signs left out), or in "metres" between two (lat, lon) answers.

Each entry needs `reason` and `example`. `approved_by` and `approval` (a link) are filled in only
when a person has approved it; a release needs both.
"""

import json
import math
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

KINDS = ("value", "nan", "shape", "error", "message")
MEASURES = (None, "degrees", "magnitude", "metres")
REQUIRED = {"function", "kind", "reason", "example"}
OPTIONAL = {"within", "measure", "args", "approved_by", "approval"}


@dataclass
class Deviation:
    function: str
    kind: str
    reason: str
    example: str
    within: float | None = None
    measure: str | None = None
    args: list | None = None
    approved_by: str | None = None
    approval: str | None = None
    used: int = 0

    @property
    def approved(self):
        return bool(self.approved_by and self.approval)

    def covers(self, before, after, kind):
        """Whether this entry explains the `kind` of difference between two records of a query."""
        return (
            kind == self.kind
            and fnmatchcase(before["f"], self.function)
            and (self.args is None or before["args"] in self.args)
            and (self.within is None or size(before, after, self.measure) <= self.within)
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
        if entry.get("measure") not in MEASURES:
            raise ValueError(f"{path}: deviation {i}: measure must be one of {MEASURES[1:]}")
        out.append(Deviation(**entry))
    return out


def differences(a, b):
    """The kinds of difference between two records of one query, a subset of KINDS in order."""
    if "error" in a or "error" in b:
        if a.get("error") != b.get("error"):
            return ["error"]
        return [] if a["message"] == b["message"] else ["message"]
    found = set(_kinds(a["out"], b["out"]))
    return [k for k in KINDS if k in found]


def _kinds(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys() or any(a[k] != b[k] for k in ("array", "shape") if k in a):
            return ["shape"]
        return [d for k in a if k not in ("array", "shape") for d in _kinds(a[k], b[k])]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return ["shape"]
        return [d for x, y in zip(a, b, strict=True) for d in _kinds(x, y)]
    if type(a) is type(b) and a == b:
        return []
    x, y = _number(a), _number(b)
    if x is not None and y is not None:
        return ["nan"] if math.isnan(x) or math.isnan(y) else ["value"]
    return ["value" if type(a) is type(b) else "shape"]


def _number(v):
    """The number a recorded value stands for ("-0.0", "nan" and "inf" are numbers), or None."""
    if v in ("-0.0", "nan", "inf", "-inf"):
        return float(v)
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def size(a, b, measure=None):
    """The largest difference of two records' numbers by `measure`, leaving out pairs with a NaN
    (the kind "nan"); infinite when something else differs too."""
    if set(differences(a, b)) - {"value", "nan"}:
        return math.inf
    x, y = list(_flat(a["out"])), list(_flat(b["out"]))
    if measure == "metres":  # [lat, lon]: each a number, or an array
        half = len(x) // 2
        pairs = zip(x[:half], x[half:], y[:half], y[half:], strict=True)
        apart = [_metres(*p) for p in pairs if None not in p]
        return max((d for d in apart if not math.isnan(d)), default=0.0)
    most = 0.0
    for u, v in zip(x, y, strict=True):
        if u is None or v is None:  # text or booleans
            continue
        if measure == "magnitude":
            u, v = abs(u), abs(v)
        d = 0.0 if u == v else abs(u - v)
        if measure == "degrees":
            d = abs((d + 180.0) % 360.0 - 180.0)
        most = max(most, 0.0 if math.isnan(d) else d)
    if any(u is None and v != w for u, v, w in zip(x, _raw(a["out"]), _raw(b["out"]), strict=True)):
        return math.inf
    return most


def _raw(v):
    """The single values of an answer, in order."""
    if isinstance(v, dict):
        return [x for k in v if k not in ("array", "shape") for x in _raw(v[k])]
    if isinstance(v, list):
        return [x for e in v for x in _raw(e)]
    return [v]


def _flat(v):
    return (_number(x) for x in _raw(v))


def _metres(lat1, lon1, lat2, lon2):
    u, v = _unit(lat1, lon1), _unit(lat2, lon2)
    chord = math.sqrt(sum((p - q) ** 2 for p, q in zip(u, v, strict=True)))
    return 2 * 6_371_008.8 * math.asin(min(chord / 2, 1.0)) if not math.isnan(chord) else math.nan


def _unit(lat, lon):
    phi, lam = math.radians(lat), math.radians(lon)
    return math.cos(phi) * math.cos(lam), math.cos(phi) * math.sin(lam), math.sin(phi)


def diff(before, after, deviations):
    """The Report of `after` against `before` (lists of records asking the same queries)."""
    keys = [[(r["f"], json.dumps(r["args"])) for r in side] for side in (before, after)]
    if keys[0] != keys[1]:
        raise ValueError("the recordings ask different questions: record both with the same cases")
    report = Report(queries=len(before))
    for a, b in zip(before, after, strict=True):
        found = differences(a, b)
        report.differing += bool(found)
        for kind in found:
            entry = next((d for d in deviations if d.covers(a, b, kind)), None)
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
