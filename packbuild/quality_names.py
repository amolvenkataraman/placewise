"""packbuild.quality's `borrowed-name` check: no city is shown under its neighbour's name.

Data 2026.12.1 showed Miraflores in Lima as "san borja" and Motril as "Salobreña", the districts and
towns next to them: a name filed under the wrong place at the source, in the local language, which a
lookup prefers to the name everybody knows. Neither is unusual in form, so no other check saw it.

A finding is a city whose shown name is unlike its own, and which either is what a place within
NEAR_KM is called or is all in lower case, which no place name of these scripts is. A place that was
renamed and is in the source twice, under both names, is found too: list it.
"""

from collections import defaultdict
from difflib import SequenceMatcher

import numpy as np

from placewise.constants._keys import city_key

NEAR_KM = 30.0
ALIKE = 0.6  # difflib's ratio of two spellings of one name (Biliri, Billiri); Motril, Salobreña: 0.27
KM_PER_DEGREE = 111.2
CHUNK = 20_000


def alike(a, b):
    """Whether two names could be one: a word of three letters or more in common, or similar letters."""
    a, b = city_key(a), city_key(b)
    if a.replace(" ", "") in b.replace(" ", "") or b.replace(" ", "") in a.replace(" ", ""):
        return True
    if {w for w in a.split() if len(w) > 2} & {w for w in b.split() if len(w) > 2}:
        return True
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= ALIKE


def _lower_case(text):
    """All in lower case, of a script whose names have capitals (Georgian's have none in use)."""
    return text == text.lower() != text.upper() and all(not c.isalpha() or ord(c) < 0x530 for c in text)


def check_borrowed_names(geo):
    """`borrowed-name`: over every city of the world pack, in the language a lookup shows."""
    from .quality import Finding  # quality runs this check

    layer = geo.layers.layer("world/cities")
    ids, names, ascii_names, country = (layer.column(c) for c in ("id", "name", "asciiname", "country"))
    people = np.nan_to_num(np.asarray(layer.column("population"), dtype=float))
    lat, lon = np.asarray(layer.lat), np.asarray(layer.lon)
    called = defaultdict(list)
    for i in range(layer.count):
        called[country[i], city_key(names[i])].append(i)
    out = []
    for start in range(0, layer.count, CHUNK):
        rows = range(start, min(start + CHUNK, layer.count))
        places = geo.layers.places([("world/cities", i, "", None) for i in rows], geo.names.prefs())
        for i, p in zip(rows, places, strict=True):
            if p.name == names[i]:
                continue
            others = [j for j in called.get((country[i], city_key(p.name)), ()) if j != i]
            if not others and not _lower_case(p.name):
                continue
            if alike(p.name, names[i]) or alike(p.name, ascii_names[i]):
                continue
            near = [j for j in others if _km(lat, lon, i, j) <= NEAR_KM]
            if near or _lower_case(p.name):
                whose = f", the name of {ids[near[0]]} nearby" if near else ""
                text = f"{names[i]} ({country[i]}, {int(people[i]):,} people) is shown as {p.name!r}{whose}"
                out.append(Finding("borrowed-name", ids[i], text))
    return out


def _km(lat, lon, i, j):
    east = (lon[i] - lon[j]) * np.cos(np.radians(lat[i]))
    return float(KM_PER_DEGREE * np.hypot(lat[i] - lat[j], east))
