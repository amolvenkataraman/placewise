"""The world-postal pack: GeoNames' postcode points for the countries outside the country packs
(packbuild.sources.geonames_postal; docs/postal.md), optional beside the world pack.

    uv run python -m packbuild.postal --version 2026.11   # out/world-postal-2026.11/

pack.json says `kind` postal and `covers` the alpha-2 codes of the countries it has points for,
so auto mode fetches it only for those countries (when postal is among data.auto_packs).

With --plan (packbuild.planner's plan-<version>.json), the packs the plan makes of world-postal's
units (`world-postal/<alpha-2>`) instead: jpn-postal, asia-postal ... and a world-postal pooling
the rest, each with every point of its countries (the engine answers from all of them).

    uv run python -m packbuild.postal --version 2026.12 --plan plan-2026.12.json \
        --previous ~/.placewise/data/world-postal-2026.11.1

--previous names the previous release's postal packs: each point keeps the id it had there
(docs/postal.md, "Ids"); a release build passes it.
"""

import argparse
import dataclasses
import datetime as dt
import json
import logging
from pathlib import Path

import numpy as np

from placewise.constants import postal as const
from placewise.constants.store import KIND_POSTAL

from . import names
from .fetch import DEFAULT_CACHE, add_keep_downloads, delete_downloads, fetch
from .layer import write_pack
from .sources import geonames_postal as gp
from .sources import url

log = logging.getLogger(__name__)

CACHE_FOLDER = "geonames-postal"  # beside the US postal file (packbuild.us)
DOWNLOAD = "postal_world"
INDEX_ONLY = ("codes",)  # the code and its compact form: only the name index needs them


def build_layers(cache_dir, refresh=False, previous=()):
    """[postal]: the GeoNames file fetched (or reused) in <cache_dir>/geonames-postal/; `previous`,
    the previous release's postal packs, whose ids the points keep (geonames_postal.postal_layer)."""
    archive = fetch(url(gp.SOURCE, DOWNLOAD), Path(cache_dir) / CACHE_FOLDER, refresh=refresh)
    points = gp.points(gp.read_rows(archive))
    before = gp.previous_ids(previous) if previous else None
    if before is not None:
        log.info("postal: ids of %d codes from %s", len(before), ", ".join(map(str, previous)))
    layer = gp.postal_layer(points, gp.reaches(points), before)
    primary = len(layer.columns["id"]) - int(layer.columns["secondary"].sum())
    log.info(
        "postal: %d points, %d codes, %d countries", len(points), primary, len(set(layer.columns["country"]))
    )
    return [layer]


def build(cache_dir, out_dir, version, refresh=False, previous=()):
    """Fetch the source, build the layer and write `<out_dir>/world-postal-<version>/`."""
    layers = build_layers(cache_dir, refresh=refresh, previous=previous)
    return _write(out_dir, const.PACK, version, layers[0], None)


def build_planned(cache_dir, out_dir, version, plan, refresh=False, previous=()):
    """Every pack `plan` (a plan-<version>.json path) makes of world-postal's units, written to
    `<out_dir>/<name>-<version>/`; their paths."""
    layer = build_layers(cache_dir, refresh=refresh, previous=previous)[0]
    packs = planned(plan)
    placed = {c for countries in packs.values() for c in (countries or ())}
    if None not in packs.values() and (left := sorted(set(layer.columns["country"]) - placed)):
        raise ValueError(
            f"{plan}: no pack for the postcodes of {', '.join(left)} (the plan was made from a coverage "
            "report without them: plan again from this build's)"
        )
    plan_packs = json.loads(Path(plan).read_text(encoding="utf-8"))["packs"]
    # the plan's requires and fallback, written into pack.json: they win over what a name says
    # (`per-postal` would otherwise need a `per` pack the plan doesn't make)
    links = {n: {k: plan_packs[n][k] for k in ("requires", "fallback") if k in plan_packs[n]} for n in packs}
    return [
        _write(out_dir, name, version, layer, countries, links[name]) for name, countries in packs.items()
    ]


def planned(plan_path):
    """{pack name: its countries} for the plan's packs of world-postal units (`world-postal/DE`);
    a pack holding the unsplit unit (`world-postal`) gets every country (None)."""
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    out = {}
    for name, pack in sorted(plan["packs"].items()):
        ours = [u for u in pack["units"] if u == const.PACK or u.startswith(f"{const.PACK}/")]
        if not ours:
            continue
        if other := sorted(set(pack["units"]) - set(ours)):
            raise ValueError(f"{name}: world-postal units pooled with data this step doesn't build: {other}")
        out[name] = None if const.PACK in ours else sorted(u.split("/", 1)[1] for u in ours)
    if not out:
        raise ValueError(f"{plan_path}: no pack of world-postal units")
    return out


def _write(out_dir, name, version, layer, countries, links=None):
    if countries is not None:
        keep = np.isin(np.asarray(layer.columns["country"]), countries)
        if missing := sorted(set(countries) - set(np.asarray(layer.columns["country"])[keep])):
            raise ValueError(f"{name}: no postcodes for {', '.join(missing)}")
        layer = _rows(layer, keep)
    about = {"kind": KIND_POSTAL, "covers": sorted(set(layer.columns["country"])), **(links or {})}
    index = names.for_pack(const.PACK, [layer])  # every postal pack's names are world-postal's spec
    return write_pack(Path(out_dir), name, version, [_without(layer, INDEX_ONLY)], names=index, about=about)


def _rows(layer, keep):
    """`layer`'s rows where `keep` (ids stay as built: a code's :2, :3 ... count within its country)."""
    cols = {k: (v[keep] if isinstance(v, np.ndarray) else [x for x, k2 in zip(v, keep, strict=True) if k2])
            for k, v in layer.columns.items()}  # fmt: skip
    extra = {f: getattr(layer, f)[keep] for f in ("lat", "lon") if getattr(layer, f, None) is not None}
    return dataclasses.replace(layer, columns=cols, **extra)


def _without(layer, columns):
    """`layer` less `columns` (read by the name index at build time, not by lookups)."""
    keep = {k: v for k, v in layer.columns.items() if k not in columns}
    return dataclasses.replace(layer, columns=keep, types={k: t for k, t in layer.types.items() if k in keep})


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.postal", description=__doc__.split("\n")[0])
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache")
    parser.add_argument("--out", type=Path, default=DEFAULT_CACHE / "out", help="output directory")
    parser.add_argument("--version", default=dt.date.today().strftime("%Y.%m"), help="CalVer, e.g. 2026.11")
    parser.add_argument("--refresh", action="store_true", help="download the source again")
    parser.add_argument("--plan", type=Path, help="plan-<version>.json: the packs it makes of world-postal")
    parser.add_argument(
        "--previous",
        type=Path,
        nargs="+",
        default=(),
        help="the previous release's postal packs (world-postal-2026.11.1/, *-postal-<version>.pw): "
        "each point keeps its id there",
    )
    add_keep_downloads(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.plan:
        built = build_planned(
            args.cache_dir, args.out, args.version, args.plan, refresh=args.refresh, previous=args.previous
        )
        for path in built:
            print(path)
    else:
        print(build(args.cache_dir, args.out, args.version, refresh=args.refresh, previous=args.previous))
    delete_downloads(args)  # the raw download, once the pack is written


if __name__ == "__main__":
    main()
