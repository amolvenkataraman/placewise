"""world-admin: the small base pack an app bundles to name any point by country and first-level
region with no download (#16; docs/pack-format.md, "world-admin").

    python -m packbuild.world_admin WORLD_PACK_DIR --out DIR [--tolerance-m 400] [--quantum-e7 4096] [--check]
        [--populated-tolerance-m M [--population-threshold 10]] [--check [--weighted]]

It is made from a built `world` pack (schema 2) and written as one schema-3 `.pw`:

- layers `countries`, `admin1`, `worldviews` (the disputed areas, with every view's column) and
  `country_facts`, rows and fields as `world` has them, so every worldview answers as there;
- `countries` and `admin1` outlines simplified together, shared borders once
  (`packbuild.pack3.topology`), to `--tolerance-m` in e7 degrees (metres at the equator), then
  snapped to multiples of `--quantum-e7` e7 units. Their bboxes and grid index stay the world
  pack's, so a grid cell inside a feature answers exactly as there. `worldviews` is kept whole;
- overview bands 0 and 1 of all three layers (docs/pack-format.md, "Overview geometry"), made
  from the world pack's full outlines.

Every simplified layer's manifest entry records `outline`: `{"from": "world-<version>",
"tolerance_e7": T}`, T bounding how far its outlines lie from the world pack's (the Douglas-Peucker
tolerance plus the snap). A point farther than T from every outline of a layer gets the world
pack's answer from it; nearer, it may not. The golden check (`--check`) asks the golden corpus's
points of both packs under every worldview and reports every country and admin1 that differ.
"""

import argparse
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .pack3 import overview, topology
from .pack3.convert import Converter, Source, section_list

NAME = "world-admin"
LAYERS = ("countries", "admin1", "worldviews", "country_facts")
SIMPLIFIED = ("countries", "admin1")
OVERVIEW = ("countries", "admin1", "worldviews")
E7_PER_METRE = 1e7 / 111_320.0  # at the equator
# bands 0 and 1 (to z3): band 2 would take 2.4 MB of the 5 MB budget
OVERVIEW_BANDS = 2
DEFAULT_TOLERANCE_M = 400.0
DEFAULT_QUANTUM_E7 = 4096  # 4.1e-4 degrees, 46 m; a power of two compresses best


def _subset(src):
    """`src` (a world pack's Source) reduced to LAYERS and renamed."""
    missing = [name for name in LAYERS if name not in src.layers]
    if missing:
        raise ValueError(f"{src.root}: no layer {missing[0]!r}: not a world pack?")
    src.pack = {**src.pack, "layers": list(LAYERS)}
    src.files = {k: v for k, v in src.files.items() if k.split("/")[0] in LAYERS}
    src.layers = {name: src.layers[name] for name in LAYERS}
    return src


def simplify(src, tolerance_m, quantum_e7, adaptive=None):
    """Replace SIMPLIFIED's outlines in `src` with simplified ones; returns the tolerance (e7)
    each now keeps to the world pack's. `adaptive` (an [Adaptive]): borders where people live are
    simplified to its tighter tolerance instead; the bound returned stays `tolerance_m`'s."""
    layers = [
        topology.Rings(src.files[f"{n}/geom/lat"], src.files[f"{n}/geom/lon"], src.files[f"{n}/geom/ring"])
        for n in SIMPLIFIED
    ]
    tol_e7 = tolerance_m * E7_PER_METRE
    if adaptive is None:
        rings, vlat, vlon = topology.simplify(layers, tol_e7)
    else:
        arcs = topology.Arcs(layers)
        near = adaptive.near(arcs.lat, arcs.lon)
        kept = arcs.simplify_split(tol_e7, adaptive.tolerance_m * E7_PER_METRE, near)
        rings, vlat, vlon = arcs.rings(kept), arcs.lat, arcs.lon
    if quantum_e7 > 1:
        q = quantum_e7
        vlat = np.clip(np.round(vlat / q) * q, -900_000_000, 900_000_000).astype(np.int64)
        vlon = np.clip(np.round(vlon / q) * q, -1_800_000_000, 1_800_000_000).astype(np.int64)
    for name, per in zip(SIMPLIFIED, rings, strict=True):
        _rebuild(src, name, per, vlat, vlon)
    # half a quantum each way, both axes
    return tol_e7 + quantum_e7 * 0.75


