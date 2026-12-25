"""The ground Natural Earth gives to the wrong side of a land border.

For each pair of neighbours one side's official line is taken, the one drawn with more vertices to the
kilometre. Ground Natural Earth has
in country n goes to c where c's line is the one taken and encloses it, or where n's is, leaves it out,
and c's own (if it has one) encloses it. Where both have a line, and they part by more than
rules.AGREE_KM (ground claimed by both, or by neither), nothing moves: the strip is returned as
`undecided`. Where only n has a line, a lake it leaves out stays too: the line may stop at the shore, as
Malawi's does.

The work is done in tiles of one degree along the borders: overlays of whole countries take hours."""

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely import STRtree

from . import rules
from .rules import KM
from .shapes import areal, sound, union

MARGIN = 0.1  # degrees around a tile, so its edge doesn't show in what it finds
BAND = rules.REACH_KM * KM


@dataclass
class Strips:
    """`moves` {(n, c): ground of row n that is c's}, `undecided` {(i, j): ground}, i < j; `lines`
    {(i, j): Natural Earth's line}, `taken` {(i, j): the row whose official line it is}."""

    lines: dict
    taken: dict = field(default_factory=dict)
    moves: dict = field(default_factory=dict)
    undecided: dict = field(default_factory=dict)


def buffer(g, d):
    return shapely.buffer(g, d, quad_segs=1, join_style="mitre", mitre_limit=2)


def shared_lines(geoms):
    """{(i, j): the line features i < j share}."""
    a, b = STRtree(geoms).query(geoms, predicate="intersects")
    out = {}
    for i, j in sorted(zip(a.tolist(), b.tolist(), strict=True)):
        if i < j:
            line = shapely.intersection(shapely.boundary(geoms[i]), shapely.boundary(geoms[j]))
            if line.length > 0:
                out[i, j] = line
    return out


def disputed(areas):
    """Natural Earth's disputed areas and rules.DISPUTED_KM around them, or None without any."""
    return buffer(union(sound(areas)).simplify(0.002), rules.DISPUTED_KM * KM) if len(areas) else None


def find(geoms, codes, areas, official):
    """Strips for the countries `geoms` (their alpha-2 `codes`, "" for a unit without one) with
    `areas`, Natural Earth's disputed areas, left out."""
    geoms = sound(geoms)
    out = Strips(shared_lines(geoms))
    keep_out = disputed(areas)
    trees = {c: STRtree(e) for c, e in official.extents.items()}
    lakes = STRtree(official.lakes)
    tiles = defaultdict(list)
    for pair, line in out.lines.items():
        if not any(codes[i] in trees for i in pair):
            continue
        west, south, east, north = line.bounds
        shapely.prepare(line)
        # tiles the line only passes near are asked too: a strip may lie in one the line isn't in
        for x in range(math.floor(west - MARGIN), math.floor(east + MARGIN) + 1):
            for y in range(math.floor(south - MARGIN), math.floor(north + MARGIN) + 1):
                if line.dwithin(shapely.box(x, y, x + 1, y + 1), MARGIN):
                    tiles[x, y].append(pair)
    cut = {}
    seen = defaultdict(lambda: [0, 0.0])  # (pair, row) -> vertices and length of its official line
    for at, pairs in sorted(tiles.items()):
        cut[at] = _cut(at, pairs, geoms, codes, official, trees, out.lines, seen)
        cut[at] += (_shores(at, official.lakes, lakes),)
    for pair in out.lines:
        density = {i: seen[pair, i][0] / seen[pair, i][1] for i in pair if seen[pair, i][1] > 0}
        if density:
            out.taken[pair] = max(density, key=lambda i: (density[i], -i))
    moves, undecided = defaultdict(list), defaultdict(list)
    for at, pairs in sorted(tiles.items()):
        _tile(at, [p for p in pairs if p in out.taken], *cut.pop(at), out, keep_out, moves, undecided)
    out.moves = {k: union(v) for k, v in sorted(moves.items())}
    out.undecided = {k: union(v) for k, v in sorted(undecided.items())}
    return out


