"""Small array helpers the engine's Python side shares."""

import numpy as np


def best_per_query(q, value, n):
    """For pairs (q, value), the position of the smallest value per q: an (n,) array, -1 where q
    has no pair. Ties go to the earlier pair."""
    best = np.full(n, -1, dtype=np.int64)
    if len(q):
        order = np.lexsort((np.arange(len(q)), value, q))
        first = np.flatnonzero(np.diff(q[order], prepend=-1))
        best[q[order][first]] = order[first]
    return best
