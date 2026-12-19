"""python -m placewise.tools.golden run | diff (see the package docstring)."""

import argparse
import os
import sys
from pathlib import Path

from placewise.tools.golden import corpus, plan, run
from placewise.tools.golden import diff as golden_diff


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m placewise.tools.golden", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="answer the corpus's queries over a set of packs")
    p.add_argument("out", type=Path, help="corpus to write (.jsonl.gz)")
    p.add_argument(
        "--packs",
        type=Path,
        default=os.environ.get("E2E_PACKS_DIR"),
        help="directory of <name>-<version> packs (default $E2E_PACKS_DIR); the newest of each",
    )
    p.add_argument(
        "--e2e-dir",
        type=Path,
        default=Path("tests/e2e"),
        help="the e2e tests, whose points and search cases are asked (default tests/e2e)",
    )
    p.add_argument(
        "--sets", default=",".join(plan.SETS), help=f"comma-separated subset of {','.join(plan.SETS)}"
    )
    p.add_argument("--uniform", type=int, default=1_000_000, help="uniform points (default 1,000,000)")
    p.add_argument("--seed", type=int, default=20261215, help="seed of the uniform points")
    p.add_argument("--borders", type=int, default=70_000, help="border samples (3 points each)")
    p.add_argument("--disputed", type=int, default=1000, help="disputed-area samples (3 points each)")
    p.add_argument("--queries-from", type=Path, help="ask exactly the queries of this corpus instead")
    p.add_argument(
        "--share-alike",
        action="store_true",
        help="opt in to share-alike (-sa, ODbL) packs (data.share_alike): without it they are left out",
    )
    p.add_argument("--workers", type=int, default=run.default_workers(), help="worker processes")

    d = sub.add_parser("diff", help="compare corpus B with corpus A")
    d.add_argument("a", type=Path)
    d.add_argument("b", type=Path)
    d.add_argument("--approved", type=Path, help="approved deviations (JSON), each with a reason")
    d.add_argument(
        "--rel-tol",
        type=float,
        default=golden_diff.REL_TOL,
        help=f"relative tolerance of computed measures (default {golden_diff.REL_TOL})",
    )
    d.add_argument("--release", action="store_true", help="fail on a deviation still pending approval")
    d.add_argument("--quiet", action="store_true", help="the summary only, not every difference")
    args = parser.parse_args(argv)  # fmt: skip
    return _run(args) if args.command == "run" else _diff(args)


def _run(args):
    if args.packs is None:
        sys.exit("--packs (or $E2E_PACKS_DIR) is required")
    packs = run.pack_dirs(args.packs, share_alike=args.share_alike)
    if args.queries_from:
        queries = plan.from_corpus(args.queries_from)
        settings = corpus.read(args.queries_from)[0]["args"]  # the same queries, so the same args
    else:
        sets = tuple(s for s in args.sets.split(",") if s)
        if unknown := sorted(set(sets) - set(plan.SETS)):
            sys.exit(f"unknown set(s): {', '.join(unknown)}")
        queries = plan.build(packs, args.e2e_dir, sets=sets, uniform=args.uniform, seed=args.seed,
                             borders=args.borders, disputed=args.disputed)  # fmt: skip
        settings = {"sets": list(sets), "uniform": args.uniform, "seed": args.seed, "borders": args.borders,
                    "disputed": args.disputed}  # fmt: skip
    header = run.header(packs, queries, settings)
    print(
        f"{header['queries']:,} queries over {header['data_version']}, {args.workers} workers",
        file=sys.stderr,
    )
    done, seconds = run.answer(
        packs, queries, args.out, header, workers=args.workers, share_alike=args.share_alike
    )
    print(f"wrote {args.out}: {done:,} records in {seconds:,.0f} s ({done / max(seconds, 1e-9):,.0f}/s)")
    print(f"sha256 {corpus.sha256(args.out)}")
    return 0


def _diff(args):
    deviations = golden_diff.load_deviations(args.approved) if args.approved else []
    out = (lambda line: None) if args.quiet else print
    report = golden_diff.diff(args.a, args.b, deviations, rel_tol=args.rel_tol, out=out)
    print(golden_diff.summary(report, deviations))
    pending = args.release and any(d.pending for d in deviations)
    return 1 if report.unapproved or pending else 0


if __name__ == "__main__":
    sys.exit(main())
