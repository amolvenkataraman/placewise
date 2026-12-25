"""Which town each evidence point's text means.

A text means the GeoNames city of that name whose reach the point is in (nearest by distance over reach;
the reach grows with the square root of the population). A text no city answers to there, but that many
points close together use, is a town of its own (GeoNames' cities1000 leaves small towns out). The rest
says nothing: states and regions given as towns, sections of a city, typing errors, texts scattered over
the country.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from ..sources.evidence import encode
from . import gazetteer as gz

EARTH_KM = 6371.0088
REACH_KM, REACH_PER_ROOT = 4.0, 0.025  # reach = 4 km + 0.025 km x sqrt(population): 1 M people, 29 km
OWN_BIN = 0.05  # degrees: points of one unlinked text in touching bins are one town
OWN_POINTS, OWN_SPREAD_KM = 8, 20.0
AREAS = (" region", " province", " governorate", " division", " visayas")  # never a town's own name
NONE = -1


@dataclass
class Towns:
    """Every town the evidence names: the gazetteer's rows first, then the ones of its own."""

    ids: list  # geonames id, "" for a town of its own
    names: list
    lat: np.ndarray
    lon: np.ndarray
    reach_km: np.ndarray

    def __len__(self):
        return len(self.ids)


def km(lat0, lon0, lat1, lon1):
    """Great-circle distances in km (degrees in, arrays)."""
    a, b = np.radians(lat0), np.radians(lat1)
    h = np.sin((b - a) / 2) ** 2 + np.cos(a) * np.cos(b) * np.sin(np.radians(lon1 - lon0) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


def reach(population):
    return REACH_KM + REACH_PER_ROOT * np.sqrt(population)


def link(gazetteer, lat, lon, texts, sections=None):
    """(town row per point, NONE where the text names none; Towns). `texts`: evidence.Texts, a
    pyarrow string column or a list. `sections`: the city a section's name means, by row (refine.parents);
    without it a section's name says nothing."""
    texts = encode(texts)
    codes, table = texts.codes, texts.table
    town = _cities(gazetteer, lat, lon, codes, table)
    own = _own_names(gazetteer, table)
    named = np.flatnonzero(own[codes] >= 0)
    clusters, at = _clusters(lat[named], lon[named], own[codes[named]])
    home = _homes(
        gazetteer, clusters, at, town[named], [table[c] for c in codes[named][_firsts(clusters, len(at))]]
    )
    fresh = np.cumsum(home == NONE) - 1 + len(gazetteer)  # the clusters no city answers for
    joined = np.where(home == NONE, fresh, home)
    here = (town[named] == NONE) & (clusters >= 0)
    town[named[here]] = joined[clusters[here]]
    left = named[here][town[named[here]] >= len(gazetteer)]
    clusters = town[left] - len(gazetteer)
    at = at[home == NONE]
    label = _labels(codes[left], clusters, table, len(at))
    linked = np.flatnonzero((town >= 0) & (town < len(gazetteer)))
    if sections is not None:
        town[linked] = sections[town[linked]]
    else:
        town[linked] = np.where(gazetteer.section[town[linked]], NONE, town[linked])
    towns = Towns(
        ids=[*gazetteer.ids, *([""] * len(label))],
        names=[*gazetteer.names, *label],
        lat=np.concatenate([gazetteer.lat, at[:, 0]]),
        lon=np.concatenate([gazetteer.lon, at[:, 1]]),
        reach_km=np.concatenate([reach(gazetteer.population), np.full(len(label), REACH_KM)]),
    )
    return town, towns


def _firsts(clusters, count):
    """The first point of each cluster."""
    order = np.argsort(clusters, kind="stable")
    return order[np.searchsorted(clusters[order], np.arange(count))]


def _homes(g, clusters, at, town, texts):
    """Per cluster of one name, the city it is: the one most of its points mean already, else the
    nearest of that name within twice its reach, else NONE (a town of its own)."""
    home = np.full(len(at), NONE, dtype=np.int64)
    known = np.flatnonzero((clusters >= 0) & (town >= 0))
    if len(known):
        pairs, count = np.unique(np.stack([clusters[known], town[known]], 1), axis=0, return_counts=True)
        order = np.lexsort((pairs[:, 1], -count, pairs[:, 0]))
        first = order[np.unique(pairs[order, 0], return_index=True)[1]]
        home[pairs[first, 0]] = pairs[first, 1]
    limit = 2 * reach(g.population)
    for i in np.flatnonzero(home == NONE).tolist():
        rows = np.array(sorted({r for f in gz.forms(texts[i]) for r in g.by_key.get(f, ())}), dtype=np.int64)
        rows = rows[~g.section[rows]] if len(rows) else rows
        if len(rows):
            far = km(at[i, 0], at[i, 1], g.lat[rows], g.lon[rows]) / limit[rows]
            if far.min() <= 1.0:
                home[i] = rows[int(np.argmin(far))]
    return home


def _cities(g, lat, lon, codes, table):
    """The best city per point: over each text's readings in order, the first with a city in reach."""
    town = np.full(len(codes), NONE, dtype=np.int64)
    candidates = [[g.by_key[f] for f in gz.forms(t) if f in g.by_key] for t in table]
    limit = reach(g.population)
    for level in range(max((len(c) for c in candidates), default=0)):
        pairs = [(c, r) for c, lists in enumerate(candidates) if len(lists) > level for r in lists[level]]
        pair = np.array(pairs, dtype=np.int64)
        start = np.searchsorted(pair[:, 0], np.arange(len(table) + 1))
        size = np.diff(start)
        todo = np.flatnonzero((town == NONE) & (size[codes] > 0))
        for s in range(0, len(todo), 500_000):
            rows = todo[s : s + 500_000]
            count = size[codes[rows]]
            who = np.repeat(np.arange(len(rows)), count)
            first = np.cumsum(count) - count
            city = pair[np.arange(len(who)) - first[who] + start[codes[rows]][who], 1]
            score = km(lat[rows][who], lon[rows][who], g.lat[city], g.lon[city]) / limit[city]
            score = np.where(g.section[city], score + 1.0, score)  # a real town of the name goes first
            order = np.lexsort((city, score, who))
            best = order[np.searchsorted(who[order], np.arange(len(rows)))]
            ok = score[best] <= np.where(g.section[city[best]], 2.0, 1.0)
            town[rows[ok]] = city[best][ok]
    return town


def _own_names(g, table):
    """Per text, a number for its bare key when it may name a town, else -1: not empty, not a state,
    more than a number."""
    keys = [gz.bare(gz.key(t)) for t in table]
    order = {k: i for i, k in enumerate(sorted(set(keys)))}

    def may(k, text):
        if gz.key(text).endswith(AREAS):
            return False
        return (
            len(k) > 1
            and not k.replace(" ", "").isdigit()
            and not g.states.intersection((k, *gz.forms(text)))
        )

    return np.array([order[k] if may(k, t) else -1 for k, t in zip(keys, table, strict=True)], dtype=np.int64)


def _clusters(lat, lon, name):
    """Points of one name in touching OWN_BIN bins, as clusters: (cluster per point or -1, the clusters'
    median points). Small or wide clusters are none."""
    out, points = np.full(len(lat), -1, dtype=np.int64), []
    if not len(lat):
        return out, np.zeros((0, 2))
    r, c = np.floor(lat / OWN_BIN).astype(np.int64), np.floor(lon / OWN_BIN).astype(np.int64)
    bins, inverse = np.unique(np.stack([name, r, c], 1), axis=0, return_inverse=True)
    at = {tuple(b): i for i, b in enumerate(bins.tolist())}
    parent = list(range(len(bins)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for (n, y, x), i in at.items():
        for dy, dx in ((0, 1), (1, -1), (1, 0), (1, 1)):
            j = at.get((n, y + dy, x + dx))
            if j is not None:
                a, b = sorted((root(i), root(j)))
                parent[b] = a
    group = np.array([root(i) for i in range(len(bins))], dtype=np.int64)[inverse.ravel()]
    order = np.argsort(group, kind="stable")
    _, first = np.unique(group[order], return_index=True)
    for rows in np.split(order, first[1:]):
        if len(rows) < OWN_POINTS:
            continue
        mid = float(np.median(lat[rows])), float(np.median(lon[rows]))
        if np.quantile(km(lat[rows], lon[rows], *mid), 0.9) <= OWN_SPREAD_KM:
            out[rows] = len(points)
            points.append(mid)
    return out, np.array(points, dtype=np.float64).reshape(-1, 2)


def _labels(codes, clusters, table, count):
    """Each cluster's commonest spelling (the first in order on a tie)."""
    seen = defaultdict(Counter)
    for cluster, code in zip(clusters.tolist(), codes.tolist(), strict=True):
        if cluster >= 0:
            seen[cluster][table[code]] += 1
    return [min(seen[i].items(), key=lambda kv: (-kv[1], kv[0]))[0] for i in range(count)]
