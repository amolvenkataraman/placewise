"""States Natural Earth gives another state's code and name, found by the cities in them.

Natural Earth 5.1.2 draws Guyana's regions right and labels eight of the ten as one another: Georgetown is
in "East Berbice-Corentyne", its ISO code included. So are four of Eritrea's six (Asmara in "Anseba"),
Napo and Tungurahua in Ecuador, and two municipalities of Slovenia. Its GeoNames link is right, and so
the names in other languages: Ambato answered "Provincia de Tungurahua" in Spanish, "Napo" in English.

The witness is GeoNames, which files each city under a division of its own and names it. A state most of
whose cities are filed under a division named as another state of the country, and under none named as
itself, is mislabelled (`mislabelled`; packbuild.quality's `state-name`). Where such states only trade
labels among themselves, each takes the one its cities say (`relabel`, in the world build). Anything
else is a line drawn wrong or a division too small for it, and is left to a person."""

import re
from collections import defaultdict
from dataclasses import replace

import numpy as np

from placewise.constants._keys import city_key
from placewise.model import Feature

SHORE_KM, KM_PER_DEGREE = 15.0, 111.2
LABEL = ("id", "name", "name_local", "name_alt", "code")  # what moves; the outline and its links stay
# what GeoNames and Natural Earth say differently of the same division
_KIND = re.compile(
    r"\b(province|provincia|region|regional|state|county|department|departamento|governorate|district|"
    r"municipality|prefecture|parish|oblast|emirate|autonomous|republic|city|capital|of|the)\b"
)


def bare(name):
    """A division's name for comparing: folded, without the word for its kind."""
    folded = city_key(str(name or ""))
    return " ".join(_KIND.sub(" ", folded).split()) or folded


def divisions(codes, ids, witness=0.75):
    """{GeoNames division: the admin1 id it stands for}: the state most of its cities are in, if that is
    most of them; a division that is another level than our states (the Philippines' regions) has none."""
    count = defaultdict(lambda: defaultdict(int))
    for c, i in zip(codes, ids, strict=True):
        if c and i:
            count[c][i] += 1
    out = {}
    for c, by in count.items():
        best = max(sorted(by), key=lambda i: by[i])
        if by[best] >= witness * sum(by.values()):
            out[c] = best
    return out


def read_witness(admin1, cities):
    """`mislabelled`'s divisions from the world build's two layers, by the outline each city is in."""
    c = cities.columns
    country, lat, lon = np.asarray(c["country"], dtype=object), np.asarray(cities.lat), np.asarray(cities.lon)
    state = np.full(len(country), "", dtype=object)
    for ident, own, feature in zip(
        admin1.columns["id"], admin1.columns["country"], admin1.features, strict=True
    ):
        rows = np.flatnonzero(country == own)
        if own and len(rows):
            state[rows[feature.contains(lat[rows], lon[rows])]] = ident
    _to_the_shore(admin1, country, lat, lon, state)
    codes = [f"{a}.{b}" if b else "" for a, b in zip(c["country"], c["admin1"], strict=True)]
    names = dict(zip(codes, c["admin1_name"], strict=True))
    return {d: (names[d], ident) for d, ident in divisions(codes, state).items()}


def _to_the_shore(admin1, country, lat, lon, state):
    """The cities in no outline of their country: the state whose drawn line passes nearest, within
    SHORE_KM (Massawa lies off Natural Earth's coast)."""
    left = np.flatnonzero(state == "")
    best = np.full(len(country), SHORE_KM)
    for ident, own, feature in zip(
        admin1.columns["id"], admin1.columns["country"], admin1.features, strict=True
    ):
        rows = left[country[left] == own]
        if not own or not len(rows):
            continue
        rings = [np.array(ring) for o in feature.outlines for ring in o.rings]
        a, b = np.vstack(rings), np.vstack([np.roll(ring, -1, axis=0) for ring in rings])
        for r in rows:
            scale = np.array([1.0, np.cos(np.radians(lat[r]))])
            p, q = (a - (lat[r], lon[r])) * scale, (b - (lat[r], lon[r])) * scale
            along = np.clip(-(p * (q - p)).sum(1) / np.maximum(((q - p) ** 2).sum(1), 1e-18), 0, 1)
            km = float(np.hypot(*(p + along[:, None] * (q - p)).T).min()) * KM_PER_DEGREE
            if km < best[r]:
                best[r], state[r] = km, ident


def mislabelled(stands_for, states):
    """{state id: the id of the state it is}, from {GeoNames division (its country, a dot, a code):
    (its name, the state it stands for)} and {state id: (country, name)}."""
    named = defaultdict(set)
    for ident, (country, name) in states.items():
        named[country, bare(name)].add(ident)
    said = defaultdict(set)  # state -> the states its divisions are named as; itself, or None: no state
    for name, ident in stands_for.values():
        if ident in states:
            same = named.get((states[ident][0], bare(name)), set())
            said[ident] |= {ident} if ident in same else same or {None}
    return {i: next(iter(to)) for i, to in sorted(said.items()) if len(to) == 1 and not to & {i, None}}


def trades(wrong):
    """The part of `mislabelled` that only trades labels: the states on a closed round of it."""
    out = {}
    for start in wrong:
        at, round_ = start, {}
        while at in wrong and at not in round_:
            round_[at] = wrong[at]
            at = wrong[at]
        if at == start:
            out[start] = wrong[start]
    return out


def relabel(admin1, stands_for):
    """(admin1 LayerData with the traded labels put right, {old id: id})."""
    c = admin1.columns
    states = {i: (cc, n) for i, cc, n in zip(c["id"], c["country"], c["name"], strict=True)}
    moves = trades(mislabelled(stands_for, states))
    row = {ident: r for r, ident in enumerate(c["id"])}
    take = [row[moves.get(ident, ident)] for ident in c["id"]]
    columns = {f: [v[r] for r in take] if f in LABEL else v for f, v in c.items()}
    features = [
        Feature(f.outlines, f.properties, i) for f, i in zip(admin1.features, columns["id"], strict=True)
    ]
    return replace(admin1, columns=columns, features=features), moves
