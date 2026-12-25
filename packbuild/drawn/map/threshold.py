"""How much evidence is enough to draw, learned per country from its own withheld blocks.

Every withheld point (packbuild.drawn.blocks, both sizes) is asked with its block's evidence gone. The
answers fall into cells of a table: the winner's share of the votes, and how far the evidence was. The
share of right answers in each, made to grow with the vote's share, is how often an answer of that kind
is right. A map cell is drawn when its kind reaches the lowest cut that keeps all drawn ground, weighted by
people, at TARGET for the small blocks and for the big ones; a kind right less than FLOOR of the time is
never drawn, whatever the total allows.
"Right" is what the withheld point's own text says, so typing errors in the texts count against the map.
"""

from dataclasses import dataclass

import numpy as np

from ..names.link import NONE
from . import blocks

TARGET = 0.95
FLOOR = 0.75
SHARES = (0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.94, 0.97, 0.985, 0.995)
BANDS_KM = (0.0, 0.3, 0.6, 1.2, 2.4, 4.8)
MAX_BAND_KM = 8.0  # farther than this from its evidence, nothing is drawn
LEARN = (0, 2, 3)  # the folds of blocks it is learned on; measure tests on another
PRIOR = 20.0  # a kind starts as this many points answered as its row's average is


@dataclass
class Sample:
    """The withheld points of one country: what the vote said, and what their own text says."""

    vote: object  # vote.Vote
    truth: np.ndarray
    people: np.ndarray  # people each point stands for
    density: np.ndarray  # people per km2 around it
    size_km: np.ndarray
    rows: np.ndarray  # the points, as rows of the evidence


@dataclass
class Table:
    right: np.ndarray  # (bands, shares): how often such an answer is right
    cut: float

    def chance(self, vote):
        """How often an answer like each of the vote's is right; 0 where nothing may be drawn."""
        s = np.searchsorted(SHARES, vote.share, side="right") - 1
        b = np.searchsorted(BANDS_KM, np.minimum(vote.band_km, 1e9), side="right") - 1
        out = self.right[b, s]
        return np.where((vote.town == NONE) | (vote.band_km > MAX_BAND_KM), 0.0, out)

    def drawn(self, vote):
        return self.chance(vote) >= self.cut


def withheld(lat, lon, town, make_evidence, squares, folds=(0,), part=None, never=NONE):
    """The Sample of the blocks of `folds`: each fold's blocks taken out together, the evidence made
    again without them (`make_evidence(keep)`), and the vote asked at the points taken out. A point of the
    `never` drawn unit names no town, so it can't say whether one is right; an answer of it is no drawing."""
    parts = []
    for size in blocks.SIZES_KM:
        fold = blocks.fold(blocks.number(*blocks.of(lat, lon, size)))
        for f in folds:
            out = np.flatnonzero((fold == f) & (town != NONE) & (town != never))
            if not len(out):
                continue
            vote = make_evidence(fold != f).vote(lat[out], lon[out], None if part is None else part[out])
            vote.town[vote.town == never] = NONE
            people, density = blocks.people_per_point(lat[out], lon[out], squares)
            parts.append((vote, town[out], people, density, np.full(len(out), size), out))
    if not parts:
        raise ValueError("no withheld blocks: too few points to learn a threshold from")
    vote = type(parts[0][0])(*(np.concatenate([getattr(p[0], f) for p in parts])
                               for f in ("town", "share", "near_km", "band_km")))  # fmt: skip
    return Sample(vote, *(np.concatenate([p[k] for p in parts]) for k in range(1, 6)))


def learn(sample, target=TARGET, floor=FLOOR):
    """The Table of a Sample."""
    right = sample.vote.town == sample.truth
    s = np.searchsorted(SHARES, sample.vote.share, side="right") - 1
    b = np.searchsorted(BANDS_KM, np.minimum(sample.vote.band_km, 1e9), side="right") - 1
    shape = len(BANDS_KM), len(SHARES)
    count = np.bincount(b * shape[1] + s, minlength=shape[0] * shape[1]).reshape(shape).astype(np.float64)
    good = np.bincount(b * shape[1] + s, right, shape[0] * shape[1]).reshape(shape)
    column = (good.sum(0) + 1.0) / (count.sum(0) + 2.0)  # over every distance
    rate = (good + PRIOR * column) / (count + PRIOR)
    rate = np.stack([_rising(r, c + PRIOR) for r, c in zip(rate, count, strict=True)])
    table = Table(rate, 1.1)
    chance = table.chance(sample.vote)
    weight, sizes = np.maximum(sample.people, 1e-9), np.unique(sample.size_km).tolist()
    for cut in np.unique(chance)[::-1].tolist():  # lower and lower, while each size stays right enough
        inside = chance >= cut
        if cut < floor or any(_short(weight, right, inside & (sample.size_km == s), target) for s in sizes):
            break
        table.cut = cut
    return table


def _short(weight, right, rows, target):
    return float((weight[rows] * right[rows]).sum()) < target * float(weight[rows].sum())


def _rising(values, weights):
    """The closest non-decreasing values (pool adjacent violators)."""
    pools = []
    for v, w in zip(values.tolist(), weights.tolist(), strict=True):
        pools.append([v, w, 1])
        while len(pools) > 1 and pools[-2][0] > pools[-1][0]:
            v1, w1, n1 = pools.pop()
            v0, w0, n0 = pools.pop()
            pools.append([(v0 * w0 + v1 * w1) / (w0 + w1), w0 + w1, n0 + n1])
    return np.concatenate([np.full(n, v) for v, _, n in pools])


def score(right, people):
    """The people-weighted share right, None for nobody."""
    total = float(people.sum())
    return float((people * right).sum()) / total if total > 0 else None
