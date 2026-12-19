"""python -m placewise.tools.geodiff run | diff (see the package docstring)."""

import argparse
import sys
from collections import Counter

from placewise.tools.geodiff import diff, run


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m placewise.tools.geodiff", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="record the answers")
    r.add_argument("out")
    r.add_argument("--queries-from", help="ask exactly the questions of this recording")
    d = sub.add_parser("diff", help="compare two recordings")
    d.add_argument("before")
    d.add_argument("after")
    d.add_argument("--deviations", help="the listed deviations (JSON)")
    d.add_argument("--release", action="store_true", help="fail on a listed deviation nobody approved")
    d.add_argument("--show", type=int, default=5, help="unlisted differences shown per function and kind")
    args = parser.parse_args(argv)
    if args.command == "run":
        print(f"wrote {args.out}: {run.write(args.out, args.queries_from):,} answers")
        return 0
    deviations = diff.load(args.deviations) if args.deviations else []
    report = diff.diff(run.read(args.before), run.read(args.after), deviations)
    shown = Counter()
    for name, given, kind, before, after in report.unlisted:
        shown[name, kind] += 1
        if shown[name, kind] <= args.show:
            asked = tuple(given) if len(str(given)) < 160 else "(...)"
            print(f"{name}{asked} {kind}\n  - {before}\n  + {after}")
    print(diff.summary(report, deviations))
    for (name, kind), n in shown.items():
        print(f"  not listed: {n:>7,}  {name} {kind}")
    pending = [d for d in deviations if not d.approved]
    if args.release and pending:
        print(f"release refused: {len(pending)} deviation(s) wait for a person's approval")
    return 1 if report.unlisted or (args.release and pending) else 0


if __name__ == "__main__":
    sys.exit(main())
