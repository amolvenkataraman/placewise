"""python -m packbuild.planner plan MEASUREMENTS --out DIR [--previous PLAN]
| estimate --index … --coverage … --out FILE | compare PLAN WRITTEN_DIR [--tolerance 0.05] [--class names]"""

import argparse
import json
import sys
from pathlib import Path

from . import estimate, report
from .plan import plan
from .units import PlanError, load


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.planner", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="plan packs from a measurements file; fails over the asset budget")
    p.add_argument("measurements", type=Path)
    p.add_argument("--out", type=Path, required=True, help="writes plan-<version>.json and plan-<version>.md")
    p.add_argument(
        "--previous", type=Path,
        help="the plan the names units were measured against: its names and views pools are kept "
        "while they still fit, so the rounds settle",
    )  # fmt: skip
    e = sub.add_parser(
        "estimate", help="measurements from an index.json or index-v3.json and a coverage report"
    )
    e.add_argument("--index", type=Path, required=True)
    e.add_argument("--coverage", type=Path, required=True)
    e.add_argument("--names", type=Path, help="names units (replaces the placeholders)")
    e.add_argument("--measured", type=Path, nargs="*", default=(), help="built units replacing placeholders")
    e.add_argument("--drop", nargs="*", default=(), help="placeholder unit ids nothing will build")
    e.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("compare", help="planned against written sizes; fails beyond the tolerance")
    c.add_argument("plan", type=Path, help="plan-<version>.json")
    c.add_argument("written", type=Path, help="the folder of the written .pw packs")
    c.add_argument("--tolerance", type=float, default=0.05, help="the largest error allowed (default 0.05)")
    c.add_argument("--class", dest="classes", nargs="*", help="only packs of these classes (names ...)")
    args = parser.parse_args(argv)
    if args.command == "compare":
        doc = json.loads(args.plan.read_text(encoding="utf-8"))
        rows, failures = report.compare(doc, args.written, args.tolerance, args.classes)
        print(report.comparison(rows, failures, args.tolerance), end="")
        return 1 if failures or not rows else 0
    if args.command == "estimate":
        doc = estimate.estimate(args.index, args.coverage, args.names, measured=args.measured, drop=args.drop)
        args.out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{len(doc['units'])} units -> {args.out}")
        return 0
    version, units, policy = load(args.measurements)
    try:
        prev = None
        if args.previous:
            doc = json.loads(args.previous.read_text(encoding="utf-8"))
            prev = {name: p["units"] for name, p in doc["packs"].items()}
        result = plan(version, units, policy, previous=prev)
    except PlanError as exc:
        print(f"plan failed: {exc}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    report.write(result, args.out / f"plan-{version}.json")
    text = report.summary(result)
    (args.out / f"plan-{version}.md").write_text(text, encoding="utf-8")
    print(text.split("\n\n| Pack")[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
