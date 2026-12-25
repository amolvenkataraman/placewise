"""Which postcode each evidence point's text means.

A code is kept as its country writes it (upper case, one space or hyphen where the national form has it).
Only codes of the country's commonest shape count ("99999", "A9A 9A9"), used by enough points close to
one another; the shape is read off the data, so a phone number or a town typed in the field is out. Codes
whose points lie all over the country (a firm's head office, a default) say nothing.
"""

import re
from collections import Counter

import numpy as np

from ..sources.evidence import encode
from .link import NONE, Towns, km

MIN_POINTS = 5
SHAPE_SHARE = 0.05  # a shape at least this share of the codes is one the country uses
MAX_SPREAD_KM = 40.0  # half a code's points lie within this of their middle
REACH_KM = 5.0
_JUNK = re.compile(r"[^0-9A-Z \-]")


def clean(text):
    """The code as a key: upper case, no stray signs, single spaces."""
    return " ".join(_JUNK.sub("", text.upper()).split())


def filler(code):
    """Whether a code is what people type for "none": one character repeated (00000), or 12345."""
    signs = code.replace(" ", "").replace("-", "")
    return len(set(signs)) <= 1 or "1234567890".startswith(signs)


def shape(code):
    return re.sub(r"[A-Z]", "A", re.sub(r"[0-9]", "9", code))


def link(lat, lon, texts, cut=None):
    """(code row per point or NONE, the codes as Towns: id and name the code, at its points' median).
    `cut`: keep this many leading characters of a code (4 in the Netherlands, whose full code is a street)."""
    texts = encode(texts)
    rows, table = texts.codes, texts.table
    codes = [clean(t) for t in table]
    if cut is not None:
        codes = [c[:cut].strip() if len(c) > cut else c for c in codes]
    used = Counter()
    for code, n in zip(codes, np.bincount(rows, minlength=len(table)).tolist(), strict=True):
        if any(ch.isdigit() for ch in code) and not filler(code):
            used[shape(code)] += n
    total = sum(used.values())
    shapes = {s for s, n in used.items() if n >= SHAPE_SHARE * total}
    names = sorted({c for c in codes if shape(c) in shapes and not filler(c)})
    at = {c: i for i, c in enumerate(names)}
    code = np.array([at.get(c, NONE) for c in codes], dtype=np.int64)[rows]
    order = np.argsort(code, kind="stable")
    bounds = np.searchsorted(code[order], np.arange(len(names) + 1))
    middle, good = np.zeros((len(names), 2)), np.zeros(len(names), dtype=bool)
    for i in range(len(names)):
        mine = order[bounds[i] : bounds[i + 1]]
        middle[i] = np.median(lat[mine]), np.median(lon[mine])
        far = np.median(km(lat[mine], lon[mine], *middle[i]))
        good[i] = len(mine) >= MIN_POINTS and far <= MAX_SPREAD_KM
    code = np.where((code != NONE) & good[code], code, NONE)
    units = Towns(names, names, middle[:, 0], middle[:, 1], np.full(len(names), REACH_KM))
    return code, units
