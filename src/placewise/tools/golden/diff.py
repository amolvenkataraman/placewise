"""Comparing two corpora field by field, against a file of approved deviations.

Answers are flattened to leaf paths (`country.id`, `near[0].distance_km`, `[2].place.name` for a
search's third Entity); a field is a path with its list indexes dropped (`near[].distance_km`), and
differences are counted per field. Measures computed by the engine (`*_km`, `*_m`, `*_deg`,
`score`) are compared with a relative tolerance; everything else (ids, names, codes, relations,
coordinates read from the packs) must match exactly.

Approved deviations (JSON): {"deviations": [{"field": glob, "reason": text, ...}]}; an entry may
narrow itself with "op", "set", "text" (a search's text), "points" ([[lat, lon], ...]; a null lon:
any), "within" (numbers differing by at most this much: a class of tiny differences approved
without letting larger ones through), "decisions" (ids of placewise-data's decision register: only
answers that decision governs, by `sources["worldview"]` or `disputed.decision` on either side),
"views" (the queries' worldview: a view code, or "default" for a query without one), "near" (true or
false: only lookups asked with or without `near`) or "added" (true: only fields the earlier answer
lacks). Every entry needs a reason; a difference it covers is listed as approved and doesn't fail the
diff. An entry with
"pending": true is explained but nobody has approved it yet: the diff passes, a release
(`tools/release.py`) doesn't. Only a person takes the mark away.
"""

import json
import math
import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from placewise.tools.golden import corpus

REL_TOL = 1e-9
ABS_TOL = 1e-12  # for measures that are zero on one side (a point on a line: 0 km)
TOLERANT = re.compile(r"(_km|_m|_deg|^score)$")
MISSING = "<missing>"
RECORD = "<record>"  # a query only one corpus has
ENTRY_KEYS = frozenset(
    ("field", "reason", "op", "set", "text", "points", "within", "decisions", "views", "near", "issue")
) | {"pending", "added"}


@dataclass
class Deviation:
    field: str
    reason: str
    op: str | None = None
    set: str | None = None
    text: str | None = None
    points: frozenset | None = None
    within: float | None = None
    decisions: frozenset | None = None
    views: frozenset | None = None
    near: bool | None = None
    issue: str | None = None
    added: bool = False
    pending: bool = False
    used: int = 0

    def covers(self, query, name, a=None, b=None, traced=frozenset()):
        if not fnmatchcase(name, self.field):
            return False
        if self.added and a != MISSING:
            return False
        if self.decisions is not None and not self.decisions & traced:
            return False
        if self.views is not None and _view(query) not in self.views:
            return False
        if self.near is not None and (
            query.get("op") in ("find", "suggest") or query.get("near", True) != self.near
        ):
            return False
        if self.within is not None and not (_number(a) and _number(b) and abs(a - b) <= self.within):
            return False
        if any(
            v is not None and query.get(k) != v
            for k, v in (("op", self.op), ("set", self.set), ("text", self.text))
        ):
            return False
        if self.points is None:
            return True
        lat = query.get("lat")
        return (lat, query.get("lon")) in self.points or (lat, None) in self.points


