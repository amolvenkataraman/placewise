"""The towns a text can mean: a country's GeoNames cities from the world pack, under every name the pack
knows them by, and the text cleaning both sides go through.

`key` folds a name to what two spellings share: no case, accents or punctuation, a few letters that
transliterations swap. `forms` gives the readings of a town text worth trying, best first: the text as it
is, without what countries put around a town's name ("City", "Municipality of", "г."), and its
comma-separated parts.
"""

import functools
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

SECTIONS = ("PPLX",)  # a section of a populated place: a neighbourhood, never "my town"
GONE = ("PPLQ", "PPLH", "PPLW", "PPLCH")  # abandoned, historical, destroyed
KINDS = ("official", "local", "alias", "transliteration", "former")

_AROUND = re.compile(
    r"^(?:the )?(?:city|town|municipality|municipio|district|commune|gmina|gemeente|city municipality|"
    r"municipal corporation|governorate|province|emirate) (?:of|de|do|da|del) "
    r"|^(?:г|город|пгт|пос|поселок|посёлок|село|с|д|деревня|ст|станица) "
    r"|^(?:tp|tx|tt|thanh pho|thi xa|thi tran|quan|huyen|phuong|xa) "
    r"|^(?:madinat|madinet|markaz|qism|kafr) (?=al |el )"
    r"| (?:city|town|municipality|district|dist|taluk|tehsil|tahsil|mandal|cantonment|cantt|"
    r"municipal corporation|governorate|emirate|province|region|county|prefecture|shi|city council|"
    r"north|south|east|west|central)$"
)
# Arabic: city, governorate, emirate, markaz (a town with its villages), police section; the letters whose
# two forms people mix
_AROUND_ARABIC = re.compile(r"^(?:مدينه|محافظه|اماره|مركز|قسم|بلديه) | (?:قسم|اول|ثان|ثاني|ثالث)$")
_ARABIC = str.maketrans({"ى": "ي", "ی": "ي", "ې": "ي", "ة": "ه", "ک": "ك", "ـ": None, "ٱ": "ا"})
_NUMBERS = re.compile(r"\b\d[\d ]*\b")
_SPLIT = re.compile(r"[,;/|()\[\]\n،]+| - ")
_APOSTROPHES = re.compile(r"[’'`ʻʼʿʾ‘´ʹʺ]")


@functools.lru_cache(maxsize=1 << 20)
def key(text):
    """The folded form two spellings of one name share ("" for a text with no letters)."""
    text = unicodedata.normalize("NFKD", _APOSTROPHES.sub("", text)).casefold()
    text = text.replace("ı", "i").replace("ł", "l").replace("đ", "d").replace("ø", "o").replace("ß", "ss")
    text = text.replace("æ", "ae").replace("ё", "е").translate(_ARABIC)
    text = "".join(c for c in text if not unicodedata.combining(c) or "\u0900" <= c <= "\u0dff")
    text = "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in text)
    return " ".join(text.split())


@functools.lru_cache(maxsize=1 << 20)
def forms(text):
    """The keys a town text may be looked up by, best first, without repeats."""
    whole = key(text)
    out = [whole, bare(whole)]
    parts = [key(p) for p in _SPLIT.split(text)]
    if len(parts) > 1:  # "Andheri East, Mumbai": the last part is the widest, but a state may follow
        for p in reversed(parts):
            out += [p, bare(p)]
    return tuple(k for k in dict.fromkeys(out) if len(k) > 1)


def bare(folded):
    """`folded` without numbers and without the words countries put around a town's name."""
    folded = " ".join(_NUMBERS.sub(" ", folded).split())
    for _ in range(3):  # "caloocan city north"
        folded = _AROUND_ARABIC.sub("", _AROUND.sub("", folded)).strip()
    return folded


@dataclass
class Gazetteer:
    """A country's cities: `ids`, `names`, `lat`, `lon`, `population`, and which rows each key names."""

    ids: list
    names: list
    lat: np.ndarray
    lon: np.ndarray
    population: np.ndarray
    section: np.ndarray  # a neighbourhood of a bigger place
    by_key: dict  # key -> rows, ascending
    states: frozenset  # keys of the country's admin-1 names
    admin1: np.ndarray | None = None
    country: str = ""

    def __len__(self):
        return len(self.ids)

    def names_by_id(self):
        """{id: the keys of every name the city has}."""
        out = {}
        for key, rows in self.by_key.items():
            for row in rows:
                out.setdefault(self.ids[row], []).append(key)
        return out


def load(world, country):
    """The Gazetteer of `country` (alpha-2) from an opened world pack."""
    cities = world["cities"]
    code = np.asarray(cities.column("country").tolist(), dtype=object)
    feature = np.asarray(cities.column("feature_code").tolist(), dtype=object)
    rows = np.flatnonzero((code == country) & ~np.isin(feature, GONE))
    rows = rows[np.argsort(np.asarray([_number(i) for i in _take(cities, "id", rows)]), kind="stable")]
    names = _take(cities, "name", rows)
    by_key = defaultdict(set)
    others = [_take(cities, c, rows) for c in ("asciiname", "aliases", "former_names")]
    for n, texts in enumerate(zip(names, *others, strict=True)):
        for text in (texts[0], texts[1], *texts[2].split("|"), *texts[3].split("|")):
            by_key[key(text)].add(n)
    for n, text in _tagged(world, rows):
        by_key[key(text)].add(n)
    for k in list(by_key):  # "Quezon City" is also asked for as "Quezon"
        if (short := bare(k)) and short != k and short not in by_key:
            by_key[short] = set(by_key[k])
    by_key.pop("", None)
    population = np.asarray(cities.column("population"), dtype=np.float64)[rows]
    return Gazetteer(
        ids=_take(cities, "id", rows),
        names=names,
        lat=np.asarray(cities.lat)[rows],
        lon=np.asarray(cities.lon)[rows],
        population=np.maximum(population, 0.0),
        section=np.isin(feature[rows], SECTIONS),
        by_key={k: sorted(v) for k, v in by_key.items()},
        states=_states(world, country),
        admin1=np.asarray(_take(cities, "admin1", rows)),
        country=country,
    )


def _take(layer, column, rows):
    values = layer.column(column).tolist()
    return [values[r] or "" for r in rows]


def _number(ident):
    return int(ident.rpartition(":")[2])


def _tagged(world, rows):
    """(position in `rows`, name) of the names table's entries of the kinds a text may use."""
    core = world._core
    start, text, kind = (np.asarray(core.array(f"cities/names/{s}")) for s in ("start", "text", "kind"))
    blob = bytes(core.pack.section("cities/names/strings"))
    kinds = world.manifest["names"]["kinds"]
    wanted = {i for i, k in enumerate(kinds) if k in KINDS}
    for n, r in enumerate(rows.tolist()):
        for e in range(int(start[r]), int(start[r + 1])):
            if int(kind[e]) in wanted:
                at = int(text[e])
                yield n, blob[at : blob.index(b"\0", at)].decode("utf-8")


def _states(world, country):
    layer, out = world["admin1"], set()
    code = layer.column("country").tolist()
    for column in ("name", "name_local", "aliases", "name_alt", "region"):
        for c, text in zip(code, layer.column(column).tolist(), strict=True):
            if c == country and text:
                out.update(key(t) for t in text.split("|"))
    return frozenset(out - {""})
