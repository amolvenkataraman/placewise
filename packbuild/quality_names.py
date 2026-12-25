"""packbuild.quality's checks of the name a city is shown under.

`borrowed-name`: no city is shown under its neighbour's name.

Data 2026.12.1 showed Miraflores in Lima as "san borja" and Motril as "Salobreña", the districts and
towns next to them: a name filed under the wrong place at the source, in the local language, which a
lookup prefers to the name everybody knows. Neither is unusual in form, so no other check saw it.

A finding is a city whose shown name is unlike its own, and which either is what a place within
NEAR_KM is called or is all in lower case, which no place name of these scripts is. A place that was
renamed and is in the source twice, under both names, is found too: list it.

`described-name`: a city is shown under its name alone, without the word for the body that governs it
("Municipio de Zumpango", "Općina Ston", "Ciudad de Sevilla") or a remark in brackets that tells
namesakes apart ("Bağcılar (şehir)", "Humaitá (Bairro)"), without the wider place after a comma
("Cuenca, Ecuador", "बाड़ी, रायसेन"), and never as a single Latin letter (Útica in Colombia was "v"). Data
2026.12.1 showed all of these, in the language of the place and, more often, in English: both are
asked. Such a name is a title of the source's, not what an address says
(packbuild.localnames.ship.titles gives the bare name).
"""

import re
from collections import defaultdict
from difflib import SequenceMatcher

import numpy as np

from placewise.constants._keys import city_key

from .quality_garbled import check_garbled_names
from .quality_placeholder import check_placeholder_names

NEAR_KM = 30.0
ALIKE = 0.6  # difflib's ratio of two spellings of one name (Biliri, Billiri); Motril, Salobreña: 0.27
KM_PER_DEGREE = 111.2
CHUNK = 20_000
BODY = re.compile(
    r"(municipio( de)?|munic[ií]pio( de)?|municipality of|delegación|ayuntamiento( de)?|općina|distrito( de)?"
    r"|municipal(ity)? seat of|gemeindeverwaltung (von|der gemeinde)"
    r"|ciudad de|cidade de|city of) ",
    re.IGNORECASE,
)
BODY_ALONE = re.compile(r"(municipios?|munic[ií]pios?|municipality|općina)( de| of)? ", re.IGNORECASE)
MUNICIPALITY = re.compile(r" municipality$", re.IGNORECASE)
BRACKET = re.compile(r"[(\[]")
QUALIFIER = re.compile(r"[,،，]\s+(?!([A-Z]\.? ?)+$)")  # not the "D.C." of Washington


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
    for i, shown in _shown_otherwise(geo, layer):
        others = [j for j in called.get((country[i], city_key(shown)), ()) if j != i]
        if not others and not _lower_case(shown):
            continue
        if alike(shown, names[i]) or alike(shown, ascii_names[i]):
            continue
        near = [j for j in others if _km(lat, lon, i, j) <= NEAR_KM]
        if near or _lower_case(shown):
            whose = f", the name of {ids[near[0]]} nearby" if near else ""
            text = f"{names[i]} ({country[i]}, {int(people[i]):,} people) is shown as {shown!r}{whose}"
            out.append(Finding("borrowed-name", ids[i], text))
    return out


def described(shown, name):
    """Whether `shown` is a title of the place `name` and not its name."""
    if len(shown) == 1:
        return shown.isascii()
    if any(p.search(shown) and not p.search(name) for p in (BRACKET, QUALIFIER)):
        return True
    if BODY_ALONE.match(shown) and not BODY.match(name):
        return True
    if (cut := MUNICIPALITY.sub("", shown)) != shown and city_key(cut) == city_key(name):
        return True
    body = BODY.match(shown)
    return bool(body) and not BODY.match(name) and city_key(shown[body.end() :]) == city_key(name)


def check_described_names(geo):
    """`described-name`: over every city of the world pack, in the language a lookup shows and in
    English; one finding a city."""
    from .quality import Finding  # quality runs this check

    layer = geo.layers.layer("world/cities")
    ids, names, country = (layer.column(c) for c in ("id", "name", "country"))
    people = np.nan_to_num(np.asarray(layer.column("population"), dtype=float))
    found = {}
    for languages, said in ((None, ""), (("en",), " in English")):
        for i, shown in _shown_otherwise(geo, layer, languages):
            if i not in found and described(shown, names[i]):
                who = f"{names[i]} ({country[i]}, {int(people[i]):,} people)"
                found[i] = Finding("described-name", ids[i], f"{who} is shown as {shown!r}{said}")
    return [found[i] for i in sorted(found)]


def _shown_otherwise(geo, layer, languages=None):
    """(row, the name a lookup shows) of each city whose shown name is not its `name`; `languages`: a
    lookup's (None: the language of the place)."""
    names, prefs = layer.column("name"), geo.names.prefs(languages)
    for start in range(0, layer.count, CHUNK):
        rows = range(start, min(start + CHUNK, layer.count))
        places = geo.layers.places([("world/cities", i, "", None) for i in rows], prefs)
        yield from ((i, p.name) for i, p in zip(rows, places, strict=True) if p.name != names[i])


def _km(lat, lon, i, j):
    east = (lon[i] - lon[j]) * np.cos(np.radians(lat[i]))
    return float(KM_PER_DEGREE * np.hypot(lat[i] - lat[j], east))


def check_shown_names(geo):
    """Every check of names: `borrowed-name`, `described-name`, `garbled-name` and `placeholder-name`."""
    return [
        *check_borrowed_names(geo),
        *check_described_names(geo),
        *check_garbled_names(geo),
        *check_placeholder_names(geo),
    ]
