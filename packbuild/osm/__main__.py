"""`python -m packbuild.osm PACK_DIR ...`: the OpenStreetMap study (placewise-data#10).

Builds the `-sa` and `-attr` study packs into --out (never released), measures them beside the
shipped packs over the study countries' cells, and writes placewise-data's
coverage/computed/osm-sa-study.json and .md. Every input comes from the archive
($PACKBUILD_ARCHIVE) as sources.lock.json pins it. Nothing is uploaded.
"""

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from placewise import __version__
from placewise.packs import open_pack

from .. import archive, datasets, languages
from ..coverage import grid
from ..fetch import DEFAULT_CACHE, fetch
from ..sources import SOURCES, url
from . import attr, measure, report, study

log = logging.getLogger("packbuild.osm")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.osm", description=__doc__.split("\n\n")[0])
    parser.add_argument("packs", nargs="*", type=Path, help="the shipped packs (world among them)")
    parser.add_argument("--out", type=Path, default=DEFAULT_CACHE / "osm-study", help="study packs folder")
    parser.add_argument("--data", type=Path, help="placewise-data checkout (default: beside datasets/)")
    parser.add_argument("--countries", help="comma-separated ISO alpha-2 codes (default: all the study's)")
    parser.add_argument("--block", type=int, default=2, help="cell size in grid cells (km); default 2")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache")
    parser.add_argument("--rules-only", action="store_true",
                        help="recompute only the rules and the summary from the study's JSON")  # fmt: skip
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    folder = (args.data or datasets.root().parent) / "coverage" / "computed"
    if args.rules_only:
        doc = json.loads((folder / "osm-sa-study.json").read_text(encoding="utf-8"))
        return _write(folder, doc)
    if not args.packs:
        parser.error("the shipped packs are needed (world among them)")
    if archive.root() is None:
        parser.error(f"set ${archive.ENV_ARCHIVE}: the study reads only archived, locked inputs")

    shipped = [open_pack(p) for p in args.packs]
    world = next(p for p in shipped if p.name == "world")
    wanted = set(args.countries.split(",")) if args.countries else None
    countries = [c for c in study.COUNTRIES if wanted is None or c.code in wanted]
    out = args.out / study.VERSION
    started = time.monotonic()

    osm_paths = {c.alpha3: out / f"{c.alpha3}-sa-{study.VERSION}" for c in countries}
    todo = [c for c in countries if not osm_paths[c.alpha3].exists()]
    if todo:
        built = study.build_osm_packs(out, world, args.cache_dir, todo, created="2026-12-15T00:00:00Z")
        log.info("built %d -sa study packs (%.0f s)", len(built), time.monotonic() - started)
    osm_paths = {a: p for a, p in osm_paths.items() if p.exists()}
    attr_paths = {}
    for c in countries:
        path = out / f"{c.alpha3}-attr-{study.VERSION}"
        if c.code in attr.ATTRIBUTION and not path.exists():
            attr.build_attr_packs(out, args.cache_dir, [c], created="2026-12-15T00:00:00Z")
        if path.exists():
            attr_paths[c.alpha3] = (path, {lvl: cls for lvl, _, cls in attr.ATTRIBUTION[c.code]})

    packs = [p for p in shipped if p.name in study.SHIPPED]
    packs += [open_pack(p) for p in osm_paths.values()] + [open_pack(p) for p, _ in attr_paths.values()]
    population = fetch(url(grid.SOURCE, grid.DOWNLOAD), args.cache_dir / grid.SOURCE, timeout=900)
    codes = [c.code for c in countries]
    boxes = measure.boxes(world, set(codes))
    cells = [b.subset(measure.within(b, boxes)) for b in grid.blocks(grid.open_grid(population), args.block)]
    cells = [b for b in cells if len(b)]
    n = sum(map(len, cells))
    log.info("%d cells in the study countries' boxes (%.0f s)", n, time.monotonic() - started)

    policy_dir = (args.data or datasets.root().parent) / "datasets" / languages.FOLDER
    if not (policy_dir / f"{languages.WORLD}.json").is_file():
        parser.error(f"no language policy at {policy_dir} (placewise-data's datasets/languages)")
    specs = measure.specs_for(osm_paths, attr_paths)
    countries_doc, _ = measure.measure(packs, specs, cells, codes, languages.Policy.load(policy_dir))
    agreement = measure.agreement(packs, cells)
    for code, doc in countries_doc.items():
        c = study.BY_CODE[code]
        doc.update(alpha3=c.alpha3, group=c.group, downloads=list(c.downloads),
                   osm_admin_levels=_osm_levels(osm_paths.get(c.alpha3)))  # fmt: skip

    sha, size = archive.digest(population)
    pop = SOURCES[grid.SOURCE]
    doc = {
        "schema": 1,
        "study": "amolvenkataraman/placewise-data#10",
        "generator": f"python -m packbuild.osm (placewise {__version__})",
        "packs": {p.name: p.version for p in packs},
        "inputs": {
            "population": {
                "source": grid.SOURCE,
                "file": Path(population).name,
                "sha256": sha,
                "size": size,
                "credit": pop.credit,
                "licence": pop.licence,
                "changes": grid.CHANGES,
            },
            "openstreetmap": _inputs(study.OSM, {d for c in countries for d in c.downloads}),
            "languages": {
                "dataset": f"placewise-data datasets/{languages.FOLDER}",
                "sha256": languages.digest(policy_dir),
                "licence": "CC-BY-4.0",
            },
        },
        "grid": {"block": args.block, "cells": int(n)},
        "definitions": {
            "shares": "packbuild/coverage/metrics.py: population_share and area_share, "
            "[population, land] per key",
            "keys": "<class>:<layer><level>:<language>; classes below; `*` any feature, `local` named in "
            "the place's local-use list (placewise-data's language policy: its admin-1's list, else its "
            "country's; OpenStreetMap's name=* counts as local, its name:en as English), `en` in English",
            "gain": report.__doc__.split("\n\n")[1],
            "agreement": "each reference unit paired with the OpenStreetMap unit holding most of its people, "
            "when that unit's people are likewise mostly in it (mutual best match); G (metrics.Agreement) is "
            "the share of the reference's population, land and cells whose OpenStreetMap unit is their "
            "reference unit's partner; matched_names_equal compares the paired units' local names (NFKC, "
            "case-folded)",
            "locality_reach_km": study.REACH_KM,
            "levels": "packbuild/osm/levels.py",
        },
        "classes": study.CLASSES,
        "countries": countries_doc,
        "agreement": agreement,
        "sa_packs": measure.sizes(osm_paths),
    }
    log.info("measured (%.0f s)", time.monotonic() - started)
    return _write(folder, doc)


def _write(folder, doc):
    doc["proposals"] = report.proposals(doc)
    doc["decision"] = report.decision_summary(doc)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "osm-sa-study.json").write_text(report.dumps(doc), encoding="utf-8")
    (folder / "osm-sa-study.md").write_text(report.markdown(doc), encoding="utf-8")
    log.info("wrote %s and .md", folder / "osm-sa-study.json")
    return 0


def _osm_levels(path):
    if path is None:
        return {}
    return open_pack(path).manifest.get("osm_admin_levels", {})


def _inputs(source, downloads):
    from .. import lockfile

    out = []
    for e in lockfile.load():
        if e["source"] == source and e["download"] in downloads:
            out.append({k: e.get(k) for k in ("download", "file", "url", "retrieved", "size", "sha256")})
    return sorted(out, key=lambda e: e["download"])


if __name__ == "__main__":
    sys.exit(main())
