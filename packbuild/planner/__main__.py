"""python -m packbuild.planner plan MEASUREMENTS --out DIR | estimate --index … --coverage … --out FILE"""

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
    p.add_argument("--legacy-assets", type=int, help="schema-2 archives published alongside")
    e = sub.add_parser(
        "estimate", help="measurements from an index.json or index-v3.json and a coverage report"
    )
    e.add_argument("--index", type=Path, required=True)
    e.add_argument("--coverage", type=Path, required=True)
    e.add_argument("--names", type=Path, help="names units (replaces the placeholders)")
    e.add_argument("--measured", type=Path, nargs="*", default=(), help="built units replacing placeholders")
    e.add_argument("--drop", nargs="*", default=(), help="placeholder unit ids nothing will build")
    e.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "estimate":
        doc = estimate.estimate(args.index, args.coverage, args.names, measured=args.measured, drop=args.drop)
        args.out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{len(doc['units'])} units -> {args.out}")
        return 0
    version, units, policy = load(args.measurements)
    if args.legacy_assets is not None:
        policy = type(policy)(**{**policy.__dict__, "legacy_assets": args.legacy_assets})
    try:
        result = plan(version, units, policy)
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
