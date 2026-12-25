"""The map of who owns what, as square cells of mixed size.

The finest cells are STEP degrees of latitude (about 150 m) high and as wide on the ground. The map starts
from cells 8 times that and splits a cell only where a neighbour has another owner, or a border of the
higher unit runs through it: inside a town one answer needs no detail, along its border every fine cell
is asked. `classify(lat, lon) -> owner` says who owns a point (NOBODY: the evidence is too thin).
"""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

STEP = 1.0 / 720.0  # degrees of latitude: 154 m
LEVELS = 4  # cell sizes 8, 4, 2, 1 fine cells
NOBODY = -1
OUTSIDE = -2  # no cell there
CROSSED = -3  # a finest cell the higher unit's border runs through: nobody's, and never given away
MIN_PART_KM2 = 1.0  # smaller pieces go to what surrounds them
KM_PER_DEGREE = 111.195
_BASE = 1 << 31


@dataclass(frozen=True)
class Grid:
    """Fine cell (row, col) has its south-west corner at (row * STEP, col * step_lon)."""

    step_lon: float

    @classmethod
    def at(cls, latitude):
        """The grid for a country around `latitude`: columns as wide as rows are high there."""
        return cls(1.0 / max(1, round(720.0 * float(np.cos(np.radians(latitude))))))

    def centre(self, row, col, size=1):
        return (row + size / 2) * STEP, (col + size / 2) * self.step_lon

    def cell(self, lat, lon):
        return (np.floor(np.asarray(lat) / STEP).astype(np.int64),
                np.floor(np.asarray(lon) / self.step_lon).astype(np.int64))  # fmt: skip

    def km2(self, row, size):
        """The area of cells, from their middle latitude."""
        high = KM_PER_DEGREE * STEP * size
        return high * KM_PER_DEGREE * self.step_lon * size * np.cos(np.radians((row + size / 2) * STEP))


def _key(row, col):
    return (np.asarray(row, dtype=np.int64) + (1 << 28)) * _BASE + np.asarray(col, dtype=np.int64) + (1 << 28)


def _unkey(key):
    return key // _BASE - (1 << 28), key % _BASE - (1 << 28)


class Cells:
    """The leaves: per level (0 the coarsest), sorted cell keys in that level's own units, and owners."""

    def __init__(self, grid, keys, owners):
        self.grid, self.keys, self.owners = grid, keys, owners

    def size(self, level):
        return 1 << (LEVELS - 1 - level)

    def leaves(self):
        """(row, col, size, owner) of every leaf, rows and columns in fine cells."""
        parts = []
        for level, (keys, owners) in enumerate(zip(self.keys, self.owners, strict=True)):
            s = self.size(level)
            r, c = _unkey(keys)
            parts.append((r * s, c * s, np.full(len(keys), s, dtype=np.int64), owners))
        return tuple(np.concatenate([p[k] for p in parts]) for k in range(4))

    def box(self):
        """(south, west, north, east) in degrees; an empty one for no cells."""
        r, c, s, _ = self.leaves()
        if not len(r):
            return 1.0, 1.0, 0.0, 0.0
        return (
            r.min() * STEP,
            c.min() * self.grid.step_lon,
            (r + s).max() * STEP,
            (c + s).max() * self.grid.step_lon,
        )

    def with_owners(self, owner):
        """The same leaves with other owners (in leaves() order)."""
        bounds = np.cumsum([0, *(len(k) for k in self.keys)])
        return Cells(self.grid, self.keys, [owner[a:b] for a, b in pairwise(bounds)])

    def find(self, row, col):
        """The leaf (index in leaves() order) holding each fine cell, -1 where none does."""
        out = np.full(len(row), -1, dtype=np.int64)
        base = 0
        for level, keys in enumerate(self.keys):
            if len(keys):
                shift = LEVELS - 1 - level
                want = _key(row >> shift, col >> shift)
                at = np.minimum(np.searchsorted(keys, want), len(keys) - 1)
                hit = keys[at] == want
                out[hit] = at[hit] + base
            base += len(keys)
        return out

    def owner_at(self, lat, lon):
        """Who owns each point (degrees); NOBODY outside every leaf."""
        leaf = self.find(*self.grid.cell(lat, lon))
        owners = np.concatenate([*self.owners, [NOBODY]])
        return owners[leaf]


