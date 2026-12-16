"""`python -m packbuild.osm.sa`: OpenStreetMap's admin levels as the share-alike `-sa` packs
(placewise-data#10; the maintainer's decision of 2026-12-16, placewise-data research/osm-sa-study.md
"Decision").

Which levels of which countries ship is `SHIP`, the moderate rule over the attribution-only sources
as they stand (packbuild.osm.report.decided recomputes it from the study's JSON; a test holds the
two together). Every unit comes straight from the archived, locked country extracts
(packbuild.osm.extract's cut of them), never from the study packs:

1. `prepare`: per shipped country, its OpenStreetMap units at each shipped level
   (packbuild.osm.levels), each given to the country the world pack answers de facto at a point
   inside it (as the study did), simplified at `--tolerance-m`; a unit OpenStreetMap tags
   `claimed_by` another country is left out (Crimea's Ukrainian raions in Russia's extract: the
   world pack answers Crimea as Russia de facto, decision 0014, so its Russian municipal units
   answer there and the worldview tables keep them out of every view that reports Ukraine); a
   level's stand-ins (levels.FILL: the federal cities' okrugs, which have no level-6 unit) are added
   where no unit of the level holds them;
2. `measure`: each country alone as a schema-3 file, giving `measurements-sa.json`, a unit
   `sa/<ISO2>` per country (`share_alike`, requires `world`), for packbuild.planner;
3. `assemble`: each planned share-alike pack (`<alpha3>-sa`, or a pool of whole countries) as a
   schema-2 pack with an `admin2` and/or `admin3` layer, converted to `<name>-<version>.pw`.

Licence (placewise-data research/licences/ODbL-1.0.md, "How ODbL applies to placewise"): a `-sa`
pack holds OpenStreetMap data only (plus placewise's own structure: ids, the country code, the
name index), never shares a file with attribution-only data, carries `licence`, `attribution`,
`notice` and `share_alike` in its manifest (index-v3.json republishes them), requires `world` and is
never anyone's `fallback`. Clients use it only when `data.share_alike` is set.
"""

import argparse
import json
import logging
import pickle
import sys
import time
from pathlib import Path

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA2

from .. import lockfile
from ..admin2 import packs as a2
from ..admin2 import units as read
from ..fetch import DEFAULT_CACHE
from . import extract, levels, study

log = logging.getLogger("packbuild.osm.sa")
VERSION = "2026.12"
OSM = study.OSM
TOLERANCE_M = a2.TOLERANCE_M  # as the attribution-only admin 2 packs (#25)
# country (ISO alpha-2) -> placewise admin levels shipped from OpenStreetMap: the moderate rule over
# attr+blocked (COD-AB CHN/CUB/MAR/TJK signed off 2026-12-16), Taiwan left out (NLSC, the twn pack),
# and India's admin 2 added by the maintainer's decision (the 56 districts India Post lacks)
SHIP = {
    "AL": (2, 3), "CN": (3,), "DZ": (2, 3), "HK": (2,), "IL": (2, 3), "IN": (2, 3), "IR": (2, 3),
    "JO": (2, 3), "MA": (3,), "MO": (2,), "NI": (2,), "RU": (2,), "XK": (2,),
}  # fmt: skip
LICENCE = "ODbL-1.0"
ABOUT = {
    "kind": "country",
    "requires": ["world"],
    "fallback": [],
    "share_alike": True,
    "licence": LICENCE,
    "licence_url": "https://opendatacommons.org/licenses/odbl/1-0/",
    "attribution": "© OpenStreetMap contributors",
    "copyright": "https://www.openstreetmap.org/copyright",
    "notice": "Contains information from OpenStreetMap, which is made available here under the Open "
    "Database License (ODbL).",
    "offer": "This pack is the whole Derivative Database, offered free with the release it is "
    "published in; the method is placewise's packbuild/osm/sa.py at the release's code commit "
    "with sources.lock.json's extracts (ODbL 4.6).",
}


def layer_name(level):
    return f"admin{level}"


def unit_layers(code):
    """(placewise level, OSM admin_level) shipped for a country, from SHIP and levels.LEVELS."""
    return [(lv, levels.LEVELS[code][lv]) for lv in SHIP[code]]


# --- prepare ---------------------------------------------------------------------------------------


def claimed_elsewhere(tags, code):
    """Whether OpenStreetMap tags the unit as claimed by a country other than `code`."""
    claimed = {c.strip().upper() for c in tags.get("claimed_by", "").split(";") if c.strip()}
    return bool(claimed) and code not in claimed