def _cut(at, pairs, geoms, codes, official, trees, lines, seen):
    """({row: Natural Earth's ground in the tile}, {row: its official ground there})."""
    x, y = at
    bounds = (x - MARGIN, y - MARGIN, x + 1 + MARGIN, y + 1 + MARGIN)
    box = shapely.box(*bounds)
    ground, extent = {}, {}
    for i in sorted({i for p in pairs for i in p}):
        ground[i] = areal(shapely.intersection(geoms[i], box))
        if codes[i] not in trees:
            continue
        near = np.sort(trees[codes[i]].query(box))
        units = sound(shapely.clip_by_rect(official.extents[codes[i]][near], *bounds)) if len(near) else ()
        whole = union(units) if len(units) else shapely.MultiPolygon()
        closed = buffer(buffer(whole, rules.SEAM_KM * KM), -rules.SEAM_KM * KM)
        extent[i] = areal(shapely.make_valid(shapely.intersection(closed, box)))
    for pair in pairs:
        near = shapely.intersection(lines[pair], box)
        band = buffer(near.simplify(0.01), MARGIN)
        inner = box.buffer(-0.001)
        for i in pair:
            if i in extent:
                edge = shapely.intersection(shapely.intersection(shapely.boundary(extent[i]), band), inner)
                seen[pair, i][0] += int(shapely.get_num_coordinates(edge))
                seen[pair, i][1] += edge.length
    return ground, extent


def _shores(at, lakes, tree):
    """The lakes in the tile and rules.LAKE_KM around them."""
    x, y = at
    box = shapely.box(x - MARGIN, y - MARGIN, x + 1 + MARGIN, y + 1 + MARGIN)
    near = [areal(shapely.intersection(lakes[k], box)) for k in np.sort(tree.query(box))]
    return union([buffer(g.simplify(0.001), rules.LAKE_KM * KM) for g in near if not g.is_empty])


def _tile(at, pairs, ground, extent, shores, out, keep_out, moves, undecided):
    x, y = at
    core = shapely.box(x, y, x + 1, y + 1)
    box = shapely.box(x - MARGIN, y - MARGIN, x + 1 + MARGIN, y + 1 + MARGIN)
    for pair in pairs:
        line = shapely.intersection(out.lines[pair], box)
        if line.is_empty:
            continue
        band = shapely.intersection(buffer(line.simplify(0.01), BAND), box)
        apart = None
        if all(i in extent for i in pair):
            apart = _apart(*(shapely.intersection(extent[i], band) for i in pair),
                           shapely.intersection(shapely.union(*(ground[i] for i in pair)), band))  # fmt: skip
        for n, c in (pair, pair[::-1]):
            strip = _strip(shapely.intersection(ground[n], band), n, c, extent, out.taken[pair])
            if c not in extent:
                strip = shapely.difference(strip, shores)
            if apart is not None:
                strip = shapely.difference(strip, apart)
            if keep_out is not None:
                strip = shapely.difference(strip, keep_out)
            strip = areal(shapely.intersection(strip, core))
            if not strip.is_empty:
                moves[n, c].append(strip)
        if apart is not None:
            left = areal(shapely.intersection(apart, core))
            if keep_out is not None:
                left = areal(shapely.difference(left, keep_out))
            if not left.is_empty:
                undecided[pair].append(left)


def _strip(ground, n, c, extent, taken):
    if taken == c:
        return areal(shapely.make_valid(shapely.intersection(ground, extent[c])))
    strip = shapely.difference(ground, extent[n])
    if c in extent:
        # what neither covers stays: a river both outlines stop at (the Horseshoe Falls), or a coast
        strip = shapely.intersection(strip, extent[c])
    return areal(shapely.make_valid(strip))


def _apart(a, b, ground):
    """The ground both extents claim, or neither, wherever it is wider than rules.AGREE_KM."""
    parted = areal(shapely.union(shapely.intersection(a, b), shapely.difference(ground, shapely.union(a, b))))
    half = rules.AGREE_KM / 2 * KM
    return areal(shapely.intersection(buffer(buffer(parted, -half), half * 1.01), parted))
