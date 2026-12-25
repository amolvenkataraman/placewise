"""A trial world pack from a published one, its land borders corrected (packbuild.borders).

    python -m packbuild.borders WORLD.pw --out DIR --origins DIR --packs PACK.pw... [--report FILE]

`--report` writes what moved and what was held back, for the decision record and the figures."""

import argparse
import json
import logging
import sys
from pathlib import Path

import shapely

from . import lines, repack


def report_json(report):
    """The report's borders as JSON-ready rows: labels and the ground, WKT to a metre."""

    def ground(g):
        return shapely.to_wkt(g, rounding_precision=5)

    name = report.labels
    return {
        "lines": {f"{name[i]}-{name[j]}": name[k] for (i, j), k in report.strips.taken.items()},
        "moved": [[name[n], name[c], ground(g)] for (n, c), g in report.moves.items()],
        "held": [[name[h.loser], name[h.gainer], h.reason, ground(h.ground)] for h in report.held],
        "undecided": [[name[i], name[j], ground(g)] for (i, j), g in report.strips.undecided.items()],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.borders", description=__doc__.split("\n")[0])
    parser.add_argument("world", type=Path, help="the world pack to correct, a .pw file")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--origins", type=Path, help="COD-AB's <iso3>_admin0.parquet files")
    parser.add_argument("--packs", type=Path, nargs="*", default=(), help="packs with official units")
    parser.add_argument("--report", type=Path, help="write what moved and what was held here (JSON)")
    parser.add_argument("--version", help="the version of the pack written (default: the world pack's)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / (f"world-{args.version}.pw" if args.version else args.world.name)
    if out.exists():  # the writer refuses to replace a pack, but only after ten minutes of work
        parser.error(f"{out} exists")
    report = repack.repack(args.world, out, lines.read(args.origins, args.packs), args.version)
    if args.report:
        args.report.write_text(json.dumps(report_json(report)), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
