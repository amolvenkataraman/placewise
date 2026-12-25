"""Outlines of the owners of cells (packbuild.drawn.cells): shared borders, no gaps, no overlaps.

Every side of a fine cell between two owners is one edge of each, so neighbours are traced along the
same corners. The rings keep every corner on the way; packbuild.pack3.topology then cuts them into the arcs
two neighbours share and simplifies each arc once (Douglas-Peucker to about a cell, which turns the
stairs into straight lines), so they still fit exactly.
"""

import numpy as np

from placewise.model import Feature

from ... import polygons
from ...pack3.topology import Arcs, Rings
from .cells import KM_PER_DEGREE, STEP

SMOOTH_M = 160.0  # a stair's corners are 110 m off the line through it


class _Degrees:
    """Rings already in degrees (x = lon, y = lat), for packbuild.polygons.to_features."""

    @staticmethod
    def inverse(x, y):
        return x, y


def features(cells, ids, smooth_m=SMOOTH_M):
    """{owner: Feature} of every owner of `cells` that keeps a shape; `ids(owner)` gives its id."""
    traced = rings(cells)
    if not traced:
        return {}
    owners = [o for o, _, _ in traced]
    rows = np.concatenate([r for _, r, _ in traced])
    cols = np.concatenate([c for _, _, c in traced])
    offsets = np.concatenate([[0], np.cumsum([len(r) for _, r, _ in traced])])
    lat = np.rint(rows * STEP * 1e7).astype(np.int64)
    lon = np.rint(cols * cells.grid.step_lon * 1e7).astype(np.int64)
    arcs = Arcs([Rings(lat, lon, offsets)])

    def metres(lat_e7, lon_e7):
        y = np.asarray(lat_e7) / 1e7
        return np.asarray(lon_e7) / 1e4 * KM_PER_DEGREE * np.cos(np.radians(y)), y * 1e3 * KM_PER_DEGREE

    kept = arcs.rings(arcs.simplify(smooth_m, metres))[0]
    mine = {}
    for owner, ring in zip(owners, kept, strict=True):
        if len(np.unique(ring)) >= 3:
            mine.setdefault(owner, []).append(np.stack([arcs.lon[ring] / 1e7, arcs.lat[ring] / 1e7], 1))
    records = [(shapes, ids(owner)) for owner, shapes in sorted(mine.items()) if _has_shell(shapes)]
    built = polygons.to_features(records, 0.0, _Degrees)
    out = [o for o, shapes in sorted(mine.items()) if _has_shell(shapes)]
    return {o: Feature(f.outlines, {}, f.id) for o, f in zip(out, built, strict=True)}


def _has_shell(shapes):
    return any(polygons.signed_area(r) < 0 for r in shapes)


def rings(cells):
    """[(owner, rows, cols)]: each owner's rings as fine corners, its cells on the right (outer rings
    clockwise), by owner and first corner. Where two of its cells touch at a corner only, they are apart."""
    owner, start, heading = _edges(cells)
    if not len(owner):
        return []
    after = _next(owner, start, heading)
    out, seen = [], np.zeros(len(owner), dtype=bool)
    follow, done = after.tolist(), seen.tolist()
    for first in range(len(follow)):
        if done[first]:
            continue
        ring, at = [], first
        while not done[at]:
            done[at] = True
            ring.append(at)
            at = follow[at]
        ring = np.array(ring, dtype=np.int64)
        out.append((int(owner[first]), start[ring, 0], start[ring, 1]))
    return out


# headings: 0 north, 1 east, 2 south, 3 west; rows grow northward
_STEP = np.array([(1, 0), (0, 1), (-1, 0), (0, -1)], dtype=np.int64)


def _edges(cells):
    """Every fine side between an owned cell and another owner: (owner, start corner, heading), the
    owner's cell on the right, sorted by owner, corner, heading."""
    r, c, s, owner = cells.leaves()
    owners = np.concatenate([owner, [-1]])
    parts = []
    # side: the neighbour's direction; the edge's heading with the cell on its right; the start corner
    for (i, j), heading in (((0, -1), 0), ((1, 0), 1), ((0, 1), 2), ((-1, 0), 3)):
        live = np.flatnonzero(owner >= 0)
        # a side whole against a leaf of the same owner and at least its size has no border
        row = np.where(i > 0, r + s, r + min(i, 0))[live]
        col = np.where(j > 0, c + s, c + min(j, 0))[live]
        leaf = cells.find(row, col)
        inner = (owners[leaf] == owner[live]) & (leaf >= 0)
        inner &= s[np.maximum(leaf, 0)] >= s[live]
        live, row, col = live[~inner], row[~inner], col[~inner]
        step = np.repeat(np.arange(len(live)), s[live])
        first = np.cumsum(s[live]) - s[live]
        k = np.arange(len(step)) - first[step]
        y = row[step] + (k if i == 0 else 0)
        x = col[step] + (k if j == 0 else 0)
        mine = owner[live][step]
        border = owners[cells.find(y, x)] != mine
        y, x, mine = y[border] - i, x[border] - j, mine[border]  # the owner's own fine cell
        corner = {0: (0, 0), 1: (1, 0), 2: (1, 1), 3: (0, 1)}[heading]
        parts.append(np.stack([mine, y + corner[0], x + corner[1], np.full(len(y), heading)], 1))
    edges = np.concatenate(parts)
    edges = edges[np.lexsort(edges.T[::-1])]
    return edges[:, 0], edges[:, 1:3], edges[:, 3]


def _next(owner, start, heading):
    """The edge each edge goes on with: at its end corner, the owner's edge turning right first, then
    straight on, then left."""
    end = start + _STEP[heading]
    span = int(max(start[:, 1].max(), end[:, 1].max()) - min(start[:, 1].min(), end[:, 1].min())) + 1
    low_r, low_c = min(start[:, 0].min(), end[:, 0].min()), min(start[:, 1].min(), end[:, 1].min())
    _, code = np.unique(owner, return_inverse=True)
    tall = int(max(start[:, 0].max(), end[:, 0].max()) - low_r) + 1

    def keyed(points, h):
        return ((code * tall + points[:, 0] - low_r) * span + points[:, 1] - low_c) * 4 + h

    keys = keyed(start, heading)  # sorted, as the edges are
    after = np.full(len(owner), -1, dtype=np.int64)
    for turn in (1, 0, 3):
        want = keyed(end, (heading + turn) % 4)
        at = np.minimum(np.searchsorted(keys, want), len(keys) - 1)
        hit = (keys[at] == want) & (after < 0)
        after[hit] = at[hit]
    if (after < 0).any():
        raise ValueError("a border ran into a dead end: the cells' edges don't close")
    return after
