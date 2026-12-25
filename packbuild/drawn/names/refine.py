"""After link: names that turn out to be towns after all, towns spelled two ways, and names of areas.

Corrections by where the points of a name lie:

- `sections`: a "section of a city" in GeoNames with over a million people that most points of its
  ground name (Navi Mumbai) is a town; the others (Dayrah) mean their city (`parents`: Dubai).
- `spellings`: a town GeoNames has under another spelling (Kothamangalam, Kotamangalam) is that one:
  same consonants in the same order, in reach.
- `countryside` for countries whose address fields name the sub-district as often as the town (India's
  taluks and tehsils): a name means the town only inside the town's own core, whose radius grows with its
  people. Outside it, and for names that only ever cover an area (Bardez, holding Calangute and Mapusa), the
  point votes for the countryside: a unit that can win ground but is never drawn.
"""

import itertools
import re
from collections import Counter
from dataclasses import replace

import numpy as np
from scipy.spatial import cKDTree

from ..sources.evidence import encode
from . import gazetteer as gz
from .link import NONE, km, reach
from .vote import sphere

BIN = 0.01  # degrees
SECTION_POINTS, SECTION_SHARE, SECTION_PEOPLE = 50, 0.5, 1_000_000
CORE_KM, CORE_PER_ROOT = 3.0, 0.0125  # 20,000 people: 4.8 km; 1 M: 15.5 km; 8 M: 38 km
OWN_CORE_KM, OWN_PER_ROOT = 2.5, 0.05  # a town of its own, by its points: 1,000: 4.1 km; 10,000: 7.5 km
AREA_TOWNS, AREA_POINTS = 2, 20  # an own name around this many other towns, each named this often,
AREA_SPREAD = 0.5  # its points' median this much of its core away, is an area's
TWINS_KM = 10.0
INNER_KM, INNER_PER_ROOT = 1.5, 0.006  # where a town is surely itself: 50,000 people: 2.8 km
INNER_MOST_KM = 5.0
SAME_KM = 3.0  # two names this close may be one town (Barabanki, Nawabganj)
_AREA = re.compile(
    r"[ ,-]*(\((t|m|pt)\)|-i{1,3}v?"
    r"|\b(sub[ -]?dist(rict)?|tehsil|tahsil|taluka?|mandal|block|rural|sadar)\b.*)$"
)
COUNTRYSIDE = "countryside"
BIG_PEOPLE = 300_000
SCATTERED = 3  # a name with this many towns of its own is a region's
_ARTICLES = frozenset(("al", "el", "ad", "ar", "as", "ash", "at", "az", "an"))
_LATIN = str.maketrans(dict(zip("بتثجدذرزسشصضطظغفقكلمنخ", "bttjddrzsssdtzgfkklmnk", strict=True)))
# parts of a city that GeoNames has no row for, by the city they are in. Only official parts: Ernakulam is in
# the Kochi Municipal Corporation; the others are districts (ahya') of the cities of Giza and Cairo
ALSO = {
    "IN": {"Kochi": ("Ernakulam",), "Delhi": ("New Delhi",)},
    "EG": {
        "الجيزة": ("الهرم", "العمرانية", "العجوزة", "الدقى", "بولاق الدكرور", "إمبابة", "الوراق", "الطالبية"),
        "القاهرة": (
            "المعادى",
            "المعادي الجديدة",
            "المقطم",
            "شبرا",
            "الزمالك",
            "البساتين",
            "المطرية",
            "عين شمس",
        ),
    },
}


def whole_city(country):
    """text -> text: a part of a city (ALSO) as its city, anything else as it is."""
    city = {gz.key(p): c for c, parts in ALSO.get(country, {}).items() for p in parts}

    def change(text):
        return next((city[f] for f in gz.forms(text) if f in city), text)

    return change


def skeleton(key):
    """A name's consonants, doubled ones once, h left out: how it sounds more than how it is spelled. Arabic
    letters are read as Latin ones; the article and the letters that may be vowels (w, y) are left out."""
    words = [w[2:] if w.startswith("ال") and len(w) > 4 else w for w in key.split()]
    words = [w for w in words if w not in _ARTICLES]
    text = "".join(words).translate(_LATIN)
    text = (
        re.sub(r"[^a-z]", "", text).replace("ch", "s").replace("ph", "f").replace("q", "k").replace("c", "k")
    )
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyhwv]", "", text))