def load_deviations(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    found = []
    for i, entry in enumerate(data.get("deviations", [])):
        if unknown := sorted(set(entry) - ENTRY_KEYS):
            raise ValueError(f"{path}: deviation {i}: unknown key(s) {', '.join(unknown)}")
        if not str(entry.get("field", "")).strip() or not str(entry.get("reason", "")).strip():
            raise ValueError(f"{path}: deviation {i} needs a field and a reason")
        pts = entry.get("points")
        within = entry.get("within")
        decisions, views = entry.get("decisions"), entry.get("views")
        for key, value in (("decisions", decisions), ("views", views)):
            if value is not None and not (isinstance(value, list) and all(isinstance(x, str) for x in value)):
                raise ValueError(f"{path}: deviation {i}: {key} must be a list of strings")
        if entry.get("near") is not None and not isinstance(entry["near"], bool):
            raise ValueError(f"{path}: deviation {i}: near must be true or false")
        for key in ("pending", "added"):
            if not isinstance(entry.get(key, False), bool):
                raise ValueError(f"{path}: deviation {i}: {key} must be true or false")
        if within is not None and not (_number(within) and within >= 0):
            raise ValueError(f"{path}: deviation {i}: within must be a number, at least 0")
        found.append(
            Deviation(
                field=entry["field"], reason=entry["reason"], op=entry.get("op"), set=entry.get("set"),
                text=entry.get("text"), issue=entry.get("issue"), within=within,
                points=None if pts is None else frozenset((float(a), b and float(b)) for a, b in pts),
                decisions=None if decisions is None else frozenset(decisions),
                views=None if views is None else frozenset(views), near=entry.get("near"),
                pending=entry.get("pending", False), added=entry.get("added", False),
            )
        )  # fmt: skip
    return found


def flatten(value, path="", out=None):
    """{leaf path: value}; empty dicts and lists are leaves."""
    out = {} if out is None else out
    if isinstance(value, dict) and value:
        for k, v in value.items():
            flatten(v, f"{path}.{k}" if path else k, out)
    elif isinstance(value, list) and value:
        for i, v in enumerate(value):
            flatten(v, f"{path}[{i}]", out)
    else:
        out[path] = value
    return out


def field_of(path):
    return re.sub(r"\[\d+\]", "[]", path)


def _number(x):
    return isinstance(x, int | float) and not isinstance(x, bool)


def same(name, a, b, rel_tol):
    if a == b:
        return True
    numbers = _number(a) and _number(b)
    if numbers and TOLERANT.search(name.rsplit(".", 1)[-1]):
        return math.isclose(a, b, rel_tol=rel_tol, abs_tol=ABS_TOL) or (math.isnan(a) and math.isnan(b))
    return False


@dataclass
class Report:
    compared: int = 0
    records_differ: int = 0
    counts: dict = field(default_factory=dict)  # field -> [differences, approved]
    unapproved: int = 0
    headers: list = field(default_factory=list)


def describe(query):
    if query.get("op") in ("find", "suggest"):
        opts = f" {corpus.dumps(query['options'])}" if query.get("options") else ""
        return f"{query['op']} {query['text']!r}{opts}"
    extra = "".join(f" {k}={v}" for k, v in sorted(query.items()) if k not in ("op", "set", "lat", "lon"))
    return f"{query['op']} {query['set']} ({query['lat']}, {query['lon']}){extra}"


def diff(path_a, path_b, deviations=(), rel_tol=REL_TOL, out=print):
    """Compare corpus B with corpus A; every difference goes to `out` as it is found."""
    header_a, records_a = corpus.read(path_a)
    header_b, records_b = corpus.read(path_b)
    report = Report()
    for key in ("placewise", "data_version", "packs", "args"):
        if header_a.get(key) != header_b.get(key):
            report.headers.append(f"{key}: {header_a.get(key)!r} -> {header_b.get(key)!r}")
    pending_a, pending_b = {}, {}

    def compare(query, a, b):
        report.compared += 1
        flat_a, flat_b = flatten(a), flatten(b)
        traced = _traced(a) | _traced(b)
        differ = False
        for path in sorted(flat_a.keys() | flat_b.keys(), key=_path_order):
            va, vb = flat_a.get(path, MISSING), flat_b.get(path, MISSING)
            name = field_of(path)
            if same(name, va, vb, rel_tol):
                continue
            differ = True
            _count(report, query, name, deviations, out, f"{path}: {va!r} -> {vb!r}", (va, vb), traced)
        report.records_differ += differ

    # the corpora are in the same order unless their queries differ; records out of step wait
    # for their twin in `pending_*`
    for (qa, ra), (qb, rb) in _zip_longest(records_a, records_b):
        if qa is not None and qa == qb:
            compare(qa, ra, rb)
            continue
        if qa is not None:
            key = corpus.query_key(qa)
            if key in pending_b:
                compare(qa, ra, pending_b.pop(key)[1])
            else:
                pending_a[key] = (qa, ra)
        if qb is not None:
            key = corpus.query_key(qb)
            if key in pending_a:
                compare(qb, pending_a.pop(key)[1], rb)
            else:
                pending_b[key] = (qb, rb)
    for pending, side in ((pending_a, "only in A"), (pending_b, "only in B")):
        for q, _r in pending.values():
            report.records_differ += 1
            _count(report, q, RECORD, deviations, out, side)
    return report


def _view(query):
    """A query's worldview as "views" names it ("default" without one)."""
    view = query.get("worldview")
    return "default" if view is None else view if isinstance(view, str) else ",".join(view)


def _traced(answer):
    """The decision ids an answer names (`sources["worldview"]`, `disputed.decision`)."""
    if not isinstance(answer, dict):
        return frozenset()
    found = set()
    source = (answer.get("sources") or {}).get("worldview")
    if source:
        found.add(source.rpartition(":")[2])
    decision = (answer.get("disputed") or {}).get("decision")
    if decision:
        found.add(decision)
    return frozenset(found)


def _count(report, query, name, deviations, out, detail, values=(None, None), traced=frozenset()):
    approved = next((d for d in deviations if d.covers(query, name, *values, traced=traced)), None)
    counts = report.counts.setdefault(name, [0, 0])
    counts[0] += 1
    if approved:
        approved.used += 1
        counts[1] += 1
        mark = "NOT YET APPROVED" if approved.pending else "approved"
        out(f"{describe(query)}  {detail}  [{mark}: {approved.reason}]")
    else:
        report.unapproved += 1
        out(f"{describe(query)}  {detail}")


def _path_order(path):
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"[.\[\]]+", path) if p]


def _zip_longest(a, b):
    a, b = iter(a), iter(b)
    while True:
        x, y = next(a, None), next(b, None)
        if x is None and y is None:
            return
        yield x or (None, None), y or (None, None)


def summary(report, deviations=()):
    lines = [f"compared {report.compared:,} queries; {report.records_differ:,} differ"]
    lines += [f"header {h}" for h in report.headers]
    if report.counts:
        width = max(len(f) for f in report.counts)
        lines.append(f"{'field':<{width}}  {'differ':>9}  {'listed':>9}")
        for name, (n, ok) in sorted(report.counts.items(), key=lambda kv: (-kv[1][0], kv[0])):
            lines.append(f"{name:<{width}}  {n:>9,}  {ok:>9,}")
    lines += [f"unused approval: {d.field} ({d.reason})" for d in deviations if not d.used]
    lines += [f"waits for a person's approval: {d.field} ({d.reason})" for d in deviations if d.pending]
    lines.append(f"{report.unapproved:,} unapproved difference(s)")
    return "\n".join(lines)
