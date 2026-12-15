"""`python -m packbuild.localnames`: the names prototype (placewise#14).

    wikidata PACK_DIR ...          link the packs' features to Wikidata items and fetch the items'
                                   names into the archive (QLever, batched; once, unless --refresh)
    build PACK_DIR ... [--out DIR] the candidate names table of every feature (candidates.tsv.gz)
    report PACK_DIR ... [--out DIR] [--data PLACEWISE_DATA] [--block KM]
                                   conflicts, coverage (feature counts, and population-weighted
                                   with packbuild.coverage) and names-pack sizes from the table,
                                   into placewise-data's coverage/names/<version>.json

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
    b = sub.add_parser("build", help="write the candidate names table")
    b.add_argument("packs", nargs="+", type=Path)
    b.add_argument("--out", type=Path, default=DEFAULT_OUT)
    r = sub.add_parser("report", help="conflicts, coverage and sizes from the candidate table")
    r.add_argument("packs", nargs="+", type=Path)
    r.add_argument("--out", type=Path, default=DEFAULT_OUT)
    r.add_argument("--data", type=Path, help="placewise-data checkout (default: beside the datasets folder)")
    r.add_argument("--block", type=int, default=4, help="population cell size in km (default 4)")
    r.add_argument("--no-population", action="store_true", help="skip the population-weighted shares")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    from . import pipeline

    if args.command == "wikidata":
        folder = pipeline.fetch_wikidata(args.packs, refresh=args.refresh)
        print(f"archived {folder}; now run python -m packbuild.sources lock")
        return 0
    if args.command == "build":
        path = pipeline.build(args.packs, args.out)
        print(f"wrote {path}")
        return 0
    from .. import datasets

    data = args.data or datasets.root().parent
    for path in pipeline.report(
        args.packs, args.out, data, block=args.block, population=not args.no_population
    ):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
