"""One country's drawn borders from its evidence: towns, or postcode areas.

1. what each point's text means (link for towns, codes for postcodes);
2. a threshold learned on withheld blocks (threshold);
3. the vote of all the evidence over cells of mixed size, inside one higher unit at a time (vote, cells);
4. outlines with shared borders (outline), and each unit's accuracy on the withheld blocks.
"""

import logging
from dataclasses import dataclass

import numpy as np

from placewise.model import Feature

from .map import cells as cl
from .map import outline, threshold
from .names import codes as cd
from .names import link as lk
from .names import refine
from .names.vote import Evidence
from .sources import evidence as ev

log = logging.getLogger(__name__)
TOWNS, POSTCODES = "towns", "postcodes"
REACH_KM = 3.0  # how far from its evidence the map is asked
UNIT_FLOOR = 0.85  # a unit right less often than this is not drawn
CREDIT = 50.0  # a unit's accuracy starts as this many points of the country's own


@dataclass
class Points:
    """The evidence points of one country: degrees, what each names (a row of `units`, or NONE), and
    the higher unit each is in."""

    lat: np.ndarray
    lon: np.ndarray
    names: np.ndarray
    units: object  # link.Towns
    part: np.ndarray
    never: int = lk.NONE  # the unit that votes and is never drawn (refine.countryside)

    def without(self, out):
        keep = ~out
        lat, lon, names, part = (a[keep] for a in (self.lat, self.lon, self.names, self.part))
        return Points(lat, lon, names, self.units, part, self.never)


@dataclass
class Drawing:
    cells: list  # cells.Cells of each higher unit
    features: dict  # unit row -> Feature
    accuracy: dict  # unit row -> share right of its withheld people
    table: threshold.Table
    points: Points

    def owner_at(self, lat, lon):
        """The unit whose cell each point is in, NOBODY where nothing is drawn."""
        out = np.full(len(lat), cl.NOBODY, dtype=np.int64)
        for cells in self.cells:
            south, west, north, east = cells.box()
            ask = np.flatnonzero(
                (out == cl.NOBODY) & (lat >= south) & (lat <= north) & (lon >= west) & (lon <= east)
            )
            out[ask] = cells.owner_at(lat[ask], lon[ask])
        return out


def points(paths, gazetteer, what, part, cut=None, countryside=None):
    """The Points of evidence files (packbuild.drawn.evidence) that name a unit; one outside the country says
    nothing about it. `cut`: see codes.link; `countryside`: None, "names" or "words" (refine.countryside)."""
    lat, lon, texts = ev.read(paths, "town" if what == TOWNS else "postcode")
    never = lk.NONE
    if what == TOWNS:
        gazetteer = refine.sections(gazetteer, lat, lon, texts)
        texts = ev.respell(texts, refine.whole_city(gazetteer.country))
        said = refine.names_area(texts) if countryside == "words" else None
        if countryside:
            texts = ev.respell(texts, refine.without_area_word)
        names, units = lk.link(gazetteer, lat, lon, texts, refine.parents(gazetteer))
        names = refine.twins(refine.spellings(gazetteer, names, units), units, texts)
        units = refine.respelled(names, units, texts)
        if countryside:
            names, units, never = refine.countryside(gazetteer, lat, lon, names, units, texts, said)
    else:
        names, units = cd.link(lat, lon, texts, cut)
    home = part(lat, lon)
    keep = (home >= 0) & (names != lk.NONE)
    log.info("evidence: %d of %d points name one of %d units", keep.sum(), len(keep), len(units))
    return Points(lat[keep], lon[keep], names[keep], units, home[keep], never)


def evidence(p, keep=None):
    keep = slice(None) if keep is None else keep
    return Evidence(p.lat[keep], p.lon[keep], p.names[keep], p.units, part=p.part[keep])


def learn(p, squares, folds=threshold.LEARN, target=threshold.TARGET):
    """(the threshold Table, the Sample it was learned on) from the blocks of `folds`."""
    sample = threshold.withheld(
        p.lat, p.lon, p.names, lambda keep: evidence(p, keep), squares, folds, part=p.part, never=p.never
    )
    return threshold.learn(sample, target), sample


def draw(p, table, sample, grid, part, ids):
    """The Drawing of the Points, one higher unit at a time: `ids(row)` gives a unit's id. A unit in
    several of them has a piece in each."""
    voters, pieces, built = evidence(p), {}, []
    for home in np.unique(p.part).tolist():

        def inside(lat, lon, home=home):
            return np.where(part(lat, lon) == home, 0, -1)

        def classify(lat, lon, home=home):
            vote = voters.vote(lat, lon, np.full(len(lat), home))
            return np.where(table.drawn(vote) & (vote.town != p.never), vote.town, cl.NOBODY)

        used = p.part == home
        cells = cl.tidy(cl.build(grid, p.lat[used], p.lon[used], REACH_KM, classify, inside))
        built.append(cells)
        for row, feature in outline.features(cells, ids).items():
            pieces.setdefault(row, []).append(feature)
        log.info("part %d: cells %s, %d units so far", home, [len(k) for k in cells.keys], len(pieces))
    right = accuracy(table, sample, pieces)
    pieces = {r: fs for r, fs in pieces.items() if right[r] >= UNIT_FLOOR}
    built = [_only(cells, pieces) for cells in built]
    shapes = {r: Feature([o for f in fs for o in f.outlines], {}, ids(r)) for r, fs in sorted(pieces.items())}
    return Drawing(built, shapes, {r: right[r] for r in shapes}, table, p)


def _only(cells, kept):
    """The cells with the units not in `kept` undrawn."""
    owner = cells.leaves()[3]
    return cells.with_owners(np.where(np.isin(owner, list(kept)), owner, cl.NOBODY))


def accuracy(table, sample, units):
    """{unit: the share of the withheld people the map gave it that it was right for}, each unit
    starting from the country's own share."""
    drawn = table.drawn(sample.vote)
    right = sample.vote.town == sample.truth
    people = np.where(sample.people > 0, sample.people, 1e-9)
    if not drawn.any():
        return dict.fromkeys(units, 0.0)
    whole = threshold.score(right[drawn], people[drawn])
    out = {}
    town = np.where(drawn, sample.vote.town, lk.NONE)
    order = np.argsort(town, kind="stable")
    ends = np.searchsorted(town[order], np.arange(max(units, default=0) + 2))
    for u in units:
        rows = order[ends[u] : ends[u + 1]]
        n = len(rows)
        own = threshold.score(right[rows], people[rows]) if n else whole
        out[u] = round((own * n + whole * CREDIT) / (n + CREDIT), 3)
    return out
