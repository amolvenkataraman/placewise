"""After link: names that turn out to be towns after all, towns spelled two ways, and names of areas.

Corrections by where the points of a name lie:

- `sections`: a "section of a city" in GeoNames that most points of its ground name (Navi Mumbai) is a
  town; the others (Andheri, in Mumbai) go on saying nothing.
- `spellings`: a town GeoNames has under another spelling (Kothamangalam, Kotamangalam) is that one:
  same consonants in the same order, in reach.
- `countryside`, for countries whose address fields name the sub-district as often as the town (India's
  taluks and tehsils): a name means the town only inside the town's own core, whose radius grows with its
  people. Outside it, and for names that only ever cover an area (Bardez, holding Calangute and Mapusa), the
  point votes for the countryside: a unit that can win ground but is never drawn.
"""

import itertools
import re
from dataclasses import replace

import numpy as np

from . import gazetteer as gz
from .evidence import encode
from .link import NONE, km, reach

BIN = 0.01  # degrees
SECTION_POINTS, SECTION_SHARE = 50, 0.5
CORE_KM, CORE_PER_ROOT = 3.0, 0.0125  # 20,000 people: 4.8 km; 1 M: 15.5 km; 8 M: 38 km
OWN_CORE_KM, OWN_PER_ROOT = 2.5, 0.05  # a town of its own, by its points: 1,000: 4.1 km; 10,000: 7.5 km
AREA_TOWNS, AREA_POINTS = 2, 20  # an own name around this many other towns, each named this often,
AREA_SPREAD = 0.5  # its points' median this much of its core away, is an area's
TWINS_KM = 10.0
_AREA = re.compile(
    r"[ ,-]*(\((t|m|pt)\)|-i{1,3}v?"
    r"|\b(sub[ -]?dist(rict)?|tehsil|tahsil|taluka?|mandal|block|rural|sadar)\b.*)$"
)
COUNTRYSIDE = "countryside"
# another name for the same city, where GeoNames has no row for it: Ernakulam is the mainland half of the
# city of Kochi (one Municipal Corporation since 1967)
ALSO = {"IN": {"Ernakulam": "Kochi"}}


def skeleton(key):
    """A name's consonants, doubled ones once, h left out: how it sounds more than how it is spelled."""
    key = re.sub(r"[^a-z]", "", key).replace("w", "v").replace("ph", "f").replace("q", "k").replace("c", "k")
    return key[:1] + re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyh]", "", key[1:]))


def sections(gazetteer, lat, lon, texts):
    """The gazetteer with the sections that hold their own ground made towns."""
    texts = encode(texts)
    rows = {k: [r for r in gazetteer.by_key[k] if gazetteer.section[r]] for k in gazetteer.by_key}
    names, at = [], {}
    for code, text in enumerate(texts.table):
        found = [r for f in gz.forms(text) for r in rows.get(f, ())]
        named = [r for f in gz.forms(text) for r in gazetteer.by_key.get(f, ())]
        if found and gazetteer.section[named].all():
            at[code] = len(names)
            names.append(found)
    which = np.array([at.get(c, NONE) for c in range(len(texts.table))], dtype=np.int64)[texts.codes]
    r, c = np.floor(lat / BIN).astype(np.int64), np.floor(lon / BIN).astype(np.int64)
    _, cell, total = np.unique(r * 100_003 + c, return_inverse=True, return_counts=True)
    mine = np.flatnonzero(which != NONE)
    section = gazetteer.section.copy()
    pair, n = np.unique(np.stack([which[mine], cell.ravel()[mine]], 1), axis=0, return_counts=True)
    for i, found in enumerate(names):
        here = pair[:, 0] == i
        points = int(n[here].sum())
        share = float((n[here] * (n[here] / total[pair[here, 1]])).sum()) / max(points, 1)
        if points >= SECTION_POINTS and share >= SECTION_SHARE:
            middle = float(np.median(lat[which == i])), float(np.median(lon[which == i]))
            away = km(*middle, gazetteer.lat[found], gazetteer.lon[found])
            section[found[int(np.argmin(away))]] = False
    return replace(gazetteer, section=section)


def spellings(gazetteer, town, towns):
    """`town` with the towns of their own that a city in reach spells otherwise given to that city."""
    first = len(gazetteer)
    by_bones = {}
    for k, rows in gazetteer.by_key.items():
        by_bones.setdefault(skeleton(gz.bare(k)), set()).update(rows)
    move = np.arange(len(towns), dtype=np.int64)
    limit = reach(gazetteer.population)
    for own in range(first, len(towns)):
        bones = skeleton(gz.bare(gz.key(towns.names[own])))
        rows = sorted(r for r in by_bones.get(bones, ()) if not gazetteer.section[r])
        if rows and len(bones) >= 3:
            away = km(towns.lat[own], towns.lon[own], gazetteer.lat[rows], gazetteer.lon[rows]) / limit[rows]
            if away.min() <= 1.0:
                move[own] = rows[int(np.argmin(away))]
    return np.where(town == NONE, NONE, move[np.maximum(town, 0)])


