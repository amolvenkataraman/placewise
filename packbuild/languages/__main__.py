"""python -m packbuild.languages check [--world-pack DIR] [--cldr] | seed [--all]"""

import argparse
import sys
from pathlib import Path

from . import WORLD, cldr_tag_problems, load, load_countries
from . import __doc__ as package_doc
from .check import check, world_pack_ids
from .cldr import cldr_files, read_cldr, seed


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.languages", description=package_doc.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="validate datasets/languages")
    c.add_argument("--world-pack", type=Path, help="a built world pack: check admin-1 and area ids")
    c.add_argument("--cldr", action="store_true", help="also check every tag against CLDR (locked copy)")
    s = sub.add_parser("seed", help="print CLDR's seed order beside the curated one")
    s.add_argument("--all", action="store_true", help="every country, not only those that differ")
    args = parser.parse_args(argv)

    world, countries = load(WORLD), load_countries()
    if args.command == "check":
        ids = world_pack_ids(args.world_pack) if args.world_pack else {}
        problems = check(world, countries, **ids)
        if args.cldr:
            _, likely = read_cldr(*cldr_files())
            problems += cldr_tag_problems(sorted(world["tags"]), likely)
        for p in problems:
            print(p)
        n = sum(len(d.get("subdivisions", {})) for d in countries.values())
        print(
            f"{len(world['countries'])} countries, {n} subdivisions in {len(countries)} files, "
            f"{len(world.get('areas', {}))} areas, {len(world['tags'])} tags: "
            + (f"{len(problems)} problems" if problems else "valid")
        )
        return 1 if problems else 0
    ti, likely = read_cldr(*cldr_files())
    seeded = seed(ti, likely)
    for code, entry in sorted(world["countries"].items()):
        curated, cldr = entry["languages"], seeded.get(code, [])
        if args.all or curated != cldr:
            mark = "=" if curated == cldr else "≠"
            print(f"{code} {mark} curated {' '.join(curated):<28} CLDR {' '.join(cldr) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