def _rebuild(src, name, rings, vlat, vlon):
    """Layer `name`'s geometry in `src` from its simplified `rings` (vertex ids into vlat, vlon),
    repeats left by snapping merged. A ring that collapsed (fewer than three distinct corners: an
    island or lake smaller than the tolerance) becomes a triangle of its original corners instead,
    so it still answers for its territorial sea; a ring that had fewer than three is dropped."""
    g = f"{name}/geom/"
    lat0, lon0, ring0 = src.files[g + "lat"], src.files[g + "lon"], src.files[g + "ring"]
    lat_out, lon_out, ring_lens = [], [], []
    keep = np.ones(len(ring0) - 1, dtype=bool)
    for r in range(len(ring0) - 1):
        v = rings[r]
        la, lo = vlat[v], vlon[v]
        if len(v):
            same = (la == np.roll(la, 1)) & (lo == np.roll(lo, 1))
            la, lo = la[~same], lo[~same]
        if _distinct(la, lo) < 3:
            la, lo = _triangle(lat0[ring0[r] : ring0[r + 1]], lon0[ring0[r] : ring0[r + 1]])
            if la is None:
                keep[r] = False
                continue
        lat_out.append(la)
        lon_out.append(lo)
        ring_lens.append(len(la))
    if not keep.all():  # rings of fewer than three corners in the source: renumber the parts'
        kept_before = np.concatenate([[0], np.cumsum(keep)])
        src.files[g + "part"] = kept_before[src.files[g + "part"]].astype("<i8")
    src.files[g + "lat"] = np.concatenate(lat_out).astype("<i4")
    src.files[g + "lon"] = np.concatenate(lon_out).astype("<i4")
    src.files[g + "ring"] = np.concatenate([[0], np.cumsum(ring_lens)]).astype("<i8")


def _distinct(la, lo):
    return len(np.unique((np.asarray(la, np.int64) << 32) | (np.asarray(lo, np.int64) & 0xFFFFFFFF)))


def _triangle(lat, lon):
    """Three of a ring's corners spanning it (the first, the farthest from it, the farthest from
    the line through those), unsnapped; (None, None) if it has fewer than three distinct."""
    if _distinct(lat, lon) < 3:
        return None, None
    y, x = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
    a = 0
    b = int(np.argmax(np.hypot(x - x[a], y - y[a])))
    c = int(np.argmax(np.abs((x[b] - x[a]) * (y - y[a]) - (y[b] - y[a]) * (x - x[a]))))
    if len({a, b, c}) < 3:
        return None, None
    order = sorted((a, b, c))  # in the ring's own order, so its orientation is kept
    return np.asarray(lat)[order].astype(np.int64), np.asarray(lon)[order].astype(np.int64)


class Population:
    """GHS-POP's residential population on a latitude/longitude grid of `1 / per_degree`
    degree cells (default 1/30, about 3.7 km): people per km² of land, 0 over the sea."""

    def __init__(self, density, per_degree):
        self.density_grid, self.per_degree = density, per_degree

    @classmethod
    def load(cls, path, per_degree=30, block=3, cache=None):
        """From a GHS-POP .zip or .tif (packbuild.coverage.grid), summed over `block` x `block`
        km blocks placed at their centres; `cache` (.npz) keeps the grid between runs."""
        if cache is not None and Path(cache).is_file():
            with np.load(cache) as z:
                if int(z["per_degree"]) == per_degree:
                    return cls(z["density"], per_degree)
        from .coverage import grid

        shape = (180 * per_degree, 360 * per_degree)
        people = np.zeros(shape, dtype=np.float64)
        land = np.zeros(shape, dtype=np.float64)
        for cells in grid.blocks(grid.open_grid(path), block):
            r, c = cls._cell(cells.lat, cells.lon, per_degree)
            np.add.at(people, (r, c), cells.population)
            np.add.at(land, (r, c), cells.area)
        with np.errstate(invalid="ignore", divide="ignore"):
            density = np.where(land > 0, people / land, 0.0).astype(np.float32)
        if cache is not None:
            np.savez(cache, density=density, per_degree=per_degree)
        return cls(density, per_degree)

    @staticmethod
    def _cell(lat, lon, per_degree):
        r = ((90.0 - np.asarray(lat, np.float64)) * per_degree).astype(np.int64)
        c = ((np.asarray(lon, np.float64) + 180.0) * per_degree).astype(np.int64)
        return np.clip(r, 0, 180 * per_degree - 1), np.clip(c, 0, 360 * per_degree - 1)

    def density(self, lat, lon):
        """People per km² at points (degrees)."""
        return self.density_grid[self._cell(lat, lon, self.per_degree)]

    def near(self, lat, lon, threshold, reach=1):
        """Whether the cell of each point (degrees), or one within `reach` cells of it, has at
        least `threshold` people per km²."""
        hot = self.density_grid >= threshold
        r, c = self._cell(lat, lon, self.per_degree)
        out = np.zeros(len(r), dtype=bool)
        h, w = hot.shape
        for dr in range(-reach, reach + 1):
            for dc in range(-reach, reach + 1):
                out |= hot[np.clip(r + dr, 0, h - 1), (c + dc) % w]
        return out


