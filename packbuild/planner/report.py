"""The plan file (`plan-<version>.json`, published with the release) and its Markdown summary."""

import json
from collections import Counter, defaultdict
from statistics import median

from .units import LOCATION, NAMES, PUBLISH_ASSETS, WORLDVIEW

PLAN_SCHEMA = 1
MB = 1_000_000


def to_dict(plan):
    """The plan as JSON: per pack, what the writer needs (its units) and what index-v3.json
    republishes (kind, covers, languages, worldviews, requires, fallback, targets, sizes)."""
    policy = plan.policy
    return {
        "schema": PLAN_SCHEMA,
        "version": plan.version,
        "assets": {
            "count": plan.assets,
            "budget": policy.budget,
            "packs": len(plan.packs),
            "other": [a for a in policy.extra_assets if a not in PUBLISH_ASSETS],  # packbuild.release's
            "at_publish": [a for a in policy.extra_assets if a in PUBLISH_ASSETS],  # made when published
        },
        "policy": {
            cls: {"own": policy.thresholds(cls).own, "pool": policy.thresholds(cls).pool}
            for cls in (LOCATION, NAMES, WORLDVIEW)
        },
        "packs": {p.name: _pack(p) for p in plan.packs},
    }


def _pack(p):
    out = {
        "kind": p.kind,
        "class": p.cls,
        "family": p.family,
        "scope": p.scope,
        "covers": list(p.covers),
        "size_bytes": p.bytes,
        "installed_bytes": p.installed_bytes,
        "features": p.features,
        "requires": list(p.requires),
        "fallback": list(p.fallback),
    }
    if p.languages:
        out["languages"] = dict(p.languages)
    if p.worldviews:
        out["worldviews"] = list(p.worldviews)
    if p.targets:
        out["targets"] = dict(p.targets)
    if p.bbox:
        out["bbox"] = list(p.bbox)
    if p.share_alike:
        out["share_alike"] = True
    out["sources"] = list(p.sources)
    out["provenance"] = dict(p.provenance)
    out["units"] = list(p.units)
    return out


def write(plan, path):
    path.write_text(json.dumps(to_dict(plan), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def summary(plan):
    """Markdown: the asset count against the budget, then sizes per class and kind, then every
    pack."""
    packs = plan.packs
    total = sum(p.bytes for p in packs)
    provenance = Counter()
    for p in packs:
        provenance.update(dict(p.provenance))
    inflated = sum(p.installed_bytes for p in packs)
    lines = [
        f"# Pack plan {plan.version}",
        "",
        f"**{plan.assets} release assets** of a budget of {plan.policy.budget}: {len(packs)} packs, "
        f"{len(plan.policy.extra_assets)} other files"
        + (
            f" ({', '.join(a for a in plan.policy.extra_assets if a in PUBLISH_ASSETS)} made at publish)."
            if set(plan.policy.extra_assets) & set(PUBLISH_ASSETS)
            else "."
        ),
        f"Packs total {total / MB:,.1f} MB to download, {inflated / MB:,.1f} MB inflated.",
        "Sizes by provenance: "
        + ", ".join(f"{k} {v / MB:,.1f} MB" for k, v in sorted(provenance.items()))
        + ".",
        "",
        "| Class | Kind | Packs | Total MB | Smallest | Median | Largest |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    groups = defaultdict(list)
    for p in packs:
        groups[(p.cls, p.kind)].append(p.bytes)
    for (cls, kind), sizes in sorted(groups.items()):
        lines.append(
            f"| {cls} | {kind} | {len(sizes)} | {sum(sizes) / MB:,.1f} | {min(sizes) / MB:,.2f} "
            f"| {median(sizes) / MB:,.2f} | {max(sizes) / MB:,.2f} |"
        )
    lines += [
        "",
        "| Pack | Kind | MB | Covers | Requires | Fallback | Units |",
        "|---|---|---:|---|---|---|---:|",
    ]
    for p in packs:
        covers = ", ".join(p.covers[:6]) + (f" +{len(p.covers) - 6}" if len(p.covers) > 6 else "")
        lines.append(
            f"| {p.name} | {p.kind} | {p.bytes / MB:,.2f} | {covers} | {', '.join(p.requires)} "
            f"| {', '.join(p.fallback)} | {len(p.units)} |"
        )
    return "\n".join(lines) + "\n"


def compare(plan_doc, written_dir, tolerance=0.05, classes=None):
    """Planned against written sizes: (rows, failures). `rows`, per planned pack written as
    `<name>-<version>.pw` in `written_dir`, are (name, class, planned bytes, written bytes, error);
    `failures` the packs whose error (written / planned - 1) is beyond `tolerance` either way. A
    planned pack not written, or not of `classes` (None: any), is left out."""
    version, rows = plan_doc["version"], []
    for name, p in plan_doc["packs"].items():
        path = written_dir / f"{name}-{version}.pw"
        if path.exists() and (classes is None or p["class"] in classes):
            planned, written = p["size_bytes"], path.stat().st_size
            rows.append((name, p["class"], planned, written, written / planned - 1 if planned else 0.0))
    return rows, [r for r in rows if abs(r[4]) > tolerance]


def comparison(rows, failures, tolerance):
    """Markdown of `compare`'s answer: totals per class, then each pack beyond the tolerance."""
    lines = [
        f"| Class | Packs | Planned MB | Written MB | Total error | Largest error | Beyond {tolerance:.0%} |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for cls in sorted({r[1] for r in rows}):
        rs = [r for r in rows if r[1] == cls]
        planned, written = sum(r[2] for r in rs), sum(r[3] for r in rs)
        worst = max(rs, key=lambda r: abs(r[4]))
        lines.append(
            f"| {cls} | {len(rs)} | {planned / MB:,.1f} | {written / MB:,.1f} | {written / planned - 1:+.1%} "
            f"| {worst[4]:+.1%} ({worst[0]}) | {sum(r in failures for r in rs)} |"
        )
    lines += ["", *(f"- {n}: planned {p:,}, written {w:,} ({e:+.1%})" for n, _, p, w, e in failures)]
    return "\n".join(lines).rstrip() + "\n"