def read_areas(codes, world, cache_dir):
    """{code: {OSM admin_level: [Area]}} of the shipped levels (and their stand-ins) of `codes`."""
    where = study.Countries(world)
    # the shipped levels' admin_levels, and the stand-ins of shipped levels only
    want = {}
    for c in codes:
        fills = {o for lv, o in levels.FILL.get(c, {}).items() if lv in SHIP[c]}
        want[c] = {o for _, o in unit_layers(c)} | fills
    out = {c: {o: {} for o in want[c]} for c in codes}
    downloads = sorted({d for c in codes for d in study.BY_CODE[c].downloads})
    dropped = {}
    for d in downloads:
        areas, _ = extract.read(study.cut_of(d, cache_dir))
        areas = [a for a in areas if any(a.level in want[c] for c in codes)]
        if not areas:
            continue
        reps = np.array([extract.representative_point(a.polygons) for a in areas])
        found = where.at(reps[:, 1], reps[:, 0])
        for a, code in zip(areas, found, strict=True):
            if code not in out or a.level not in out[code]:
                continue
            if claimed_elsewhere(a.tags, code):
                dropped.setdefault(code, []).append(a.tags.get("name", str(a.osm_id)))
                continue
            out[code][a.level][a.osm_id] = a
    for code, names in sorted(dropped.items()):
        log.info("%s: left out %d units claimed by another country (claimed_by): %s", code, len(names),
                 ", ".join(sorted(names)[:12]) + (" ..." if len(names) > 12 else ""))  # fmt: skip
    return {
        c: {o: sorted(v.values(), key=lambda a: a.osm_id) for o, v in lv.items()} for c, lv in out.items()
    }


def units_of(code, level, areas):
    """read.Unit objects of a country's placewise `level`: the mapped admin_level's units, then
    each stand-in (levels.FILL) whose representative point no mapped unit holds."""
    osm_level = levels.LEVELS[code][level]
    mapped = areas.get(osm_level, [])
    chosen = list(mapped)
    fill = levels.FILL.get(code, {}).get(level)
    if fill is not None:
        for a in areas.get(fill, []):
            lon, lat = extract.representative_point(a.polygons)
            if not any(_holds(m.polygons, lon, lat) for m in mapped):
                chosen.append(a)
    out = []
    for a in chosen:
        local, en = a.tags.get("name", ""), a.tags.get("name:en", "")
        names = {k: v for k, v in (("en", en), ("und", local)) if v}
        if not names:
            continue  # an unnamed unit answers nothing useful
        out.append(read.Unit(f"osm:r{a.osm_id}", names, a.polygons, code))
    return out


def _holds(polygons, lon, lat):
    """Whether (lon, lat) is inside a multipolygon of (n, 2) (lon, lat) rings, shell first (even-odd)."""
    for poly in polygons:
        if not (poly[0][:, 0].min() <= lon <= poly[0][:, 0].max()):
            continue
        if not (poly[0][:, 1].min() <= lat <= poly[0][:, 1].max()):
            continue
        inside = False
        for ring in poly:
            a, b = ring[:-1], ring[1:]
            cross = (a[:, 1] > lat) != (b[:, 1] > lat)
            x = a[cross, 0] + (lat - a[cross, 1]) * (b[cross, 0] - a[cross, 0]) / (b[cross, 1] - a[cross, 1])
            inside ^= bool(np.count_nonzero(x > lon) % 2)
        if inside:
            return True
    return False


def step_prepare(work, world, cache_dir, tolerance_m, only=None):
    """`prepared/<ISO2>.pkl`: ({level: read.Country}, {level: features}) per shipped country."""
    folder = Path(work) / "prepared"
    folder.mkdir(parents=True, exist_ok=True)
    codes = [c for c in sorted(SHIP) if (not only or c in only) and not (folder / f"{c}.pkl").exists()]
    if not codes:
        return
    lockfile.reset()
    areas = read_areas(codes, world, cache_dir)
    inputs = [dict(r) for r in lockfile.read() if r["source"] == OSM]
    for code in codes:
        alpha3 = study.BY_CODE[code].alpha3.upper()
        mine = set(study.BY_CODE[code].downloads)  # the registry's download ids: the files' folders
        recs = [{**r, "parts": [code]} for r in inputs if r["file"].split("/")[0] in mine]
        by_level = {}
        for level, _ in unit_layers(code):
            c = read.Country(code, alpha3, read.OSM, OSM, units_of(code, level, areas[code]), recs)
            fs = a2.prepare_features(c, tolerance_m)
            c.units = [read.Unit(u.id, u.names, None, u.country, u.type) for u in c.units]
            by_level[level] = (c, fs)
            log.info("prepared %s admin %d: %d units", code, level, len(c.units))
        with open(folder / f"{code}.pkl", "wb") as f:
            pickle.dump(by_level, f, protocol=pickle.HIGHEST_PROTOCOL)


