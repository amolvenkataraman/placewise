"""`python -m packbuild.admin2 PACK ...`: the admin 2 sources study (placewise-data#9).

PACK: the world pack, the usa and can packs and the ind pack with India Post's districts. Builds
the study packs into --out (never released), measures every class over the world's cells and
writes placewise-data's coverage/computed/admin2-sources.json and .md. Every input comes from the
archive ($PACKBUILD_ARCHIVE) as sources.lock.json pins it. Nothing is uploaded.
"""

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from placewise import __version__
from placewise.constants.countries.countries import BY_ALPHA2
from placewise.packs import open_pack

from .. import archive, datasets, languages
from ..coverage import grid
from ..coverage import layers as cov_layers
from ..coverage.compute import Coverage
from ..fetch import DEFAULT_CACHE, fetch
from ..sources import SOURCES, url
from . import candidates as cand
from . import report, study

log = logging.getLogger("packbuild.admin2")
LANGS = (cov_layers.ANY, cov_layers.LOCAL)


def specs_for(packs):
    """{"<pack>/<layer>": Spec}: the candidate layers in keys of their class; every other layer is
    counted by features only, so it costs nothing on the cells."""
    out = {}
    for pack in packs:
        for layer in pack:
            name = f"{pack.name}/{layer.name}"
            names = {f: f.removeprefix("name_") for f in layer.fields if f.startswith("name_")}
            if name in cand.SHIPPED:
                names = {"name": cov_layers.EN}
                out[name] = cov_layers.Spec(f"{cand.NATIONAL}:{cov_layers.ADMIN}", 2, names)
            elif pack.name == "a2-national":
                out[name] = cov_layers.Spec(f"{cand.NATIONAL}:{cov_layers.ADMIN}", 2, names)
            elif pack.name in ("a2-codab", "a2-geoboundaries"):
                out[name] = cov_layers.Spec(f"{layer.name}:{cov_layers.ADMIN}", 2, names)
            else:
                base = cov_layers.spec(pack.name, layer)
                out[name] = cov_layers.Spec(base.layer, base.level, base.names, base.reach_km, spatial=False)
    return out


def keys_of(name, spec, language):
    cls, sep, base = spec.layer.partition(":")
    if not sep or cls not in cand.UNIONS:
        return [(spec.layer, spec.level, language)]
    return [(f"{u}:{base}", spec.level, language) for u in (cls, *cand.UNIONS[cls])]


