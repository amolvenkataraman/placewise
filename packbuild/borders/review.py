"""What `strips` found and this evidence can't settle: held back, each with its reason."""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import shapely
from shapely import STRtree

from . import rules
from .rules import KM
from .shapes import areal, polygons, union
from .strips import buffer

TOUCH = 1e-6  # degrees
NEAR = 0.005  # around a strip: how far a pocket beside it is looked for


@dataclass(frozen=True)
class Held:
    """Ground that keeps today's answer, `loser`'s row, though a line gives it to `gainer`'s."""

    loser: int
    gainer: int
    reason: str
    ground: object
    contested: bool = False  # by rules.HELD_PAIRS, HELD_COUNTRIES or HELD_PLACES: no third country gets it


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
            held.append(Held(n, c, why, ground, contested=True))
            continue

        def hold(zone, why, contested=False, n=n, c=c):
            nonlocal ground
            kept = areal(shapely.intersection(ground, zone))
            if not kept.is_empty:
                held.append(Held(n, c, why, kept, contested))
                ground = areal(shapely.difference(ground, zone))

        for name, box in places.items():
            hold(box, name, contested=True)
        if codes[c] not in official.extents:  # only n's line speaks: the strip must reach c's ground
            ground = shapely.MultiPolygon([p for p in polygons(ground) if p.dwithin(geoms[c], 2e-6)])
        if codes[n] not in official.extents:
            line, limit = strips.lines[min(n, c), max(n, c)], rules.ONE_SIDED_KM
            far = shapely.difference(ground, buffer(line.simplify(0.002), limit * KM))
            far = [p for p in polygons(far) if p.area > rules.MIN_AREA]
            if far:
                zone = union(
                    p if _reach(p, line) <= 2 * limit else buffer(shapely.box(*p.bounds), limit * KM)
                    for p in far
                )
                hold(zone, f"one country's line, over {limit:g} km from Natural Earth's")
        inside = np.sort(tree.query(ground, predicate="intersects"))
        for k in inside[town_codes[inside] == labels[n]].tolist():
            hold(buffer(points[k], rules.TOWN_KM * KM), f"GeoNames has {names[k]} in {labels[n]}")
        ground = shapely.MultiPolygon([p for p in polygons(ground) if p.area > rules.MIN_AREA])
        if not ground.is_empty:
            moves[n, c] = ground
    own = {c for _, c in moves if codes[c] in official.extents}
    return apart(moves, [h.ground for h in held if h.contested], own), held


def _reach(ground, line):
    """How far from `line` the ground goes, in kilometres."""
    return shapely.distance(shapely.points(shapely.get_coordinates(ground)), line).max() / KM


def apart(moves, contested, own=()):
    """`moves` without `contested` ground, which another pair's strip can reach where three countries
    meet, and without ground two countries would gain: it stays with the one that has it, unless one
    alone of the two claims it with a line of its `own` (the loser's line leaves it to all beside it)."""
    zones = defaultdict(list)
    if contested:
        zone = union(contested)
        for key in moves:
            zones[key].append(zone)
    keys = sorted(moves)
    for k, a in enumerate(keys):
        for b in keys[k + 1 :]:
            if a[0] == b[0] and moves[a].intersects(moves[b]):
                both = areal(shapely.intersection(moves[a], moves[b]))
                if not both.is_empty:
                    for key, other in ((a, b), (b, a)):
                        if other[1] in own or key[1] not in own:
                            zones[key].append(both)
    out = {key: areal(shapely.difference(moves[key], union(zones[key]))) if zones[key] else moves[key]
           for key in moves}  # fmt: skip
    return {key: g for key, g in out.items() if not g.is_empty}


def tidy(geoms, moves, closed):
    """`moves` without the exclaves of under rules.CRUMB they would make: ground cut off from its new
    country stays, and a pocket of the old one left in what moves goes with it, unless it touches
    `closed`: ground that is contested, held or undecided."""
    tree = STRtree(closed)
    lost = defaultdict(list)
    for (n, c), ground in moves.items():
        shapely.prepare(geoms[c])
        kept = [p for p in polygons(ground) if p.area > rules.CRUMB or p.dwithin(geoms[c], TOUCH)]
        moves[n, c] = shapely.MultiPolygon(kept)
        lost[n] += kept
    lost = {n: union(parts) for n, parts in lost.items()}
    given = defaultdict(list)  # a pocket two countries touch goes to one
    out = {}
    for (n, c), ground in moves.items():
        if ground.is_empty:
            continue
        zone = buffer(ground, NEAR)
        rim = shapely.boundary(zone)  # what it cuts off is no pocket
        left = polygons(shapely.difference(shapely.intersection(geoms[n], zone), lost[n]))
        pockets = [
            p for p in left
            if p.area < rules.CRUMB and p.dwithin(ground, TOUCH) and not p.dwithin(rim, TOUCH)
            and not len(tree.query(p, predicate="dwithin", distance=TOUCH))
            and not any(p.intersects(q) for q in given[n])
        ]  # fmt: skip
        given[n] += pockets
        out[n, c] = union([ground, *pockets]) if pockets else ground
    return out
