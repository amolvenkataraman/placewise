"""Who owns a point: a vote of the evidence around it.

The evidence is first gathered into spots (points about 100 m apart or less with one town are one spot),
so a mall's 300 shops, or the default point a geocoder gives 5,000 of them, count as a few voices. The
NEAREST spots of a point then vote, each with

    weight = sqrt(points, at most CAP) x exp(-(distance / bandwidth)^2)

where the bandwidth is the distance of the BAND-th nearest spot: a street apart in a city, kilometres in the
country. A town's total is lowered with the distance to the town itself, in units of its reach, which
settles ties for the town that is there. `Vote` keeps the winner, its share of the votes, and how far the
evidence was: what the threshold is learned on (packbuild.drawn.threshold).
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .link import EARTH_KM, NONE, km

SPOT = 1e-3  # degrees
CAP = 9
NEAREST, BAND = 12, 5
MIN_BAND_KM = 0.15
ANCHOR = 0.35  # how much one reach of distance to the town costs its total (exponent)
CHUNK = 40_000


def sphere(lat, lon):
    """Points on the sphere, km: straight distances stand in for the ground's over a vote's reach."""
    la, lo = np.radians(lat), np.radians(lon)
    return EARTH_KM * np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


@dataclass
class Vote:
    town: np.ndarray  # the winner's row, NONE without evidence
    share: np.ndarray  # its share of the votes
    near_km: np.ndarray  # the winner's nearest spot
    band_km: np.ndarray  # the BAND-th nearest spot

    def take(self, rows):
        return Vote(self.town[rows], self.share[rows], self.near_km[rows], self.band_km[rows])


class Evidence:
    """The spots of the points that name a town, ready to vote. `part` (one number per point, and later
    per query) keeps votes inside a higher unit: a spot of another part never votes."""

    def __init__(self, lat, lon, town, towns, part=None, nearest=NEAREST, band=BAND, anchor=ANCHOR):
        self.towns, self.nearest, self.band, self.anchor = towns, nearest, band, anchor
        lat, lon, town = (np.asarray(a) for a in (lat, lon, town))
        part = np.zeros(len(town), dtype=np.int64) if part is None else np.asarray(part, dtype=np.int64)
        ok = town != NONE
        lat, lon, town, part = lat[ok], lon[ok], town[ok], part[ok]
        r, c = np.floor(lat / SPOT).astype(np.int64), np.floor(lon / SPOT).astype(np.int64)
        place = ((part + 1) << 42) + ((r + (1 << 20)) << 21) + c + (1 << 20)
        order = np.lexsort((town, place))
        fresh = np.ones(len(order), dtype=bool)
        fresh[1:] = (np.diff(place[order]) != 0) | (np.diff(town[order]) != 0)
        inverse = np.empty(len(order), dtype=np.int64)
        inverse[order] = np.cumsum(fresh) - 1
        first = order[fresh]
        self.count = count = np.bincount(inverse, minlength=len(first))
        self.lat = np.bincount(inverse, lat, len(first)) / count
        self.lon = np.bincount(inverse, lon, len(first)) / count
        self.town, self.part = town[first], part[first]
        self.weight = np.sqrt(np.minimum(count, CAP))
        self.trees = {}
        for p in np.unique(self.part).tolist():
            rows = np.flatnonzero(self.part == p)
            self.trees[p] = rows, cKDTree(sphere(self.lat[rows], self.lon[rows]))

    def __len__(self):
        return len(self.town)

    def vote(self, lat, lon, part=None):
        """The Vote at each point (degrees)."""
        lat, lon = np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64)
        part = np.zeros(len(lat), dtype=np.int64) if part is None else np.asarray(part)
        out = Vote(np.full(len(lat), NONE, dtype=np.int64), np.zeros(len(lat)),
                   np.full(len(lat), np.inf), np.full(len(lat), np.inf))  # fmt: skip
        for p, (rows, tree) in self.trees.items():
            here = np.flatnonzero(part == p)
            for s in range(0, len(here), CHUNK):
                self._chunk(out, here[s : s + CHUNK], lat, lon, rows, tree)
        return out

    def _chunk(self, out, at, lat, lon, rows, tree):
        k = min(self.nearest, len(rows))
        d, i = tree.query(sphere(lat[at], lon[at]), k=k)
        d, spot = d.reshape(len(at), k), rows[i.reshape(len(at), k)]
        band = np.maximum(d[:, min(self.band, k) - 1], MIN_BAND_KM)
        w = self.weight[spot] * np.exp(-((d / band[:, None]) ** 2))
        town = self.town[spot]
        same = town[:, :, None] == town[:, None, :]
        total = (w[:, None, :] * same).sum(2)
        away = km(lat[at][:, None], lon[at][:, None], self.towns.lat[town], self.towns.lon[town])
        total = total * np.exp(-self.anchor * away / self.towns.reach_km[town])
        # each town's total once: at its first (nearest) spot in the row
        first = np.argmax(same, axis=2) == np.arange(k)[None, :]
        best = _best(total, town)
        line = np.arange(len(at))
        out.town[at] = town[line, best]
        out.share[at] = total[line, best] / np.maximum((total * first).sum(1), 1e-300)
        out.near_km[at] = np.where(same[line, best], d, np.inf).min(1)
        out.band_km[at] = band


def _best(total, town):
    """Each row's position of the largest total, the lowest town row on a tie."""
    top = total.max(1, keepdims=True)
    return np.where(total == top, town, np.iinfo(np.int64).max).argmin(1)