def build(grid, lat, lon, reach_km, classify, part):
    """The Cells around the evidence points (degrees), out to `reach_km`: `classify(lat, lon)` gives
    owners, `part(lat, lon)` the higher unit of a point (negative: outside the country). A finest cell
    whose corners are not all in one unit is NOBODY's: no drawn border crosses the higher one."""
    top = 1 << (LEVELS - 1)
    row, col = grid.cell(lat, lon)
    keys = np.unique(_key(row // top, col // top))
    keys = _spread(keys, max(1, int(np.ceil(reach_km / (KM_PER_DEGREE * STEP * top)))))
    done_keys, done_owners = [], []
    for level in range(LEVELS):
        size = 1 << (LEVELS - 1 - level)
        r, c = _unkey(keys)
        whole = _whole(grid, r * size, c * size, size, part)
        y, x = grid.centre(r * size, c * size, size)
        owner = np.where(whole == OUTSIDE, OUTSIDE, NOBODY)
        ask = np.flatnonzero(whole >= 0)
        owner[ask] = classify(y[ask], x[ask])
        if level == LEVELS - 1:
            split = np.zeros(len(keys), dtype=bool)
            owner[whole == NOBODY] = CROSSED
        else:
            split = (whole == NOBODY) | _differs(keys, owner, done_keys, done_owners, level)
        keep = ~split & (owner != OUTSIDE)
        done_keys.append(keys[keep])
        done_owners.append(owner[keep])
        r, c = r[split], c[split]
        keys = np.unique(np.concatenate([_key(2 * r + i, 2 * c + j) for i in (0, 1) for j in (0, 1)]))
    return Cells(grid, done_keys, done_owners)


def _spread(keys, n):
    r, c = _unkey(keys)
    span = range(-n, n + 1)
    keys = np.unique(np.concatenate([_key(r + d, c) for d in span]))
    r, c = _unkey(keys)
    return np.unique(np.concatenate([_key(r, c + d) for d in span]))


def _whole(grid, row, col, size, part):
    """The one higher unit all four corners and the centre are in; OUTSIDE when all are outside, NOBODY
    when they differ."""
    corners = np.concatenate([_key(row + i, col + j) for i in (0, size) for j in (0, size)])
    corner, at = np.unique(corners, return_inverse=True)  # neighbours share theirs
    r, c = _unkey(corner)
    found = part(r * STEP, c * grid.step_lon)[at.ravel()].reshape(4, len(row))
    asked = np.maximum(np.concatenate([part(*grid.centre(row, col, size))[None], found]), NOBODY)
    same = (asked == asked[0]).all(0)
    return np.where(same, np.where(asked[0] < 0, OUTSIDE, asked[0]), NOBODY)


def _differs(keys, owner, done_keys, done_owners, level):
    """Whether any of a cell's 8 neighbours, of its size or bigger, has another owner."""
    r, c = _unkey(keys)
    out = np.zeros(len(keys), dtype=bool)
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            if i or j:
                theirs = _look(keys, owner, r + i, c + j)
                for up in range(1, level + 1):
                    miss = theirs == OUTSIDE
                    k, o = done_keys[level - up], done_owners[level - up]
                    theirs[miss] = _look(k, o, (r[miss] + i) >> up, (c[miss] + j) >> up)
                out |= (theirs != owner) & (theirs != OUTSIDE)
    return out


def _look(keys, owner, row, col):
    if not len(keys):
        return np.full(len(row), OUTSIDE, dtype=np.int64)
    want = _key(row, col)
    at = np.minimum(np.searchsorted(keys, want), len(keys) - 1)
    return np.where(keys[at] == want, owner[at], OUTSIDE)


def neighbours(cells):
    """Pairs (leaf, neighbouring leaf, shared side in fine cells), each touching pair once or twice: a
    leaf finds the ones of its size or bigger."""
    r, c, s, _ = cells.leaves()
    out = []
    for i, j in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        row = np.where(i < 0, r - 1, np.where(i > 0, r + s, r))
        col = np.where(j < 0, c - 1, np.where(j > 0, c + s, c))
        other = cells.find(row, col)
        ok = np.flatnonzero(other >= 0)
        ok = ok[s[other[ok]] >= s[ok]]
        out.append(np.stack([ok, other[ok], s[ok]], 1))
    return np.concatenate(out)


def tidy(cells, min_km2=MIN_PART_KM2, rounds=3):
    """`cells` with every piece smaller than `min_km2`, a town's or nobody's, given to the neighbour it
    shares most of its edge with: specks of misread texts, and pinholes. A piece at the map's edge or
    only touching other small pieces waits for the next round."""
    r, _, s, owner = cells.leaves()
    owner = owner.copy()
    area = cells.grid.km2(r, s)
    pairs = neighbours(cells)
    a, b, side = pairs.T
    for _ in range(rounds):
        same = owner[a] == owner[b]
        links = coo_matrix((np.ones(int(same.sum())), (a[same], b[same])), shape=(len(owner), len(owner)))
        count, piece = connected_components(links, directed=False)
        size = np.bincount(piece, area, count)
        fixed = np.bincount(piece, owner == CROSSED, count) > 0
        small = (size < min_km2) & ~fixed
        x, y = np.concatenate([a[~same], b[~same]]), np.concatenate([b[~same], a[~same]])
        w = np.concatenate([side[~same], side[~same]])
        ok = small[piece[x]] & ~small[piece[y]] & ~fixed[piece[y]]
        if not ok.any():
            break
        key = np.stack([piece[x[ok]], owner[y[ok]]], 1)
        found, at = np.unique(key, axis=0, return_inverse=True)
        shared = np.bincount(at.ravel(), w[ok], len(found))
        order = np.lexsort((found[:, 1], -shared, found[:, 0]))
        first = order[np.unique(found[order, 0], return_index=True)[1]]
        new = np.full(count, OUTSIDE, dtype=np.int64)
        new[found[first, 0]] = found[first, 1]
        owner = np.where(new[piece] == OUTSIDE, owner, new[piece])
    return cells.with_owners(np.where(owner == CROSSED, NOBODY, owner))
