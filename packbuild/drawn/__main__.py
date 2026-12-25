"""python -m packbuild.drawn: borders inferred from open addresses and places (packbuild/docs/drawn.md).

    extract  the rows of Overture that name a town or postcode, one evidence file per country
    draw     a pack of drawn towns (or postcode areas) from evidence files
    measure  the same with whole blocks withheld: how right the drawn borders are where they saw nothing

`draw` and `measure` read only the evidence files they are given, so a tester can hand in evidence with
its own blocks removed.
"""

import argparse
import json
import logging
from pathlib import Path

import numpy as np

from placewise.packs import open_pack

from . import draw, measure, packs
from .map import blocks
from .map import cells as cl
from .names import gazetteer, higher
from .sources import evidence as ev
from .sources import overture, population

log = logging.getLogger(__name__)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.drawn", description=__doc__.split("\n")[0])
    parser.add_argument("--world", required=True, help="the world pack (.pw)")
    parser.add_argument("--cache", required=True, type=Path, help="a folder for downloads kept between runs")
    parser.add_argument("--box", help="west,south,east,north; default: around the country's cities")
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract")
    extract.add_argument("theme", choices=("places", "addresses"))
    extract.add_argument("country")
    extract.add_argument("out", type=Path)
    extract.add_argument(
        "--also", action="append", default=[], help="a dataset whose analysis is accepted since"
    )
    for name in ("draw", "measure"):
        command = commands.add_parser(name)
        command.add_argument("country", help="alpha-2")
        command.add_argument("evidence", nargs="+", type=Path)
        command.add_argument("--what", choices=tuple(packs.LAYERS), default="towns")
        command.add_argument("--higher", help="PACK.pw:layer[:column] whose borders no drawn one crosses")
        command.add_argument(
            "--countryside",
            choices=("names", "words"),
            help="names: a town's name counts only inside its core; words: only texts that say sub-district",
        )
        command.add_argument("--code-length", type=int, help="postcodes: draw areas of this many characters")
        command.add_argument("--target", type=float, default=draw.threshold.TARGET)
        command.add_argument("--out", type=Path, required=True, help="a folder (draw) or a .json (measure)")
        command.add_argument("--fold", type=int, default=measure.TEST, choices=(1, 4, 5, 6, 7, 8, 9),
                             help="measure: the fold of blocks to test on")  # fmt: skip
        command.add_argument("--polygons", action="store_true", help="draw: write parquet polygons, no pack")
        command.add_argument("--today", nargs="+", help="measure: released packs to ask at the same points")
        command.add_argument("--name", help="the pack's name; default <country>-<what>")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return {"extract": _extract, "draw": _draw, "measure": _measure}[args.command](args)


def _box(args, towns):
    if args.box:
        return tuple(float(v) for v in args.box.split(","))
    return (float(towns.lon.min()) - 1, float(towns.lat.min()) - 1, float(towns.lon.max()) + 1,
            float(towns.lat.max()) + 1)  # fmt: skip


def _extract(args):
    towns = gazetteer.load(open_pack(args.world), args.country)
    table = overture.read(args.theme, args.country, _box(args, towns), args.cache, also=frozenset(args.also))
    log.info("%d rows to %s", len(table), ev.write(args.out, table))
    return 0


def _ready(args):
    world = open_pack(args.world)
    towns = gazetteer.load(world, args.country)
    part = higher.open_higher(world, args.country, args.higher)
    p = draw.points(args.evidence, towns, args.what, part, args.code_length, args.countryside)
    if not len(p.lat):
        raise SystemExit("no point of the evidence names a unit")
    squares = population.of_country(world, args.country, _box(args, towns), args.cache)
    grid = cl.Grid.at(float(np.median(p.lat)))
    return p, part, squares, grid, lambda row: packs.unit_id(args.country, args.what, p.units, row)


def _draw(args):
    name = args.name or f"{args.country.lower()}-{args.what}"
    if not args.polygons and (made := packs.path(args.out, name, packs.VERSION)).exists():
        raise SystemExit(f"{made} is there already: draw into an empty folder")
    p, part, squares, grid, ids = _ready(args)
    table, sample = draw.learn(p, squares, target=args.target)
    drawing = draw.draw(p, table, sample, grid, part, ids)
    if not drawing.features:
        log.info("nothing reaches the threshold: no pack")
        return 1
    if args.polygons:
        names = None
        if args.what == draw.TOWNS:
            names = gazetteer.load(open_pack(args.world), args.country).names_by_id()
        path = args.out / f"{args.what}.parquet"
        log.info("%s", packs.write_polygons(path, drawing, args.country, args.what, names))
        return 0
    layer = packs.layer(drawing, args.country, args.what, part.sources)
    share, people = measure.covered(drawing, squares)
    about = {
        "country": args.country,
        "threshold": round(float(table.cut), 4),
        "people_covered": round(share, 4),
    }
    inputs = packs.inputs(args.country, args.evidence, population.kept(args.country, args.cache))
    log.info("%s", packs.write(args.out, name, packs.VERSION, [layer], inputs, about))
    log.info("%d units, %.1f%% of %.1f M people", len(layer.features), 100 * share, people / 1e6)
    return 0


def _measure(args):
    p, part, squares, grid, ids = _ready(args)
    out = {
        "country": args.country,
        "what": args.what,
        "points": len(p.lat),
        "target": args.target,
        "fold": args.fold,
        "tests": [],
    }
    for size in blocks.SIZES_KM:
        tested, drawing = measure.test(p, squares, grid, part, ids, size, args.target, args.fold)
        right = tested.town == p.names[tested.rows]
        result = measure.summary(tested, right)
        result["range"] = measure.spread(tested, right, p.lat[tested.rows], p.lon[tested.rows])
        result["people_covered"] = round(measure.covered(drawing, squares)[0], 4)
        result["units"], result["cut"] = len(drawing.features), round(float(drawing.table.cut), 4)
        if args.today:
            some = measure.sample(tested)
            today = measure.released(args.today, p, some, args.what)
            result["today"] = measure.summary(some, some.town == p.names[some.rows], today)
        out["tests"].append(result)
        log.info("%s", json.dumps(result))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
