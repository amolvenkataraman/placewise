"""python -m packbuild.state_borders validate|draft|build|check (packbuild/docs/states.md)."""

import argparse
import logging
import os
import sys
from pathlib import Path

from ..fetch import DEFAULT_CACHE
from . import build, check, draft, match
from . import record as rec


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.state_borders", description=__doc__)
    parser.add_argument("--records", type=Path, default=rec.FOLDER, help="folder of the records")
    parser.add_argument("--cache", type=Path, default=Path(DEFAULT_CACHE) / "municipal")
    parser.add_argument(
        "--packs",
        type=Path,
        default=os.environ.get("MUNICIPAL_PACKS"),
        help="folder of the published packs (default: $MUNICIPAL_PACKS)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate", help="check the records' form and licences")
    p.add_argument("iso3", nargs="*", help="default: every record")
    p = sub.add_parser("draft", help="give each state of a record the world admin1 it overlaps")
    p.add_argument("iso3")
    p = sub.add_parser("build", help="write the packs of one or more records")
    p.add_argument("iso3", nargs="+")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--version", default=build.VERSION)
    p = sub.add_parser("check", help="who changes state with a built pack, and what GeoNames says")
    p.add_argument("iso3", nargs="+")
    p.add_argument("--built", type=Path, required=True, help="folder of the built packs")
    p.add_argument("--rows", type=int, default=8)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stderr)
    if args.command != "validate" and not args.packs:
        parser.error("say where the published packs are: --packs, or $MUNICIPAL_PACKS")
    return globals()[f"_{args.command}"](args)


def _validate(args):
    for iso3 in args.iso3 or sorted(p.stem for p in args.records.glob("*.json")):
        doc = rec.load(iso3, args.records)
        print(f"{iso3}: {doc['status']}, {len(doc['states'])} states")
    return 0


def _draft(args):
    import json

    doc = json.loads(rec.path(args.iso3, args.records).read_text(encoding="utf-8"))
    doc, left = draft.fill(doc, args.cache, args.packs)
    rec.save(doc, args.records)
    for key, name, most in left:
        shares = ", ".join(f"{i or 'no admin1'} {x.of_state:.0%} ({x.of_admin1:.0%} of it)" for i, x in most)
        print(f"{key} {name}: {shares}")
    _, _, pairs, admin1 = draft.overlap(doc, args.cache, args.packs)
    print("\n".join(match.problems(doc, pairs, [str(i) for i in admin1.column("id")])))
    return 0


def _build(args):
    docs = [rec.load(c, args.records) for c in args.iso3]
    for path in build.run(docs, args.out, args.cache, args.packs, args.version):
        print(path)
    return 0


def _check(args):
    for iso3 in args.iso3:
        pack = sorted(args.built.glob(f"{iso3.lower()}-states-*.pw"))[-1]
        report = check.run(iso3, pack, args.cache, args.packs)
        check.write(report, args.cache)
        print("\n".join(check.lines(report, args.rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
