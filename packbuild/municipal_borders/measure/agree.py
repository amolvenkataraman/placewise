"""How often a level's units are what people write as their town, from data anybody can see:
the locality of Overture's places, and where GeoNames puts its towns. A development measure for
choosing a level and finding mistakes; it is not the accuracy score, which a separate grader takes
from data the builders never see.

A place counts for the people around it: each BIN_DEG square's people are shared by its places, so
a city's many shops don't outweigh the towns. One place stands for at most MOST of the people: a
shop put in the sea off Lima isn't 310,000 of them.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..naming.names import FUZZY, Cleaner, key, similarity
from ..naming.towns import NEVER, SECTION

BIN_DEG = 0.1
MOST = 1 / 2000
RIGHT, CITY, OTHER, UNKNOWN, NOWHERE = "right", "city", "other", "unknown", "nowhere"
OUTCOMES = {
    RIGHT: "the unit's own name",
    CITY: "the city it rolls up to",
    OTHER: "another unit's name",
    UNKNOWN: "no unit's name",
    NOWHERE: "in no municipal unit",
}
# words around a town's name in addresses, in the languages that put them there
_GENERIC = re.compile(
    r"\b(city|town|municipality|district|province|county|kota|kab|kabupaten|kec|kecamatan|ciudad|"
    r"municipio|distrito|provincia|ville|commune|merkez|cedex|"
    r"تحصیل|ضلع|شہر|সদর|উপজেলা|জেলা|daerah|bandar|mukim|sadar|tehsil|upazila)\b\.?",
    re.I,
)
SEAT_POPULATION = 5000


@dataclass
class Agreement:
    share: dict = field(default_factory=dict)  # outcome -> share of the people weighed
    people: float = 0.0  # share of the country's people with a place in their square
    places: int = 0
    worst: list = field(default_factory=list)  # (people, unit name, written, outcome, lat, lon)


def weights(cells, lat, lon):
    """Per place, the people it stands for; and the share of the country's people that have one."""

    def square(la, lo):
        return np.floor(la / BIN_DEG).astype(np.int64) * 10_000 + np.floor(lo / BIN_DEG).astype(np.int64)

    if not len(cells.lat):
        return np.zeros(len(lat)), 0.0
    bins, at = np.unique(square(cells.lat, cells.lon), return_inverse=True)
    people = np.bincount(at.reshape(-1), weights=cells.people, minlength=len(bins))
    mine = square(np.asarray(lat), np.asarray(lon))
    pos = np.clip(np.searchsorted(bins, mine), 0, len(bins) - 1)
    known = bins[pos] == mine
    count = np.bincount(pos[known], minlength=len(bins))
    w = np.where(known, people[pos] / np.maximum(count[pos], 1), 0.0)
    total = float(cells.people.sum())
    return np.minimum(w, total * MOST), float(people[count > 0].sum()) / total if total else 0.0


class Written:
    """The localities people wrote, each distinct one as the keys it may mean."""

    def __init__(self, texts, rules):
        self.texts, at = np.unique(np.asarray(texts, dtype=object).astype(str), return_inverse=True)
        self.at = at.reshape(-1)
        clean = Cleaner(rules)
        self.keys = [self._keys(t, clean) for t in self.texts.tolist()]

    @staticmethod
    def _keys(text, clean):
        out = []
        for p in (text, *re.split(r"[,/()]| - ", text)):
            for q in (p, clean(p), _GENERIC.sub(" ", p)):
                if (k := key(q)) and not k.isdigit() and k not in out:
                    out.append(k)
        return out

    def is_one_of(self, i, names):
        """Whether text number `i` is one of `names` (keys), spelling aside."""
        return any(k in names for k in self.keys[i]) or any(
            similarity(k, n) >= FUZZY for k in self.keys[i] for n in names
        )


