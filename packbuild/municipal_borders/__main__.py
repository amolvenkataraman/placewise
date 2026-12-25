"""python -m packbuild.municipal_borders new|validate|check|build|places|countries
(packbuild/docs/municipal.md)."""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from ..fetch import DEFAULT_CACHE
from . import build
from . import record as rec
from .measure import check, places, suggest
from .survey import countries, draft


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.municipal_borders", description=__doc__)
    parser.add_argument("--records", type=Path, default=rec.FOLDER, help="folder of the records")
    parser.add_argument("--cache", type=Path, default=Path(DEFAULT_CACHE) / "municipal")
    parser.add_argument(
        "--packs",
        type=Path,
        default=os.environ.get("MUNICIPAL_PACKS"),
        help="folder of the published packs (default: $MUNICIPAL_PACKS)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("new", help="write a draft record from COD-AB and the published packs")
    p.add_argument("iso3")
    p.add_argument("--geoboundaries", nargs="*", default=[], metavar="ADM3", help="its levels to add")
    p.add_argument("--levels", nargs="*", type=int, default=[2, 3], help="COD-AB levels (default 2 3)")
    p = sub.add_parser("validate", help="check the records' form and licences")
    p.add_argument("iso3", nargs="*", help="default: every record")
    p = sub.add_parser("check", help="compare a record's levels and list what looks wrong")
    p.add_argument("iso3")
    p.add_argument("--out", type=Path, help="where to keep the full report (default: the cache)")
    p.add_argument("--rows", type=int, default=25, help="rows of each list to print")
    p.add_argument("--apply", action="store_true", help="put the suggestions in the record, to review")
    p.add_argument("--no-slivers", action="store_true", help="don't measure gaps and overlaps")
    p = sub.add_parser("build", help="write the packs of one or more records")
    p.add_argument("iso3", nargs="+")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--version", default=build.VERSION)
    sub.add_parser("places", help="fetch the localities of Overture's places, once for every country")
    p = sub.add_parser("countries", help="write the table of every country's candidate borders")
    p.add_argument("--codab", type=Path, required=True, help="unit counts of COD-AB's files (JSON)")
    p.add_argument("--geoboundaries", type=Path, required=True, help="geoBoundaries' metadata CSV")
    p.add_argument("--research", type=Path, required=True, help="placewise-data research/admin2-sources.md")
    p.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stderr)
    if args.command not in ("validate", "places") and not args.packs:
        parser.error("say where the published packs are: --packs, or $MUNICIPAL_PACKS")
    return globals()[f"_{args.command}"](args)


def _new(args):
    path = rec.path(args.iso3, args.records)
    if path.exists():
        print(f"{path} exists already", file=sys.stderr)
        return 1
    doc = draft.draft(args.iso3, args.cache, args.packs, args.geoboundaries, args.levels)
    path.parent.mkdir(parents=True, exist_ok=True)
    print(rec.save(doc, args.records))
    print("\n".join(draft.left_to_do(doc)))
    return 0


def _validate(args):
    bad = 0
    for iso3 in args.iso3 or sorted(p.stem for p in args.records.glob("*.json")):
        doc = json.loads(rec.path(iso3, args.records).read_text(encoding="utf-8"))
        found = rec.problems(doc, iso3) + [f"still to do: {t}" for t in draft.left_to_do(doc)]
        bad += bool(found)
        print(f"{iso3}: {doc.get('status')}" + "".join(f"\n  {p}" for p in found))
    return 1 if bad else 0


def _check(args):
    doc = rec.load(args.iso3, args.records)
    report = check.run(doc, args.cache, args.packs, not args.no_slivers)
    print(check.text(report, args.rows))
    if args.apply and doc["town"] in report["levels"]:
        rec.save(suggest.apply(doc, report["levels"][doc["town"]]), args.records)
    print(f"\nFull report: {check.save(report, args.out or args.cache / 'reports')}")
    return 0


def _build(args):
    docs = [rec.load(iso3, args.records) for iso3 in args.iso3]
    for path in build.run(docs, args.out, args.cache, args.packs, args.version):
        print(path)
    return 0


def _places(args):
    print(places.fetch(args.cache))
    return 0


def _countries(args):
    records = {d["iso3"]: d for d in rec.all_records(args.records)}
    table = countries.rows(args.codab, args.geoboundaries, args.research, args.packs, records)
    countries.write(args.out, table)
    print(f"{args.out}: {len(table)} countries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
