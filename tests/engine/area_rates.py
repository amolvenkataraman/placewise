"""How often real areas come back uniform (docs/area-lookup.md, "Uniform rates over real packs"):
boxes and polygons of --sizes degrees around random land points, each checked at random
points inside as the property test checks them (test_lookup_area.check), and per field the number
of areas it was uniform over.

    uv run python tests/engine/area_rates.py PACK... [--areas 25] [--points 1000] [--seed 11]
        [--within SOUTH,WEST,NORTH,EAST] [--sizes 0.01,0.1,1]
"""

import argparse
import math
import random
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_lookup_area import FIELDS, check, multipolygon

from placewise.engine import Geocoder


def land_points(geo, rng, k, within):
    s, w, n, e = within
    out = []
    while len(out) < k:
        ys = [rng.uniform(s, n) for _ in range(200)]
        xs = [rng.uniform(w, e) for _ in range(200)]
        for y, x, r in zip(ys, xs, geo.lookup_many(ys, xs, near=False), strict=True):
            if r.country is not None and r.water is None and len(out) < k:
                out.append((y, x))
    return out


def wrap(lon):
    return (lon + 180) % 360 - 180


def box(y, x, size, cos):
    """West > east where it crosses the antimeridian."""
    return (y - size / 2, wrap(x - size / cos / 2), y + size / 2, wrap(x + size / cos / 2))


def polygon(rng, y, x, size, cos):
    m = rng.randint(3, 9)
    ring = []
    for j in range(m):
        t = (j + rng.uniform(0, 0.8)) * 2 * math.pi / m
        r = size / 2 * rng.uniform(0.4, 1.0)
        ring.append((min(180, max(-180, x + r * math.cos(t) / cos)), y + r * math.sin(t)))
    poly = [ring]
    if m >= 5 and rng.random() < 0.3:  # a hole: 5+ vertices keep the centre well inside
        h = size / 40
        poly.append([(x + h * math.cos(t) / cos, y + h * math.sin(t)) for t in (0, 2.1, 4.2)])
    return [poly]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("packs", nargs="+", type=Path)
    parser.add_argument("--areas", type=int, default=25)
    parser.add_argument("--points", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--within", default="-60,-180,75,180")
    parser.add_argument("--sizes", default="0.01,0.1,1")
    args = parser.parse_args()
    geo = Geocoder(packs=args.packs)
    rng = random.Random(args.seed)
    centres = land_points(geo, rng, args.areas, tuple(map(float, args.within.split(","))))
    print("area | " + " | ".join(FIELDS) + " | ms")
    for size in map(float, args.sizes.split(",")):
        for kind in ("box", "polygon"):
            uniform, spent = Counter(), 0.0
            for y, x in centres:
                cos = max(math.cos(math.radians(y)), 0.2)
                area = box(y, x, size, cos) if kind == "box" else polygon(rng, y, x, size, cos)
                start = time.perf_counter()
                geo.lookup_area_many([area if kind == "box" else multipolygon(area)])
                spent += time.perf_counter() - start
                a = check(geo, area, args.points, rng)  # raises where a uniform field doesn't hold
                uniform.update(f for f in FIELDS if f not in a.straddles)
            ms = spent / len(centres) * 1000  # per area lookup
            print(f"{kind} {size}° | " + " | ".join(str(uniform[f]) for f in FIELDS) + f" | {ms:.0f}")


if __name__ == "__main__":
    main()
