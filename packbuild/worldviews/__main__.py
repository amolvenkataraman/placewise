"""python -m packbuild.worldviews check [--world-pack DIR [--water-pack DIR]] [--register PATH] | drift"""

import argparse
import sys
from pathlib import Path

from . import PackIds, Register, check, constants_drift, load
from . import __doc__ as package_doc


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.worldviews", description=package_doc.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="validate datasets/worldviews and datasets/names/overrides.json")
    c.add_argument(
        "--world-pack", type=Path, help="a built world pack: check ids and Natural Earth's columns"
    )
    c.add_argument("--water-pack", type=Path, help="a built world-water pack: check water ids")
    c.add_argument("--register", type=Path, help="decisions/index.json (default: beside the datasets)")
    d = sub.add_parser("drift", help="where placewise.constants.worldviews and the dataset disagree")
    d.add_argument("--world-pack", type=Path, required=True, help="a built world pack (area names to ids)")
    args = parser.parse_args(argv)

    docs = load()
    if args.command == "drift":
        packs = PackIds.read(args.world_pack)
        for table, key, today, data in constants_drift(docs, {r["name"]: i for i, r in packs.areas.items()}):
            print(f"{table} {key}: today {today}, dataset {data}")
        return 0
    if args.water_pack and not args.world_pack:
        parser.error("--water-pack needs --world-pack")
    packs = PackIds.read(args.world_pack, args.water_pack) if args.world_pack else None
    problems = check(docs, Register.load(args.register), packs)
    for p in problems:
        print(p)
    counts = ", ".join(
        f"{len(docs[k][f])} {k}"
        for k, f in (
            ("areas", "areas"),
            ("units", "units"),
            ("subdivisions", "subdivisions"),
            ("names", "names"),
            ("maritime", "disputes"),
            ("overrides", "overrides"),
        )
    )
    print(f"{counts}: " + (f"{len(problems)} problems" if problems else "valid"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