def sections(gazetteer, lat, lon, texts):
    """The gazetteer with the big sections that hold their own ground made towns."""
    texts = encode(texts)
    at, names = {}, []
    for code, text in enumerate(texts.table):
        named = sorted({r for f in gz.forms(text) for r in gazetteer.by_key.get(f, ())})
        if named and gazetteer.section[named].all() and gazetteer.population[named].max() > SECTION_PEOPLE:
            at[code] = len(names)
            names.append(named)
    which = np.array([at.get(c, NONE) for c in range(len(texts.table))], dtype=np.int64)[texts.codes]
    r, c = np.floor(lat / BIN).astype(np.int64), np.floor(lon / BIN).astype(np.int64)
    _, cell, total = np.unique(r * 100_003 + c, return_inverse=True, return_counts=True)
    section = gazetteer.section.copy()
    for i, named in enumerate(names):
        mine = np.flatnonzero(which == i)
        cells, n = np.unique(cell.ravel()[mine], return_counts=True)
        if len(mine) >= SECTION_POINTS and (n * (n / total[cells])).sum() >= SECTION_SHARE * len(mine):
            away = km(np.median(lat[mine]), np.median(lon[mine]), gazetteer.lat[named], gazetteer.lon[named])
            section[named[int(np.argmin(away))]] = False
    return replace(gazetteer, section=section)


def parents(gazetteer):
    """Per city its own row; per section the city it is a section of: the nearest bigger one of its
    admin-1 unit, counted in cores; NONE where it is in no core."""
    out = np.arange(len(gazetteer), dtype=np.int64)
    core = CORE_KM + CORE_PER_ROOT * np.sqrt(gazetteer.population)
    whole = np.flatnonzero(~gazetteer.section)
    for s in np.flatnonzero(gazetteer.section).tolist():
        rows = whole[gazetteer.population[whole] > gazetteer.population[s]]
        if gazetteer.admin1 is not None:
            rows = rows[gazetteer.admin1[rows] == gazetteer.admin1[s]]
        away = km(gazetteer.lat[s], gazetteer.lon[s], gazetteer.lat[rows], gazetteer.lon[rows]) / core[rows]
        out[s] = rows[int(np.argmin(away))] if len(rows) and away.min() <= 1.0 else NONE
    return out


def spellings(gazetteer, town, towns):
    """`town` with the towns of their own that a city in reach spells otherwise given to that city, and
    the ones whose name is all over the country (Al Dhafra, a region) given up."""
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
    many = Counter(gz.key(name) for name in towns.names[first:])
    for own in range(first, len(towns)):
        if move[own] == own and many[gz.key(towns.names[own])] >= SCATTERED:
            move[own] = NONE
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


def _in_another(gazetteer, lat, lon, town, towns):
    """Whether each point lies in the inner core of another city, with more people than the one it names and
    nearer: Domchanch, named in Jhumri Telaiya, is the taluk. A big city keeps its name (and the vote
    decides): GeoNames counts the 850,000 people of Kanayannur, a taluk, in the middle of Kochi."""
    people = np.append(gazetteer.population, np.zeros(len(towns) - len(gazetteer)))
    cities = np.flatnonzero(~gazetteer.section)
    inner = np.minimum(INNER_KM + INNER_PER_ROOT * np.sqrt(gazetteer.population[cities]), INNER_MOST_KM)
    tree = cKDTree(sphere(gazetteer.lat[cities], gazetteer.lon[cities]))
    out = np.zeros(len(town), dtype=bool)
    for s in range(0, len(town), 200_000):
        rows = slice(s, s + 200_000)
        d, near = tree.query(sphere(lat[rows], lon[rows]), k=min(3, len(cities)))
        d, near = d.reshape(-1, min(3, len(cities))), near.reshape(-1, min(3, len(cities)))
        other, mine = cities[near], town[rows][:, None]
        own = km(lat[rows], lon[rows], towns.lat[town[rows]], towns.lon[town[rows]])[:, None]
        apart = km(towns.lat[mine], towns.lon[mine], gazetteer.lat[other], gazetteer.lon[other])
        hit = (d <= inner[near]) & (d < own) & (people[other] > people[mine]) & (people[mine] < BIG_PEOPLE)
        out[rows] = (hit & (other != mine) & (apart > SAME_KM)).any(1)
    return out


def names_area(texts):
    """Per point, whether its text says itself that it is an area's: "Manali Sub-District", "مركز طهطا"."""
    texts = encode(texts)
    said = [bool(_AREA.search(t.casefold())) or gz.key(t).startswith("مركز ") for t in texts.table]
    return np.array(said, dtype=bool)[texts.codes]


def countryside(gazetteer, lat, lon, town, towns, texts, said=None):
    """(town per point, Towns with the countryside as its last row, its row). With `said` (names_area, of
    the texts as written) only points whose text says so are taken out: for countries whose other texts
    can be trusted far out (Sharm el-Sheikh's hotels, 25 km along the coast)."""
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
    if said is not None:
        outside &= said
    outside |= (town != NONE) & _in_another(gazetteer, lat, lon, known, towns)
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
    wide = area[town] if said is None else area[town] & said
    out = np.where(outside | lost | wide, row, town)
    return out, replace(
        towns, ids=[*towns.ids, ""], names=[*towns.names, COUNTRYSIDE],
        lat=np.append(towns.lat, 0.0), lon=np.append(towns.lon, 0.0),
        reach_km=np.append(towns.reach_km, np.inf),
    ), row  # fmt: skip