def twins(town, towns, texts):
    """`town` with two rows close together that one text means (GeoNames has Canacona twice) made one, the
    one more points mean."""
    texts = encode(texts)
    used = np.flatnonzero(town != NONE)
    pairs, n = np.unique(np.stack([texts.codes[used], town[used]], 1), axis=0, return_counts=True)
    points = np.bincount(town[used], minlength=len(towns))
    move = np.arange(len(towns), dtype=np.int64)
    pairs = pairs[n >= AREA_POINTS]
    for (code, a), (other, b) in itertools.pairwise(pairs.tolist()):
        if code == other and km(towns.lat[a], towns.lon[a], towns.lat[b], towns.lon[b]) <= TWINS_KM:
            keep, drop = (a, b) if points[a] >= points[b] else (b, a)
            move[drop] = move[keep]
    return np.where(town == NONE, NONE, move[np.maximum(town, 0)])


def respelled(town, towns, texts):
    """The Towns under the spelling most of their points use, where it is the same name but for accents
    (Ghāziābād, Ghaziabad). Another name stays GeoNames' choice: that is not ours to make."""
    texts = encode(texts)
    used = np.flatnonzero(town != NONE)
    pairs, n = np.unique(np.stack([town[used], texts.codes[used]], 1), axis=0, return_counts=True)
    names, best = list(towns.names), {}
    for (row, code), count in zip(pairs.tolist(), n.tolist(), strict=True):
        text = texts.table[code]
        if count > best.get(row, 0) and gz.key(text) == gz.key(towns.names[row]) and text[:1].isupper():
            best[row], names[row] = count, text
    return replace(towns, names=names)


def without_area_word(text):
    """ "Manali Sub-District" -> "Manali": the text the point would have in town."""
    cut = _AREA.sub("", text.casefold())
    return text[: len(cut)] if cut else text


def countryside(gazetteer, lat, lon, town, towns, texts):
    """(town per point, Towns with the countryside as its last row, its row)."""
    texts = encode(texts)
    row = len(towns)
    n = np.bincount(town[town != NONE], minlength=row)
    core = OWN_CORE_KM + OWN_PER_ROOT * np.sqrt(n)
    core[: len(gazetteer)] = CORE_KM + CORE_PER_ROOT * np.sqrt(gazetteer.population)
    known = np.maximum(town, 0)
    order = np.argsort(town, kind="stable")
    first = np.searchsorted(town[order], np.arange(row + 1))
    middle = np.stack([towns.lat, towns.lon])
    for r in np.flatnonzero(n >= SECTION_POINTS).tolist():  # GeoNames puts Secunderabad 8 km off
        mine = order[first[r] : first[r + 1]]
        middle[:, r] = np.median(lat[mine]), np.median(lon[mine])
    away = np.minimum(km(lat, lon, towns.lat[known], towns.lon[known]), km(lat, lon, *middle[:, known]))
    outside = (town != NONE) & (away > core[known])
    area = np.zeros(row + 1, dtype=bool)
    named = np.flatnonzero((n[: len(gazetteer)] >= AREA_POINTS) & ~gazetteer.section)
    for own in np.flatnonzero(n[len(gazetteer) :] > 0) + len(gazetteer):
        half, wide = np.quantile(away[order[first[own] : first[own + 1]]], (0.5, 0.8)).tolist()
        held = km(towns.lat[own], towns.lon[own], towns.lat[named], towns.lon[named]) <= wide
        area[own] = wide > core[own] or (int(held.sum()) >= AREA_TOWNS and half > AREA_SPREAD * core[own])
    keys = [gz.key(t) for t in texts.table]
    state = np.array([k in gazetteer.states or not gz.bare(k) for k in keys], dtype=bool)
    often = np.bincount(texts.codes, minlength=len(texts.table)) >= AREA_POINTS
    lost = (town == NONE) & often[texts.codes] & ~state[texts.codes]  # a district, a taluk spread wide
    out = np.where(outside | lost | area[town], row, town)
    return out, replace(
        towns, ids=[*towns.ids, ""], names=[*towns.names, COUNTRYSIDE],
        lat=np.append(towns.lat, 0.0), lon=np.append(towns.lon, 0.0),
        reach_km=np.append(towns.reach_km, np.inf),
    ), row  # fmt: skip
