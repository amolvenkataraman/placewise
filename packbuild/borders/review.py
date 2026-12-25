"""What `strips` found and this evidence can't settle: held back, each with its reason."""

from dataclasses import dataclass

import numpy as np
import shapely
from shapely import STRtree

from . import rules
from .rules import KM
from .shapes import areal, polygons, union
from .strips import buffer


@dataclass(frozen=True)
class Held:
    """Ground that keeps today's answer, `loser`'s row, though a line gives it to `gainer`'s."""

    loser: int
    gainer: int
    reason: str
    ground: object


def review(strips, geoms, codes, labels, official, towns):
    """({(n, c): ground to move}, [Held, ...]). `labels`: what rules.held_pair knows a row by;
    `towns`: (points, alpha-2 codes, names) of the world pack's cities, GeoNames' own."""
    points, town_codes, names = towns
    town_codes = np.asarray(town_codes)
    tree = STRtree(points)
    places = {name: shapely.box(w, s, e, n) for name, (s, w, n, e) in rules.HELD_PLACES.items()}
    moves, held = {}, []
    for (n, c), ground in strips.moves.items():
        if why := rules.held_pair(labels[n], labels[c]):
            held.append(Held(n, c, why, ground))
            continue

        def hold(zone, why, n=n, c=c):
            nonlocal ground
            kept = areal(shapely.intersection(ground, zone))
            if not kept.is_empty:
                held.append(Held(n, c, why, kept))
                ground = areal(shapely.difference(ground, zone))

        for name, box in places.items():
            hold(box, name)
        if codes[c] not in official.extents:  # only n's line speaks: the strip must reach c's ground
            ground = shapely.MultiPolygon([p for p in polygons(ground) if p.dwithin(geoms[c], 2e-6)])
        if not {codes[n], codes[c]} <= set(official.extents) or not {codes[n], codes[c]} & official.own:
            line = strips.lines[min(n, c), max(n, c)]
            far = shapely.difference(ground, buffer(line.simplify(0.002), rules.ONE_SIDED_KM * KM))
            far = [p for p in polygons(far) if p.area > rules.MIN_AREA]
            if far:
                zone = buffer(union(shapely.box(*p.bounds) for p in far), rules.ONE_SIDED_KM * KM)
                hold(zone, f"one country's line, over {rules.ONE_SIDED_KM:g} km from Natural Earth's")
        inside = np.sort(tree.query(ground, predicate="intersects"))
        for k in inside[town_codes[inside] == labels[n]].tolist():
            hold(buffer(points[k], rules.TOWN_KM * KM), f"GeoNames has {names[k]} in {labels[n]}")
        ground = shapely.MultiPolygon([p for p in polygons(ground) if p.area > rules.MIN_AREA])
        if not ground.is_empty:
            moves[n, c] = ground
    return moves, held