def town_keys(level, towns):
    """Per unit: the keys of its own and its town's names, and of its city's."""
    index = towns.index()

    def of(ident):
        return towns.keys[index[ident]] if ident in index else frozenset()

    return [(u.keys | of(u.geonames), frozenset(of(u.city_geonames)) | u.city_keys) for u in level.units]


def places(level, towns, written, lat, lon, w, covered, keep=40):
    """The Agreement of a Level with the places' localities."""
    names = town_keys(level, towns)
    known = set().union(*(a for (a, _), u in zip(names, level.units, strict=True) if u.municipal))
    unit = level.locate(lat, lon)
    judged, outcome = {}, np.empty(len(lat), dtype=object)
    for i, (k, t) in enumerate(zip(unit.tolist(), written.at.tolist(), strict=True)):
        got = judged.get((k, t))
        if got is None:
            got = judged[k, t] = _judge(level, names, known, written, k, t)
        outcome[i] = got
    total = w.sum() or 1.0
    share = {o: float(w[outcome == o].sum() / total) for o in OUTCOMES}
    return Agreement(share, covered, len(lat), _worst(level, written, unit, outcome, w, lat, lon, keep))


def _judge(level, names, known, written, k, t):
    if k < 0 or not level.units[k].municipal:
        return NOWHERE
    own, city = names[k]
    if written.is_one_of(t, own):
        return RIGHT
    if city and written.is_one_of(t, city):
        return CITY
    return OTHER if any(x in known for x in written.keys[t]) else UNKNOWN


def _worst(level, written, unit, outcome, w, lat, lon, keep):
    total, first = Counter(), {}
    for i in np.flatnonzero((outcome == OTHER) | (outcome == UNKNOWN) | (outcome == NOWHERE)).tolist():
        pair = (int(unit[i]), int(written.at[i]))
        total[pair] += float(w[i])
        first.setdefault(pair, i)
    out = []
    for (k, t), people in sorted(total.items(), key=lambda x: (-x[1], x[0]))[:keep]:
        i = first[k, t]
        name = level.units[k].name if k >= 0 else ""
        out.append(
            (round(people), name, str(written.texts[t]), outcome[i], round(lat[i], 4), round(lon[i], 4))
        )
    return out


def answers(results, towns, written, w):
    """The share of the places whose written town is the locality or the city of placewise Results."""
    index = towns.index()
    right = np.zeros(len(results), dtype=bool)
    for i, r in enumerate(results):
        names = set()
        for place in (r.locality, r.city):
            if place is not None:
                names |= {key(place.name)} | (towns.keys[index[place.id]] if place.id in index else set())
        right[i] = bool(names) and written.is_one_of(written.at[i], names)
    return float(w[right].sum() / (w.sum() or 1.0))


def seats(level, towns):
    """GeoNames' towns (seats of any level, and places of SEAT_POPULATION people or more): how many,
    and the share of them, and of their people, lying in a unit with their name."""
    pick = [
        t
        for t in range(len(towns))
        if towns.kind[t] not in NEVER
        and towns.kind[t] != SECTION
        and (towns.kind[t].startswith("PPLA") or towns.population[t] >= SEAT_POPULATION)
    ]
    if not pick:
        return 0, 0.0, 0.0
    unit = level.locate(towns.lat[pick], towns.lon[pick])
    # the unit's own names only: a link says the same as this measure asks
    ok = np.array(
        [k >= 0 and bool(level.units[k].keys & towns.keys[t]) for t, k in zip(pick, unit, strict=True)]
    )
    people = towns.population[pick].astype(np.float64)
    return len(pick), float(ok.mean()), float(people[ok].sum() / (people.sum() or 1.0))


def shared_names(level):
    """Names several municipal units have: {name: how many}, the commonest first."""
    count = defaultdict(int)
    for u in level.units:
        if u.municipal:
            count[u.name] += 1
    return dict(sorted(((n, c) for n, c in count.items() if c > 1), key=lambda x: (-x[1], x[0])))