def load(work, code):
    with open(Path(work) / "prepared" / f"{code}.pkl", "rb") as f:
        return pickle.load(f)


def prepared(work):
    return sorted(p.stem for p in (Path(work) / "prepared").glob("*.pkl"))


# --- packs -----------------------------------------------------------------------------------------


def pack_layers(members):
    """The `admin2`/`admin3` layers of a pack of `members` ([{level: (Country, features)}]), and
    their name index specs (kind admin2 / admin3)."""
    layers, specs = [], []
    for level in (2, 3):
        got = [m[level] for m in members if level in m]
        if not got:
            continue
        layer = a2.layer_data([c for c, _ in got], name=layer_name(level), prepared=got)
        layers.append(layer)
        specs.append(a2.name_spec(layer, kind=layer_name(level)))
    return layers, specs


def about(covers):
    return {**ABOUT, "covers": sorted(covers)}


def write(out, name, version, members):
    layers, specs = pack_layers(members)
    inputs = [r for m in members for c, _ in m.values() for r in c.inputs]
    covers = {c.alpha2 for m in members for c, _ in m.values()}
    return a2.write(out, name, version, layers, inputs, about(covers), specs)


def step_measure(work, version=VERSION):
    units = []
    s2, s3 = Path(work) / "units", Path(work) / "units-pw"
    for code in prepared(work):
        m = load(work, code)
        name = f"sau-{code.lower()}-sa"
        src = s2 / f"{name}-{version}"
        if not src.exists():
            write(s2, name, version, [m])
        _, size = a2.convert(src, s3)
        installed = sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
        units.append({
            "id": f"sa/{code}", "kind": "country", "family": "", "region": code, "bytes": size,
            "installed_bytes": installed, "features": sum(len(c.units) for c, _ in m.values()),
            "requires": ["world"], "sources": [OSM], "share_alike": True,
            "bbox": a2._bbox([f for _, fs in m.values() for f in fs]), "provenance": "measured",
            "notes": "data#10: OpenStreetMap admin " + "+".join(str(lv) for lv in sorted(m)),
        })  # fmt: skip
        log.info("measured %s: %s, %d bytes", code, BY_ALPHA2[code].name if code in BY_ALPHA2 else code, size)
    out = Path(work) / "measurements-sa.json"
    out.write_text(json.dumps(units, indent=1) + "\n", encoding="utf-8")
    return out


def step_assemble(work, plan_path, out, version=VERSION):
    """Every planned pack of `sa/` units: `<out>/<name>-<version>` and `<out>/pw/<name>-<version>.pw`.
    Returns {name: (.pw path, size)}."""
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    done = {}
    for name, pack in plan["packs"].items():
        ids = [u for u in pack["units"] if u.startswith("sa/")]
        if not ids:
            continue
        if other := sorted(set(pack["units"]) - set(ids)) or not name.endswith("-sa"):
            raise ValueError(f"{name}: share-alike units must be a -sa pack of their own ({other})")
        src = Path(out) / f"{name}-{version}"
        if not src.exists():
            write(out, name, version, [load(work, u.split("/")[1]) for u in sorted(ids)])
        done[name] = a2.convert(src, Path(out) / "pw")
        log.info("%s: %s, %d bytes", name, " ".join(u.split("/")[1] for u in ids), done[name][1])
    return done


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.osm.sa", description=__doc__.split("\n\n")[0])
    parser.add_argument("step", choices=("prepare", "measure", "assemble"))
    parser.add_argument(
        "--work", type=Path, required=True, help="working folder (prepared units, measurements)"
    )
    parser.add_argument("--world", type=Path, help="the world pack (prepare: each unit's country)")
    parser.add_argument("--plan", type=Path, help="the planner's plan-<version>.json (assemble)")
    parser.add_argument("--out", type=Path, help="pack output folder (assemble)")
    parser.add_argument("--version", default=VERSION)
    parser.add_argument(
        "--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache (the extracts' cuts)"
    )
    parser.add_argument("--tolerance-m", type=float, default=TOLERANCE_M)
    parser.add_argument("--only", nargs="*", help="ISO alpha-2 codes (prepare)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    started = time.monotonic()
    if args.step == "prepare":
        if args.world is None:
            parser.error("prepare needs --world")
        from placewise.packs import open_pack

        step_prepare(args.work, open_pack(args.world), args.cache_dir, args.tolerance_m, set(args.only or ()))
    elif args.step == "measure":
        step_measure(args.work, args.version)
    else:
        if not (args.plan and args.out):
            parser.error("assemble needs --plan and --out")
        step_assemble(args.work, args.plan, args.out, args.version)
    log.info("done (%.0f s)", time.monotonic() - started)
    return 0


if __name__ == "__main__":
    sys.exit(main())
