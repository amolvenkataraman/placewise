"""Simplify a country's units together, so that neighbours keep one border between them.

packbuild.admin2.packs simplifies each unit alone, and two neighbours' copies of their border can
then differ by up to the tolerance. Here a border is cut at its **nodes** (the vertices where the
set of units sharing it changes, as packbuild.pack3.topology) and every stretch between two nodes is
simplified in one fixed direction, whichever unit it is read from, so both neighbours get the same
vertices. topology.Arcs does the same with a Python tuple per arc; this works on arrays, because a
country's towns can have tens of millions of vertices.

What a source itself draws twice (neighbours whose vertices differ) stays a sliver of the source's:
`slivers` measures what is left.
"""

from dataclasses import dataclass

import numpy as np

from placewise.model import Feature, Outline

from ...pack3.topology import triangle
from ...polygons import _keep_many
from ...projection import WORLD_MOLLWEIDE

TOLERANCE_M = 25.0  # packbuild.admin2.packs' own
_BATCH = 1_000_000  # vertices simplified at once
THIN_M = 60.0  # a hole or an overlap narrower than this on average is a sliver, not a place


def features(units, tolerance_m=TOLERANCE_M):
    """placewise Features of the list [(polys, id)], simplified together (`tolerance_m` 0: every
    vertex). Empties `units` as it goes: a country's vertices are too many to hold twice."""
    rings, owner, idents = [], [], [ident for _, ident in units]  # e7 rings, (unit, polygon) of each
    for u in range(len(units)):
        polys, units[u] = units[u][0], None
        for p, poly in enumerate(polys):
            for ring in poly:
                e7 = np.round(np.asarray(ring, dtype=np.float64) * 1e7).astype(np.int32)
                rings.append(_clean(e7))
                owner.append((u, p))
    kept = _simplify(rings, tolerance_m) if tolerance_m > 0 else rings
    shapes = [{} for _ in idents]  # unit -> polygon -> its rings
    dropped = set()
    for ring, (u, p) in zip(kept, owner, strict=True):
        if (u, p) in dropped:
            continue  # a hole of an outline that is gone
        if len(ring) >= 3:
            shapes[u].setdefault(p, []).append(ring)
        elif p not in shapes[u]:
            dropped.add((u, p))
    out = []
    for u, ident in enumerate(idents):
        groups = [shapes[u][p] for p in sorted(shapes[u])] or [[_stand_in(rings, owner, u, ident)]]
        outlines = tuple(Outline(tuple(_latlon(r) for r in g)) for g in groups)
        out.append(Feature(outlines, {}, ident))
    return out


def _clean(ring):
    """A ring without consecutive repeats or its closing vertex."""
    if len(ring) < 2:
        return ring
    keep = np.ones(len(ring), dtype=bool)
    keep[1:] = (ring[1:] != ring[:-1]).any(axis=1)
    ring = ring[keep]
    return ring[:-1] if len(ring) > 1 and (ring[0] == ring[-1]).all() else ring


def _latlon(ring):
    return tuple(zip((ring[:, 1] / 1e7).tolist(), (ring[:, 0] / 1e7).tolist(), strict=True))


def _stand_in(rings, owner, u, ident):
    """Three corners of a unit's largest ring, for a unit smaller than the tolerance."""
    mine = [r for r, (k, _) in zip(rings, owner, strict=True) if k == u and len(r) >= 3]
    if not mine:
        raise ValueError(f"{ident}: no ring with three or more vertices")
    ring = max(mine, key=lambda r: (float(np.ptp(r[:, 0])) * float(np.ptp(r[:, 1])), len(r)))
    ring = ring.astype(np.int64)
    lat, lon = triangle(ring[:, 1], ring[:, 0])
    return ring if lat is None else np.column_stack([lon, lat])


def _simplify(rings, tolerance_m):
    sizes = np.array([len(r) for r in rings], dtype=np.int64)
    if not sizes.sum():
        return rings
    uniq, ids = _vertices(rings, int(sizes.sum()))
    bounds = np.concatenate([[0], np.cumsum(sizes)])
    node = _nodes(ids, bounds, len(uniq))
    lines, plan = [], []  # canonical arcs; per ring [(line, reversed)], or ("closed", line, reversed)
    for k in range(len(rings)):
        seq = ids[bounds[k] : bounds[k + 1]]
        plan.append(_cut(seq, node[seq], lines))
    kept = _douglas_peucker(lines, uniq, tolerance_m)
    out = []
    for arcs in plan:
        parts = [(kept[i][::-1] if back else kept[i])[:-1] for i, back in arcs]
        seq = np.concatenate(parts) if parts else np.zeros(0, dtype=np.int64)
        ring = np.column_stack(_lon_lat(uniq[seq]))
        out.append(ring if len(np.unique(seq)) >= 3 else ring[:0])
    return out