@dataclass
class Adaptive:
    """Borders through populated cells (a vertex in or beside a cell of at least `threshold`
    people per km²) simplified to `tolerance_m`, the rest to the build's looser tolerance."""

    population: Population
    tolerance_m: float
    threshold: float = 10.0

    def near(self, lat_e7, lon_e7):
        return self.population.near(np.asarray(lat_e7) / 1e7, np.asarray(lon_e7) / 1e7, self.threshold)


def build(world_dir, out_dir, *, tolerance_m=DEFAULT_TOLERANCE_M, quantum_e7=DEFAULT_QUANTUM_E7, level=19,
          threads=1, worldviews=None, adaptive=None):  # fmt: skip
    """Write `world-admin-<version>.pw` from the world pack at `world_dir` into `out_dir`; returns
    (path, the writer's report, overview coordinate bytes per band). `worldviews`: the worldview
    tables (packbuild.worldviews.tables.Tables) the world pack's conversion gets, so every view
    answers as there. `adaptive` (an [Adaptive]): tighter where people live (see simplify)."""
    from placewise import _core

    src = _subset(Source(world_dir))
    world = f"{src.pack['name']}-{src.pack['version']}"
    geom = ("lat", "lon", "ring", "part", "feature")
    full = {n: tuple(src.files[f"{n}/geom/{k}"] for k in geom) for n in OVERVIEW}
    tol = simplify(src, tolerance_m, quantum_e7, adaptive)
    src.pack.update(name=NAME, kind="admin", covers=["*"], requires=[], fallback=[])
    converter = Converter(src, worldviews)
    manifest, sections = converter.convert()
    for name in SIMPLIFIED:
        manifest["layers"][name]["outline"] = {"from": world, "tolerance_e7": round(tol, 1)}
        if adaptive is not None:  # where people live, outlines lie within this of the world pack's
            manifest["layers"][name]["outline"]["populated_tolerance_e7"] = round(
                adaptive.tolerance_m * E7_PER_METRE + quantum_e7 * 0.75, 1
            )
    manifest["derived_from"] = world
    # overviews from the world pack's full outlines, so the disputed areas' vertices match
    perms = {n: converter.perm[n][0] for n in OVERVIEW}
    bands = overview.add(manifest, sections, full, perms, bands=OVERVIEW_BANDS)
    out = Path(out_dir) / f"{NAME}-{manifest['version']}.pw"
    out.parent.mkdir(parents=True, exist_ok=True)
    report = _core.write_pw(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        section_list(sections),
        str(out),
        level=level,
        threads=threads,
        compress=True,
        dictionaries=True,
    )
    return out, json.loads(report), bands


TERRITORIAL_KM = 12 * 1.852  # placewise-engine's TERRITORIAL_KM: the sea a country answers for