def _r(v):
    return None if v is None else round(float(v), 4)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.admin2", description=__doc__.split("\n\n")[0])
    parser.add_argument("packs", nargs="*", type=Path, help="world, usa, can and ind packs")
    parser.add_argument("--out", type=Path, default=DEFAULT_CACHE / "admin2-study", help="study packs folder")
    parser.add_argument("--data", type=Path, help="placewise-data checkout (default: beside datasets/)")
    parser.add_argument("--block", type=int, default=2, help="cell size in grid cells (km); default 2")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache")
    parser.add_argument("--report-only", action="store_true", help="rewrite the .md from the JSON")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    data = args.data or datasets.root().parent
    folder = data / "coverage" / "computed"
    if args.report_only:
        doc = json.loads((folder / "admin2-sources.json").read_text(encoding="utf-8"))
        return _write(folder, doc)
    if not args.packs:
        parser.error("the world, usa, can and ind packs are needed")
    if archive.root() is None:
        parser.error(f"set ${archive.ENV_ARCHIVE}: the study reads only archived, locked inputs")
    started = time.monotonic()

    metadata = study.archived(study.CODAB_SOURCE, study.CODAB_METADATA, args.cache_dir)
    with_admin2 = study.codab_admin2(args.cache_dir)
    codab = {a: v for a, v in cand.codab_classes(metadata).items() if a in with_admin2}
    membership = cand.members(codab)
    paths = study.build(args.out / study.VERSION, args.cache_dir, {a: c for a, (c, _) in codab.items()})
    log.info("study packs ready (%.0f s)", time.monotonic() - started)

    packs = [open_pack(p) for p in args.packs] + [open_pack(p) for p in paths]
    policy_dir = data / "datasets" / languages.FOLDER
    cov = Coverage(
        packs, views=[], policy=languages.Policy.load(policy_dir), specs=specs_for(packs), keys_of=keys_of
    )
    cov.references = []  # no reference agreement: the shipped layers are measured as candidates only
    population = fetch(url(grid.SOURCE, grid.DOWNLOAD), args.cache_dir / grid.SOURCE, timeout=900)
    cov.run(grid.blocks(grid.open_grid(population), args.block))
    pop, area = cov.pop[cov.views[0]], cov.area[cov.views[0]]
    ps, as_ = pop.shares(), area.shares()
    index = {k: i for i, k in enumerate(cov.keys)}

    def pair(g, key):
        i = index.get(key)
        return [_r(ps[g, i]), _r(as_[g, i])] if i is not None else [0.0, 0.0]

    countries = {}
    for g, code in enumerate(cov.codes):
        c = BY_ALPHA2.get(code)
        alpha3 = c.alpha3 if c is not None else code
        cls, source = cand.choose(alpha3, membership)
        shares = {
            f"{k}:{lang}": pair(g, (f"{k}:{cov_layers.ADMIN}", 2, lang)) for k in cand.KEYS for lang in LANGS
        }
        countries[code] = {
            "alpha3": alpha3,
            "name": c.name if c is not None else code,
            "population": round(float(pop.total[g])),
            "land_km2": round(float(area.total[g]), 1),
            "chosen": {
                "class": cls,
                "source": source,
                "licence": cand.SOURCE_LICENCES.get(source),
                "share": shares[f"{cls}:*"] if cls else [0.0, 0.0],
                "local": shares[f"{cls}:local"] if cls else [0.0, 0.0],
            },
            "codab_upstream": codab.get(alpha3, (None, None))[1],
            "candidates": sorted(k for k, m in membership.items() if alpha3 in m),
            "shares": shares,
        }
    total_pop, present = pop.world()
    total_area, present_area = area.world()
    world = {
        f"{k}:{lang}": [_r(present[index[key]] / total_pop), _r(present_area[index[key]] / total_area)]
        for k in cand.KEYS
        for lang in LANGS
        if (key := (f"{k}:{cov_layers.ADMIN}", 2, lang)) in index
    }
    chosen_people = sum(c["population"] * (c["chosen"]["share"][0] or 0) for c in countries.values())
    chosen_land = sum(c["land_km2"] * (c["chosen"]["share"][1] or 0) for c in countries.values())
    world["chosen:*"] = [_r(chosen_people / total_pop), _r(chosen_land / total_area)]
    attr_people = sum(
        c["population"] * (c["chosen"]["share"][0] or 0)
        for c in countries.values()
        if c["chosen"]["class"] in (cand.NATIONAL, cand.CODAB, cand.GEOBOUNDARIES)
    )
    world["chosen-unblocked:*"] = [_r(attr_people / total_pop), None]

    sha, size = archive.digest(population)
    src = SOURCES[grid.SOURCE]
    doc = {
        "schema": 1,
        "study": "amolvenkataraman/placewise-data#9",
        "generator": f"python -m packbuild.admin2 (placewise {__version__})",
        "packs": {p.name: p.version for p in packs},
        "inputs": {
            "population": {
                "source": grid.SOURCE,
                "file": Path(population).name,
                "sha256": sha,
                "size": size,
                "credit": src.credit,
                "licence": src.licence,
                "changes": grid.CHANGES,
            },
            "languages": {
                "dataset": f"placewise-data datasets/{languages.FOLDER}",
                "sha256": languages.digest(policy_dir),
                "licence": "CC-BY-4.0",
            },
        },
        "grid": {"block": args.block, "cells": int(cov.cells)},
        "definitions": {
            "shares": "packbuild/coverage/metrics.py: [population share, land share] of the key, de facto",
            "keys": "<class>:<language>; `*` any unit, `local` a unit named in its place's local-use list",
            "classes": cand.CLASSES,
            "unions": {
                "attr": "national, codab or geoboundaries",
                "attr+blocked": "attr or blocked",
                "all": "any class, refused included",
            },
            "choice": f"a country's chosen source is the first class it has in {list(cand.CHOICE)}",
            "chosen": "the world share answered by each country's chosen source (sum over countries); "
            "chosen-unblocked counts only national, codab and geoboundaries choices",
        },
        "world": {"population": round(total_pop), "land_km2": round(total_area, 1), "shares": world},
        "units": study.unit_counts(paths),
        "countries": dict(sorted(countries.items(), key=lambda kv: -kv[1]["population"])),
    }
    log.info("measured (%.0f s)", time.monotonic() - started)
    return _write(folder, doc)


def _write(folder, doc):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "admin2-sources.json").write_text(cand.dumps(doc), encoding="utf-8")
    (folder / "admin2-sources.md").write_text(report.markdown(doc), encoding="utf-8")
    log.info("wrote %s and .md", folder / "admin2-sources.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
