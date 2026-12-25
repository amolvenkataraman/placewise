"""Whole blocks of ground withheld from the evidence, and what the method then says inside them.

Random points would flatter the method: a held-out shop has its neighbours left in. So square blocks of
1 km and of 3 km are withheld, every FOLDS-th one by a fixed hash of its position, everything in them goes,
and the vote is asked at the points taken out.
"""

import numpy as np

KM_PER_DEGREE = 111.195
SIZES_KM = (1.0, 3.0)
FOLDS = 10


def of(lat, lon, size_km):
    """(row, column) of each point's block: rows of equal latitude, columns as wide as the row's
    southern edge makes them."""
    step = size_km / KM_PER_DEGREE
    row = np.floor(np.asarray(lat, dtype=np.float64) / step).astype(np.int64)
    wide = step / np.maximum(np.cos(np.radians(row * step)), 0.01)
    return row, np.floor(np.asarray(lon, dtype=np.float64) / wide).astype(np.int64)


def number(row, col):
    """One id per block."""
    return (np.asarray(row) + (1 << 24)) * (1 << 26) + np.asarray(col) + (1 << 25)


def fold(ident, folds=FOLDS):
    """A fixed pseudo-random fold per block id (splitmix64)."""
    x = np.asarray(ident).astype(np.uint64) + np.uint64(0x9E3779B97F4A7C15)
    x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    return ((x ^ (x >> np.uint64(31))) % np.uint64(folds)).astype(np.int64)


def people_per_point(lat, lon, squares, size_km=1.0):
    """The people each point stands for: those of its block (`squares`: lat, lon, people), shared by the
    block's points; and the block's people per km2."""
    mine = number(*of(lat, lon, size_km))
    theirs = number(*of(squares[0], squares[1], size_km))
    blocks, at, count = np.unique(mine, return_inverse=True, return_counts=True)
    where = np.searchsorted(blocks, theirs)
    where[where == len(blocks)] = 0
    hit = blocks[where] == theirs if len(blocks) else np.zeros(len(theirs), dtype=bool)
    people = np.bincount(where[hit], squares[2][hit], len(blocks))
    at = at.ravel()
    return (people / count)[at], (people / size_km**2)[at]