def check(world, admin, *, sets=("e2e", "edges", "borders", "disputed", "uniform"), uniform=1_000_000,
          borders=70_000, disputed=1000, reference=None, out=print, weight=None):  # fmt: skip
    """The golden check: the corpus's lookups through `reference` (the world pack converted with
    the same worldview tables; default `world`, the schema-2 directory whose outlines and corpus
    it uses) and through `admin`, under the
    corpus's worldviews, compared on country and admin1 ids. A difference is *within bound* when
    the point lies within the pack's outline tolerance T of an outline (or of the territorial-sea
    line) of a feature either answer names, or (at sea, where the nearest unit answers) the two
    answers' units are within 2T of equally near; any other difference is a fault. Returns {"queries",
    "same", "within_bound", "faults", "by_set", "examples", "edge_km", "why"}: `edge_km` the distance
    of every differing point from the nearest outline of a feature either answer names, and
    "edge_km_p99", "edge_km_max"; `why` counts the differences by bound: "border" (within T of an
    outline), "territorial" (of the territorial-sea line), "sea" (two units about equally near), and
    `edge_why` says which, per difference. `weight(lat, lon)` (degrees -> array, such as
    Population.density): each set's "weight" and "weight_differ" also sum it over its points and
    over those that differ."""
    from placewise.engine import Geocoder
    from placewise.tools.golden import plan as golden_plan

    world, admin = Path(world), Path(admin)
    from placewise import _core

    meta = json.loads(_core.Pack(str(admin)).manifest)["layers"]
    tol_km = max(meta[n]["outline"]["tolerance_e7"] for n in SIMPLIFIED) / 1e7 * 111.32
    plan = golden_plan.build([world], Path("tests/e2e"), sets=sets, uniform=uniform, borders=borders,
                             disputed=disputed)  # fmt: skip
    a, b = Geocoder(packs=[str(reference or world)]), Geocoder(packs=[str(admin)])
    outlines = _Outlines(world)
    report = {"queries": 0, "same": 0, "within_bound": 0, "faults": 0, "by_set": {}, "examples": [],
              "edge_km": [], "edge_why": [], "why": {}}  # fmt: skip
    for op, label, params, items in plan:
        if op not in ("lookup", "lookup_many"):
            continue
        kwargs = {"worldview": params.get("worldview"), "near": params.get("near", True)}
        lat = [p[0] for p in items]
        lon = [p[1] for p in items]
        per = report["by_set"].setdefault(label, {"queries": 0, "differ": 0, "faults": 0})
        for start in range(0, len(lat), 50_000):
            sl = slice(start, start + 50_000)
            ra = a.lookup_many(lat[sl], lon[sl], **kwargs)
            rb = b.lookup_many(lat[sl], lon[sl], **kwargs)
            w = None if weight is None else np.asarray(weight(lat[sl], lon[sl]), dtype=np.float64)
            if w is not None:
                per["weight"] = per.get("weight", 0.0) + float(w.sum())
                per.setdefault("weight_differ", 0.0)
            for i, (x, y) in enumerate(zip(ra, rb, strict=True)):
                report["queries"] += 1
                per["queries"] += 1
                ka, kb = (_id(x.country), _id(x.admin1)), (_id(y.country), _id(y.admin1))
                if ka == kb:
                    report["same"] += 1
                    continue
                per["differ"] += 1
                pt = (lat[start + i], lon[start + i])
                d = outlines.distance_km(pt, {k for k in ka + kb if k})
                if w is not None:
                    per["weight_differ"] += float(w[i])
                # at sea, the unit answered is the nearest: two about as near trade places
                even = any(
                    x
                    and y
                    and abs(outlines.distance_km(pt, {x}) - outlines.distance_km(pt, {y})) <= 2 * tol_km
                    for x, y in zip(ka, kb, strict=True)
                    if x != y
                )
                bound = d <= tol_km or abs(d - TERRITORIAL_KM) <= tol_km or even
                # why: near an outline, near the territorial-sea line, else two units at sea
                why = (
                    "border" if d <= tol_km else "territorial" if abs(d - TERRITORIAL_KM) <= tol_km else "sea"
                )
                why = why if bound else "fault"
                report["edge_km"].append(round(d, 4))
                report["edge_why"].append(why)
                report["why"][why] = report["why"].get(why, 0) + 1
                report["within_bound" if bound else "faults"] += 1
                per["faults"] += 0 if bound else 1
                if not bound or len(report["examples"]) < 20:
                    asked = {k: v for k, v in kwargs.items() if v is not None}
                    report["examples"].append({"set": label, **asked, "lat": pt[0], "lon": pt[1], "world": ka,
                                               "world_admin": kb, "edge_km": round(d, 3)})  # fmt: skip
    report["tolerance_km"] = round(tol_km, 3)
    edges = np.asarray([e for e in report["edge_km"] if np.isfinite(e)], dtype=np.float64)
    report["edge_km_p99"] = round(float(np.percentile(edges, 99)), 4) if len(edges) else None
    report["edge_km_max"] = round(float(edges.max()), 4) if len(edges) else None
    out(json.dumps({k: v for k, v in report.items() if k not in ("examples", "edge_km", "edge_why")}))
    return report


def _id(place):
    return None if place is None else place.id


