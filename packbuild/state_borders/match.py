"""Which admin1 of the world pack a state is: the one most of its people are in by the old outline,
where most of that one's people are in the state too. A state that shares its ground with several
(a merger, a new province) is listed, and the record says what it is."""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

SAME = 0.5  # of both sides' people, for a state to be an admin1


@dataclass(frozen=True)
class Pair:
    state: str  # the record's key
    row: int  # the world pack's admin1 row, or -1
    people: float
    of_state: float  # the share of the state's people
    of_admin1: float  # the share of the admin1's


def world_rows(world, cells):
    """Per cell, the world pack's admin1 row by its own outlines, or -1."""
    return np.asarray(world["admin1"].query(cells.lat, cells.lon), dtype=np.int64)


def pairs(states, rows, people):
    """The Pairs of per-cell states (None: in none) and world rows, by people, most first."""
    total, by_state, by_row = defaultdict(float), defaultdict(float), defaultdict(float)
    for s, r, p in zip(states, rows.tolist(), people.tolist(), strict=True):
        if s is None:
            continue
        total[s, r] += p
        by_state[s] += p
    for r, p in zip(rows.tolist(), people.tolist(), strict=True):
        by_row[r] += p
    out = [Pair(s, r, p, p / by_state[s], p / by_row[r]) for (s, r), p in total.items()]
    return sorted(out, key=lambda x: (-x.people, x.state, x.row))


def links(found):
    """{state: its Pair} of the states that are one admin1: SAME of the people on both sides."""
    return {x.state: x for x in reversed(found) if x.row >= 0 and x.of_state >= SAME and x.of_admin1 >= SAME}


def cell_states(shapes, keys, cells):
    """Per cell the state of the unit holding it, or None."""
    import shapely

    kept = [k for k in range(len(shapes)) if keys[k] is not None]
    tree = shapely.STRtree([shapes[k] for k in kept])
    points = shapely.points(np.round(cells.lon * 1e7), np.round(cells.lat * 1e7))
    at, unit = tree.query(points, predicate="intersects")
    out = [None] * len(cells)
    for i, u in zip(at[::-1].tolist(), unit[::-1].tolist(), strict=True):
        out[i] = keys[kept[u]]
    return out


def problems(doc, found, ids):
    """What the record links against its overlap: a linked state must hold SAME of its own people in
    that admin1, or say why (`why`). `ids`: the world's admin1 ids by row."""
    share, best = {}, {}
    for x in found:
        name = ids[x.row] if x.row >= 0 else ""
        share[x.state, name] = x.of_state
        best.setdefault(x.state, (name, x.of_state))
    out = []
    known = set(ids)
    for key, entry in sorted(doc["states"].items()):
        if entry["id"] in known and share.get((key, entry["id"]), 0.0) < SAME and not entry.get("why"):
            where, part = best.get(key, ("nothing", 0.0))
            out.append(f"{key} is {entry['id']}, but {part:.0%} of its people are in {where}")
    return out
