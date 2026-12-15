"""Benchmark the pack reader's polygon queries: open time, query throughput and peak RSS.

    python benchmarks/pack_reader.py --pack ~/.placewise/packs/world-2026.11.1
    python benchmarks/pack_reader.py --pack DIR --src OTHER/src     # another checkout's reader

Each measurement runs in a fresh process (`--src` puts another checkout's `src` first on its path,
so the NumPy reader of a commit before #4 can be measured against the compiled one). Throughput is
wall-clock on one thread; RSS is the process's peak (ru_maxrss), after opening the pack and
answering every query. Points are seeded:

- uniform: on the globe, uniform by area (about 70% ocean);
- land: GeoNames cities of the pack jittered by ~3 km (where the exact test does its work).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

SEED = 2026

CHILD = r"""
import json, resource, sys, time
import numpy as np
pack_dir, layers, n, singles = sys.argv[1], sys.argv[2].split(","), int(sys.argv[3]), int(sys.argv[4])
out = {}
t0 = time.perf_counter()
from placewise.packs import open_pack
pack = open_pack(pack_dir)
first = {}
for name in layers:
    t = time.perf_counter()
    # near borders, so the exact test runs: the first one maps (the NumPy reader also converts)
    # the layer's geometry
    pack[name].query([43.6532, 49.0, 45.0, 28.6], [-79.3832, 8.2, 6.9, 77.2])
    first[name] = time.perf_counter() - t
out["open_s"] = time.perf_counter() - t0
out["first_query_s"] = first
rng = np.random.default_rng(%(seed)d)
z = rng.uniform(-1, 1, n)
sets = {"uniform": (np.degrees(np.arcsin(z)), rng.uniform(-180, 180, n))}
cities = pack["cities"] if "cities" in pack else None
if cities is not None:
    pick = rng.integers(0, len(cities), n)
    sets["land"] = (cities.lat[pick] + rng.normal(0, 0.03, n), cities.lon[pick] + rng.normal(0, 0.03, n))
for set_name, (lat, lon) in sets.items():
    for name in layers:
        layer = pack[name]
        t = time.perf_counter()
        layer.query(lat, lon)
        batch = time.perf_counter() - t
        t = time.perf_counter()
        for i in range(singles):
            layer.query(float(lat[i]), float(lon[i]))
        single = time.perf_counter() - t
        out[f"{set_name}/{name}"] = {"batch_pts_s": n / batch, "single_pts_s": singles / single}
out["peak_rss_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
print(json.dumps(out))
"""


def run(pack, layers, n, singles, src=None):
    env = dict(os.environ)
    if src:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [src, env.get("PYTHONPATH")]))
    code = CHILD % {"seed": SEED}
    done = subprocess.run(
        [sys.executable, "-c", code, pack, ",".join(layers), str(n), str(singles)],
        check=True,
        capture_output=True,
        text=True,
        env=env,
        cwd=src or None,
    )
    return json.loads(done.stdout)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pack", required=True, help="a pack directory (the world pack)")
    parser.add_argument("--layers", default="countries,admin1", help="polygon layers to query")
    parser.add_argument("--points", type=int, default=1_000_000, help="points per batch")
    parser.add_argument("--singles", type=int, default=10_000, help="one-point queries")
    parser.add_argument("--src", help="another checkout's src directory to measure instead")
    parser.add_argument("--json", help="write the results here too")
    args = parser.parse_args(argv)
    result = run(args.pack, args.layers.split(","), args.points, args.singles, args.src)
    print(json.dumps(result, indent=2))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)


if __name__ == "__main__":
    main()