class _Outlines:
    """The world pack's countries and admin1 outlines by feature id, for distances to them."""

    def __init__(self, world):
        from placewise import _core

        core = _core.Pack(str(world))
        self.rings = {}
        for layer in SIMPLIFIED:
            g = Path(world) / layer / "geom"
            lat, lon = np.load(g / "lat.npy"), np.load(g / "lon.npy")
            feature, part, ring = (np.load(g / f"{k}.npy") for k in ("feature", "part", "ring"))
            for row, fid in enumerate(core.ids(layer)):
                r0, r1 = part[feature[row]], part[feature[row + 1]]
                v0, v1 = ring[r0], ring[r1]
                self.rings[fid] = (lat[v0:v1] / 1e7, lon[v0:v1] / 1e7, ring[r0 : r1 + 1] - v0)

    def distance_km(self, point, ids):
        """Distance from `point` to the nearest outline edge of the features `ids` (inf if none)."""
        best = np.inf
        plat, plon = point
        kx = 111.32 * np.cos(np.radians(plat))
        for fid in ids:
            if fid not in self.rings:
                continue
            lat, lon, ring = self.rings[fid]
            nxt = np.arange(len(lat)) + 1
            nxt[ring[1:] - 1] = ring[:-1]  # each ring's last vertex closes to its first
            dlon = (lon - plon + 540) % 360 - 180
            x, y = dlon * kx, (lat - plat) * 111.32
            x1, y1 = x[nxt], y[nxt]
            dx, dy = x1 - x, y1 - y
            ll = dx * dx + dy * dy
            with np.errstate(invalid="ignore", divide="ignore"):
                t = np.clip(np.where(ll > 0, -(x * dx + y * dy) / ll, 0.0), 0.0, 1.0)
            d = np.hypot(x + t * dx, y + t * dy)
            if len(d):
                best = min(best, float(d.min()))
        return best


def _ghs_pop():
    """The registry's GHS-POP download (the archive's copy under $PACKBUILD_ARCHIVE)."""
    from .coverage import grid
    from .fetch import DEFAULT_CACHE, fetch
    from .sources import url

    return fetch(url(grid.SOURCE, grid.DOWNLOAD), DEFAULT_CACHE / grid.SOURCE, timeout=900)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.world_admin", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("world", type=Path, help="a built world pack (schema-2 directory)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tolerance-m", type=float, default=DEFAULT_TOLERANCE_M)
    parser.add_argument("--quantum-e7", type=int, default=DEFAULT_QUANTUM_E7)
    parser.add_argument("--level", type=int, default=19)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--check", action="store_true", help="then the golden check against the world pack")
    parser.add_argument("--uniform", type=int, default=1_000_000)
    parser.add_argument(
        "--reference",
        type=Path,
        help="--check against this pack (the world pack converted with the same worldview tables)",
    )
    parser.add_argument(
        "--populated-tolerance-m",
        type=float,
        help="adaptive: borders through populated GHS-POP cells to this tolerance instead",
    )
    parser.add_argument(
        "--population-threshold",
        type=float,
        default=10.0,
        help="adaptive: people per km² that make a cell populated (default 10)",
    )
    parser.add_argument(
        "--population", type=Path, help="a GHS-POP .zip or .tif (default: the registry's ghsl-pop download)"
    )
    parser.add_argument("--population-cache", type=Path, help="an .npz to keep the population grid in")
    parser.add_argument(
        "--weighted", action="store_true", help="--check also weights each point by GHS-POP's density there"
    )
    w = parser.add_mutually_exclusive_group()
    w.add_argument("--worldviews", type=Path, help="the datasets folder to compile the worldview tables from")
    w.add_argument("--no-worldviews", action="store_true", help="write no worldview tables")
    args = parser.parse_args(argv)
    started = time.monotonic()
    tables = None
    if not args.no_worldviews:  # as python -m packbuild.pack3 convert does
        from packbuild import worldviews
        from packbuild.worldviews.tables import compile_tables

        if not worldviews.path("areas", args.worldviews).is_file():
            sys.exit(f"no worldview dataset at {worldviews.path('areas', args.worldviews).parent}: check out "
                     "placewise-data beside placewise, set $PACKBUILD_DATASETS or pass --worldviews DIR "
                     "(--no-worldviews: none)")  # fmt: skip
        tables = compile_tables(worldviews.load(args.worldviews))
    population = None
    if args.populated_tolerance_m is not None or args.weighted:
        population = Population.load(args.population or _ghs_pop(), cache=args.population_cache)
    adaptive = None
    if args.populated_tolerance_m is not None:
        adaptive = Adaptive(population, args.populated_tolerance_m, args.population_threshold)
    out, report, bands = build(args.world, args.out, tolerance_m=args.tolerance_m, quantum_e7=args.quantum_e7,
                               level=args.level, threads=args.threads, worldviews=tables,
                               adaptive=adaptive)  # fmt: skip
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    summary = {"file": str(out), "bytes": report["file_bytes"], "sha256": digest,
               "overview_coords_bytes": bands, "seconds": round(time.monotonic() - started, 1)}  # fmt: skip
    print(json.dumps(summary))
    (out.with_suffix(".report.json")).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    if args.check:
        weight = population.density if args.weighted else None
        result = check(args.world, out, uniform=args.uniform, reference=args.reference, weight=weight)
        out.with_suffix(".check.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        if result["faults"]:
            print(f"{result['faults']} differences beyond the outline tolerance", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
