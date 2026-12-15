"""The coverage metrics: every number `packbuild coverage` reports is defined here, once.

The world is sampled as cells (packbuild.coverage.grid): cell i has a population p_i (people,
GHS-POP), a land area a_i (km²), the country c_i a worldview reports it in (or none), and, for
every coverage key k (a layer, an admin level, a name language: packbuild.coverage.layers), a
presence x_ik in {0, 1}: whether the packs answer that key at the cell's centre.

- **Population-weighted** coverage of key k in country C:

      P(C, k) = sum_{i: c_i = C} p_i x_ik / sum_{i: c_i = C} p_i

  the share of C's people living where k is answered.
- **Area-weighted** coverage over a mask M (`land` today; `eez` once a maritime source exists):

      A_M(C, k) = sum_{i in M, c_i = C} a_i x_ik / sum_{i in M, c_i = C} a_i

- **Feature-count** coverage of attribute t (a name in a language, a population, a link to its
  admin1 ...) in a layer L:

      F(C, L, t) = |{f in L: country(f) = C, t(f)}| / |{f in L: country(f) = C}|

- **Reference agreement** of a subject s (the packs' answer) with a reference r (an independent
  answer for the same question, checked locally and never shipped), weighted by w (p, a, or 1 per
  cell):

      G(C) = sum_{i: c_i = C, r_i present} w_i [s_i = r_i] / sum_{i: c_i = C, r_i present} w_i

  a cell where the subject has no answer counts as a disagreement.

The world figure of each metric is the same formula over every cell (or feature), whatever its
country, so cells no country claims count in the world's denominator. A share whose denominator
is 0 (a country too small to hold a cell's centre, a layer with no features there) is None:
unmeasured, never 0 or 1.
"""

from dataclasses import dataclass, field

import numpy as np

# the area masks a share can be taken over; None: no source yet (the hook for maritime layers)
LAND = "land"
EEZ = "eez"
MASKS = {LAND: "cells of the population grid's land (GHS-POP cells with data)", EEZ: None}


def share(numerator, denominator):
    """numerator / denominator, None where the denominator is 0 (element-wise for arrays: an
    object array of floats and Nones)."""
    num, den = np.asarray(numerator, dtype=np.float64), np.asarray(denominator, dtype=np.float64)
    if num.ndim == 0:
        return float(num / den) if den > 0 else None
    out = np.full(num.shape, None, dtype=object)
    ok = np.broadcast_to(den, num.shape) > 0
    out[ok] = (num / np.where(den > 0, den, 1.0))[ok]
    return out


@dataclass
class Sums:
    """Weighted sums per group (a country, or `n` for cells in none) and key:
    `total[g]` = sum of w over the group's cells, `present[g, k]` = sum of w x_k over them.
    P and A above are `present / total`; feed cells in any number of batches."""

    groups: int
    keys: int
    total: np.ndarray = field(init=False)
    present: np.ndarray = field(init=False)

    def __post_init__(self):
        self.total = np.zeros(self.groups + 1)
        self.present = np.zeros((self.groups + 1, self.keys))

    def add(self, group, weight, presence):
        """Cells with group ids `group` (-1: in no group), weights `weight` and a boolean
        presence matrix (cells, keys)."""
        g = np.where(np.asarray(group) < 0, self.groups, group)
        w = np.asarray(weight, dtype=np.float64)
        self.total += np.bincount(g, weights=w, minlength=self.groups + 1)
        presence = np.asarray(presence, dtype=bool).reshape(len(g), self.keys)
        for k in range(self.keys):
            self.present[:, k] += np.bincount(g, weights=w * presence[:, k], minlength=self.groups + 1)

    def subtract(self, group, weight, presence):
        """Take cells back out (a worldview's sums are the de facto ones with its changed cells
        moved: subtract them under their de facto country, add them under the view's)."""
        self.add(group, -np.asarray(weight, dtype=np.float64), presence)

    def copy(self):
        out = Sums(self.groups, self.keys)
        out.total, out.present = self.total.copy(), self.present.copy()
        return out

    def shares(self):
        """(groups + 1, keys): P or A per group and key, None where the group has no weight."""
        return share(self.present, self.total[:, None])

    def world(self):
        """(total, present per key) over every cell, those in no group included."""
        return float(self.total.sum()), self.present.sum(axis=0)


def feature_shares(country, has):
    """Feature-count F per country: {country: (features, with the attribute, share)} for one
    layer and attribute, plus "*" for the whole layer. `country` is each feature's country code
    ("" for none), `has` each feature's boolean."""
    country = np.asarray(country, dtype=object)
    has = np.asarray(has, dtype=bool)
    out = {}
    for code in sorted(set(country.tolist())):
        mine = country == code
        n, k = int(mine.sum()), int(has[mine].sum())
        out[code] = (n, k, share(k, n))
    n, k = len(has), int(has.sum())
    out["*"] = (n, k, share(k, n))
    return out


@dataclass
class Agreement:
    """Reference agreement G, accumulated over cells: per group, the weight of cells where the
    reference answers, and of those where the subject gives the same answer. Weights are kept
    separately for population, area and the plain count of cells."""

    groups: int
    weights: tuple = ("population", "area", "cells")
    answered: np.ndarray = field(init=False)
    agreed: np.ndarray = field(init=False)

    def __post_init__(self):
        self.answered = np.zeros((self.groups + 1, len(self.weights)))
        self.agreed = np.zeros((self.groups + 1, len(self.weights)))

    def add(self, group, weights, subject, reference):
        """Cells with group ids, a (cells, len(self.weights)) weight matrix, and the subject's and
        reference's answers (any comparable values; None or "" for no answer)."""
        g = np.where(np.asarray(group) < 0, self.groups, group)
        ref = np.asarray(reference, dtype=object)
        sub = np.asarray(subject, dtype=object)
        answered = np.array([r is not None and r != "" for r in ref], dtype=bool)
        same = answered & (sub == ref)
        w = np.asarray(weights, dtype=np.float64).reshape(len(g), len(self.weights))
        for j in range(len(self.weights)):
            self.answered[:, j] += np.bincount(g, weights=w[:, j] * answered, minlength=self.groups + 1)
            self.agreed[:, j] += np.bincount(g, weights=w[:, j] * same, minlength=self.groups + 1)

    def shares(self):
        """(groups + 1, weights): G per group and weight, None where the reference never answers."""
        return share(self.agreed, self.answered)

    def world(self):
        return share(self.agreed.sum(axis=0), self.answered.sum(axis=0))
