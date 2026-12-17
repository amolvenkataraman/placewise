"""`python -m packbuild.localnames`: the names prototype (placewise#14).

    wikidata PACK_DIR ...          link the packs' features to Wikidata items and fetch the items'
                                   names into the archive (QLever, batched; once, unless --refresh)
    english PACK_DIR ... --candidates FILE
                                   look up, by name and place, the Wikidata items of the features
                                   the candidate table gives no English name (packbuild.localnames.
                                   english.nearby); lock, then build again
    build PACK_DIR ... [--out DIR] the candidate names table of every feature (candidates.tsv.gz)
    report PACK_DIR ... [--out DIR] [--data PLACEWISE_DATA] [--block KM]
                                   conflicts, coverage (feature counts, and population-weighted
                                   with packbuild.coverage) and names-pack sizes from the table,
                                   into placewise-data's coverage/names/<version>.json
    tables PACK_DIR ... [--out DIR] [--candidates FILE]
                                   the names tables: every feature's final entries, region and
                                   where they go (names-<version>.tsv.gz, packbuild.localnames.ship.tables)
    units --names FILE --index INDEX_V3 --out FILE [--search-from SCHEMA2_DIR] [--plan PLAN]
                                   measured names units for the planner, search indexes included
                                   (packbuild.localnames.ship.measure)
    packs --names FILE --plan PLAN --index INDEX_V3 --out DIR [--search-from SCHEMA2_DIR]
                                   the planned names packs, one .pw each
    english-diff RELEASE_DIR PACKS_DIR --out FILE
                                   every feature whose English name (languages=["en"]) differs
                                   from a release's, classed by the policy it follows
                                   (packbuild.localnames.english.diff)

Reads only archived, locked inputs ($PACKBUILD_ARCHIVE, sources.lock.json). Nothing is uploaded and
nothing it writes goes in a pack.
"""

import argparse
import logging
import sys
from pathlib import Path

DEFAULT_OUT = Path("~/.placewise/packbuild/out/localnames").expanduser()
log = logging.getLogger("packbuild.localnames")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.localnames", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("wikidata", help="fetch the Wikidata names of the packs' items into the archive")
    w.add_argument("packs", nargs="+", type=Path)
    w.add_argument("--refresh", action="store_true")
    e = sub.add_parser("english", help="fetch the name-and-place lookups for features without English")
    e.add_argument("packs", nargs="+", type=Path)
    e.add_argument("--candidates", type=Path, required=True)
    e.add_argument("--refresh", action="store_true")
    e.add_argument("--pause", type=float, help="seconds between QLever requests (default 1)")
    b = sub.add_parser("build", help="write the candidate names table")
    b.add_argument("packs", nargs="+", type=Path)
    b.add_argument("--out", type=Path, default=DEFAULT_OUT)
    r = sub.add_parser("report", help="conflicts, coverage and sizes from the candidate table")
    r.add_argument("packs", nargs="+", type=Path)
    r.add_argument("--out", type=Path, default=DEFAULT_OUT)
    r.add_argument("--data", type=Path, help="placewise-data checkout (default: beside the datasets folder)")
    r.add_argument("--block", type=int, default=4, help="population cell size in km (default 4)")
    r.add_argument("--no-population", action="store_true", help="skip the population-weighted shares")
    r.add_argument("--names", type=Path, help="the final names table: also measure what ships")
    t = sub.add_parser("tables", help="write the names tables (names-<version>.tsv.gz)")
    t.add_argument("packs", nargs="+", type=Path)
    t.add_argument("--out", type=Path, default=DEFAULT_OUT)
    t.add_argument("--candidates", type=Path, help="default: <out>/candidates.tsv.gz")
    t.add_argument("--data", type=Path, help="placewise-data checkout (default: beside the datasets folder)")
    u = sub.add_parser("units", help="measured names units for the planner")
    u.add_argument("--names", type=Path, required=True)
    u.add_argument("--index", type=Path, required=True, help="index-v3.json of the location packs")
    u.add_argument("--out", type=Path, required=True)
    u.add_argument("--threads", type=int, default=4)
    u.add_argument("--plan", type=Path, help="a plan from these units: measure each names pack as planned")
    u.add_argument(
        "--search-from", type=Path, help="the target packs as schema-2 directories: size the search indexes"
    )
    k = sub.add_parser("packs", help="write the planned names packs")
    k.add_argument("--names", type=Path, required=True)
    k.add_argument("--plan", type=Path, required=True)
    k.add_argument("--index", type=Path, required=True, help="index-v3.json of the location packs")
    k.add_argument("--out", type=Path, required=True)
    k.add_argument("--threads", type=int, default=4)
    k.add_argument(
        "--search-from", type=Path, help="the target packs as schema-2 directories: index names packs' names"
    )
    d = sub.add_parser("english-diff", help="English names that differ from a release's")
    d.add_argument("release", type=Path, help="the release's pack directories (schema 2) or .pw files")
    d.add_argument("now", type=Path, help="packs with names tables (names packs may be among them)")
    d.add_argument("--out", type=Path, required=True, help="the list (.tsv.gz)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.command == "english-diff":
        from .english import diff

        rows = diff.diff(diff.packs_in(args.release), diff.packs_in(args.now))
        diff.write(rows, args.out)
        for cls, by in sorted(diff.summary(rows).items()):
            print(f"{cls}: {sum(by.values())} ({', '.join(f'{k} {n}' for k, n in sorted(by.items()))})")
        print(f"{len(rows)} English names differ -> {args.out}")
        return 0
    if args.command == "tables":
        from .ship import tables

        cands = args.candidates or args.out / "candidates.tsv.gz"
        print(f"wrote {tables.build(args.packs, cands, args.out, args.data)}")
        return 0
    if args.command in ("units", "packs"):
        from .ship import measure, packs

        if args.command == "units":
            n = measure.write_units(
                args.names,
                args.index,
                args.out,
                threads=args.threads,
                search_from=args.search_from,
                plan=args.plan,
            )
            print(f"{n} names units -> {args.out}")
        else:
            for path in packs.write_packs(
                args.names,
                args.plan,
                args.index,
                args.out,
                threads=args.threads,
                search_from=args.search_from,
            ):
                print(f"wrote {path}")
        return 0
    from . import pipeline

    if args.command == "wikidata":
        folder = pipeline.fetch_wikidata(args.packs, refresh=args.refresh)
        print(f"archived {folder}; now run python -m packbuild.sources lock")
        return 0
    if args.command == "english":
        from .sources import wikidata

        try:
            folders = pipeline.fetch_english(
                args.packs, args.candidates, refresh=args.refresh, pause=args.pause
            )
        except wikidata.ThrottledError as err:
            print(f"{err}: stopped; the pages fetched are kept, run it again later to resume")
            return 75
        for folder in folders:
            print(f"archived {folder}")
        print("now run python -m packbuild.sources lock, then build again")
        return 0
    if args.command == "build":
        path = pipeline.build(args.packs, args.out)
        print(f"wrote {path}")
        return 0
    from .. import datasets

    data = args.data or datasets.root().parent
    for path in pipeline.report(
        args.packs, args.out, data, block=args.block, population=not args.no_population, names=args.names
    ):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
