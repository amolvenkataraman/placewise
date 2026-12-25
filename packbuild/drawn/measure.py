"""How right a drawing is where it had no evidence: whole blocks withheld, borders drawn without them, the
outlines asked at the points taken out.

The threshold is learned on the blocks of three folds and the map tested on another, so no point is used
twice. Each point stands for the people of its block (GHS-POP). A right answer is the town the point's own
text means; `official(lat, lon, unit rows)` may judge instead, where official borders are open. `today`
gives the released packs' answer at the same points, for the same test.
"""

import json
import logging
from dataclasses import dataclass

import numpy as np

from . import draw as dr
from .map import blocks, threshold
from .map import cells as cl
from .names import codes
from .names import gazetteer as gz
from .names.link import NONE

log = logging.getLogger(__name__)
TEST = 1  # not one of threshold.LEARN
MOST_ASKED = 40_000
DENSITIES = (("under 300", 0, 300), ("300 to 1,500", 300, 1500), ("over 1,500", 1500, np.inf))


@dataclass
class Tested:
    size_km: float
    rows: np.ndarray  # evidence rows of the withheld points
    town: np.ndarray  # what the outlines say, NONE where nothing is drawn
    people: np.ndarray
    density: np.ndarray


def test(p, squares, grid, part, ids, size_km, target=threshold.TARGET, on=TEST):
    """(Tested, Drawing) for one block size."""
    fold = blocks.fold(blocks.number(*blocks.of(p.lat, p.lon, size_km)))
    out = fold == on
    left = p.without(out)
    table, sample = dr.learn(left, squares, target=target)
    drawing = dr.draw(left, table, sample, grid, part, ids)
    rows = np.flatnonzero(out & (p.names != NONE) & (p.names != p.never))
    town = inside(drawing, p.lat[rows], p.lon[rows])
    people, density = blocks.people_per_point(p.lat[rows], p.lon[rows], squares)
    return Tested(size_km, rows, town, people, density), drawing


def inside(drawing, lat, lon):
    """The unit whose outline holds each point (not the cell: what the pack will answer)."""
    out = np.full(len(lat), NONE, dtype=np.int64)
    for unit, feature in sorted(drawing.features.items()):
        box = feature.bbox
        near = np.flatnonzero((lat >= box.south) & (lat <= box.north) & (lon >= box.west) & (lon <= box.east))
        if len(near):
            hit = np.asarray(feature.contains(lat[near], lon[near]))
            out[near[hit & (out[near] == NONE)]] = unit
    return out


def summary(tested, right, today=None):
    """The numbers of one test: right where drawn, people drawn, by density, and today's packs at the same
    points. `right`: per tested point, whether the drawn unit is right (undrawn points are ignored);
    `today`: whether the released packs are."""
    drawn = tested.town != NONE
    w = np.where(tested.people > 0, tested.people, 1e-9)

    def line(keep):
        d = keep & drawn
        out = {
            "points": int(keep.sum()),
            "drawn_points": int(d.sum()),
            "people_drawn": _share(drawn[keep], w[keep]),
            "right_where_drawn": _share(right[d], w[d]),
        }
        if today is not None:
            out["today_where_drawn"] = _share(today[d], w[d])
            out["today_all"] = _share(today[keep], w[keep])
            out["both_all"] = _share(np.where(drawn, right, today)[keep], w[keep])
        return out

    everything = np.ones(len(drawn), dtype=bool)
    out = {"size_km": tested.size_km, **line(everything)}
    out["by_density"] = {name: line((tested.density >= a) & (tested.density < b)) for name, a, b in DENSITIES}
    return out


def sample(tested, most=MOST_ASKED):
    """At most `most` of the tested points, evenly over the (sorted) evidence: for asking a geocoder."""
    step = max(1, -(-len(tested.rows) // most))
    pick = slice(None, None, step)
    return Tested(
        tested.size_km, *(a[pick] for a in (tested.rows, tested.town, tested.people, tested.density))
    )


def released(packs, p, tested, what=dr.TOWNS):
    """Whether the released packs name the town each tested point's text means: the same GeoNames city, or
    any of the answer's names in any language; for postcodes, whether they answer the code (or, where
    areas are drawn from its first characters, a code that starts so)."""
    from placewise import Geocoder

    geocoder = Geocoder([str(path) for path in packs])
    town = p.names[tested.rows]
    out = np.zeros(len(town), dtype=bool)
    keys = [{gz.key(n), gz.bare(gz.key(n))} for n in p.units.names]
    for s in range(0, len(town), 5000):
        rows = tested.rows[s : s + 5000]
        for i, answer in enumerate(geocoder.lookup_many(p.lat[rows], p.lon[rows])):
            unit = town[s + i]
            if what != dr.TOWNS:
                code = codes.clean(answer.postal.name) if answer.postal is not None else ""
                out[s + i] = code.startswith(p.units.ids[unit])
                continue
            place = answer.locality
            if place is not None:
                named = {gz.key(n.text) for n in place.names} | {gz.key(place.name or "")}
                named |= {gz.bare(k) for k in named}
                same = bool(p.units.ids[unit]) and place.id == p.units.ids[unit]
                out[s + i] = same or bool(keys[unit] & named)
    return out


def spread(tested, right, lat, lon, draws=200):
    """The 95% range of right_where_drawn, over which blocks happened to be withheld (a bootstrap of
    whole blocks with a fixed seed)."""
    d = np.flatnonzero(tested.town != NONE)
    if not len(d):
        return None
    w = np.where(tested.people[d] > 0, tested.people[d], 1e-9)
    _, block = np.unique(blocks.number(*blocks.of(lat[d], lon[d], tested.size_km)), return_inverse=True)
    block = block.ravel()
    n = block.max() + 1
    good, all_ = np.bincount(block, w * right[d], n), np.bincount(block, w, n)
    pick = np.random.Generator(np.random.PCG64(20261216)).integers(0, n, (draws, n))
    values = np.sort(good[pick].sum(1) / all_[pick].sum(1))
    return [round(float(values[int(0.025 * draws)]), 4), round(float(values[int(0.975 * draws) - 1]), 4)]


def covered(drawing, squares):
    """(share of the country's people inside drawn units, its people)."""
    owner = drawing.owner_at(squares[0], squares[1])
    return float(squares[2][owner != cl.NOBODY].sum() / squares[2].sum()), float(squares[2].sum())


def _share(right, weight):
    total = float(weight.sum())
    return round(float((weight * right).sum()) / total, 4) if total > 0 else None


def show(result):
    return json.dumps(result, indent=1, ensure_ascii=False)