def _vertices(rings, count):
    """(the distinct vertices, sorted, each as one integer; per ring vertex, which one it is)."""
    keys = np.empty(count, dtype=np.int64)
    at = 0
    for r in rings:
        keys[at : at + len(r)] = (r[:, 1].astype(np.int64) << 32) | (r[:, 0].astype(np.int64) & 0xFFFFFFFF)
        at += len(r)
    order = np.argsort(keys, kind="stable").astype(np.int32 if count < 1 << 31 else np.int64)
    keys = keys[order]
    first = np.ones(count, dtype=bool)
    first[1:] = keys[1:] != keys[:-1]
    ids = np.empty(count, dtype=order.dtype)
    ids[order] = np.cumsum(first, dtype=order.dtype) - 1
    return keys[first], ids


def _lon_lat(vertices):
    """The e7 (lon, lat) of _vertices' integers."""
    lon = vertices & 0xFFFFFFFF
    return np.where(lon >= 1 << 31, lon - (1 << 32), lon), vertices >> 32


def _nodes(ids, bounds, count):
    """Per vertex, whether it is a node: other than two distinct neighbours over all the rings."""
    after = np.empty_like(ids)
    after[:-1] = ids[1:]
    starts, ends = bounds[:-1], bounds[1:]
    full = ends > starts
    after[ends[full] - 1] = ids[starts[full]]
    edges = np.minimum(ids, after).astype(np.int64) * count + np.maximum(ids, after)
    edges = edges[ids != after]
    edges.sort()
    first = np.ones(len(edges), dtype=bool)
    first[1:] = edges[1:] != edges[:-1]
    edges = edges[first]
    degree = np.bincount(edges // count, minlength=count) + np.bincount(edges % count, minlength=count)
    return degree != 2


def _cut(seq, at_node, lines):
    """The arcs of a ring of vertex ids, appended to `lines` in their fixed direction."""
    if len(seq) < 3:
        return []
    cuts = np.flatnonzero(at_node)
    if not len(cuts):  # a border shared whole, or not at all: from its lowest vertex
        line = np.roll(seq, -int(np.argmin(seq)))
        line = np.append(line, line[0])
        return [_directed(line, lines)]
    rolled = np.append(np.roll(seq, -int(cuts[0])), seq[cuts[0]])
    bounds = np.append(cuts - cuts[0], len(seq))
    return [
        _directed(rolled[a : b + 1], lines)
        for a, b in zip(bounds[:-1].tolist(), bounds[1:].tolist())  # noqa: B905
    ]


def _directed(line, lines):
    ends = (line[0], line[-1])
    if ends[0] == ends[1]:
        ends = (line[1], line[-2])
    back = bool(ends[0] > ends[1])
    lines.append(line[::-1] if back else line)
    return len(lines) - 1, back


def _douglas_peucker(lines, uniq, tolerance_m):
    out = []
    k = 0
    while k < len(lines):
        size, first = 0, k
        while k < len(lines) and (k == first or size + len(lines[k]) <= _BATCH):
            size += len(lines[k])
            k += 1
        part = lines[first:k]
        flat = np.concatenate(part)
        lon, lat = _lon_lat(uniq[flat])
        x, y = WORLD_MOLLWEIDE.forward(lon / 1e7, lat / 1e7)
        lens = np.array([len(p) for p in part], dtype=np.int64)
        starts = np.cumsum(lens) - lens
        keep = _keep_many(np.column_stack([x, y]), starts, starts + lens - 1, tolerance_m)
        out += [flat[s : s + n][keep[s : s + n]] for s, n in zip(starts.tolist(), lens.tolist(), strict=True)]
    return out


@dataclass(frozen=True)
class Slivers:
    """Ground given twice or to nobody between neighbours, in km²: `overlap` counts all of it,
    `gap` only holes in the union narrower than THIN_M on average (a lake is no sliver)."""

    overlap_km2: float
    gap_km2: float
    area_km2: float


def slivers(feats):
    """The Slivers of Features, measured on the equal-area plane."""
    import shapely

    shapes = []
    for f in feats:
        polys = []
        for o in f.outlines:
            rings = [_plane(r) for r in o.rings if len(r) >= 3]
            if rings:
                polys.append(shapely.Polygon(rings[0], rings[1:]))
        shapes.append(shapely.make_valid(shapely.MultiPolygon(polys)))
    whole = shapely.union_all(np.array(shapes, dtype=object))
    total = float(shapely.area(shapes).sum())
    gap = 0.0
    for part in shapely.get_parts(whole):
        for ring in shapely.get_rings(part)[1:]:
            hole = shapely.Polygon(ring)
            if hole.length and 2 * hole.area / hole.length < THIN_M:
                gap += hole.area
    return Slivers((total - whole.area) / 1e6, gap / 1e6, whole.area / 1e6)


def _plane(ring):
    pts = np.array(ring, dtype=np.float64)
    x, y = WORLD_MOLLWEIDE.forward(pts[:, 1], pts[:, 0])
    return np.column_stack([x, y])
