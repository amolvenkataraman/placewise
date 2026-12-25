"""`state-line`, a question of packbuild.quality: does the state a lookup answers at a city agree with the
first-level division GeoNames files that city under? The two come from different sources, so where a
state line is drawn wrong, the cities on its wrong side disagree. Data 2026.12.1, on Natural Earth's
lines everywhere but in the US and Canada, put Gwangju in South Jeolla, Gwangmyeong in Seoul and
Azcapotzalco in the State of Mexico.

GeoNames' codes are not ISO's, so a division stands for the state most of its cities are answered in, if
that is most of them (WITNESS): a division that is another level than our states (the Philippines'
regions) says nothing. A city answered in another country is a matter of that border, not of a state
line, and is not asked. GeoNames has mistakes of its own, a few per thousand cities, so a country is
found only when SHARE of its cities disagree."""

from collections import defaultdict
from typing import NamedTuple

import numpy as np

from placewise.constants import lookup

WITNESS = 0.75
SHARE = 0.01
LEAST = 3  # cities


class Wrong(NamedTuple):
    row: int  # of the cities layer
    answered: str  # the admin1's name
    division: str  # GeoNames' name of its own


def divisions(codes, ids):
    """{GeoNames division: the admin1 id it stands for}, from the cities' two columns."""
    count = defaultdict(lambda: defaultdict(int))
    for c, i in zip(codes, ids, strict=True):
        if c and i:
            count[c][i] += 1
    out = {}
    for c, by in count.items():
        best = max(sorted(by), key=lambda i: by[i])
        if by[best] >= WITNESS * sum(by.values()):
            out[c] = best
    return out


def answered(admin, lat, lon):
    """Per point (state, its name, its country's code) as the engine answers de facto; the state is an
    id or, for one the world pack doesn't have, its code and name."""
    a = {}
    admin.answer(a, np.asarray(lat), np.asarray(lon), (lookup.DE_FACTO,))
    ids, names = admin.admin1.column("id"), admin.admin1.column("name")
    codes = admin.worldviews.code
    out = []
    for i, (row, country) in enumerate(zip(a["aidx"].tolist(), a["view"].tolist(), strict=True)):
        own = a["own"].get(i)
        state = ("/".join(own), own[1]) if own else (ids[row], names[row]) if row >= 0 else ("", "")
        out.append((*map(str, state), str(codes[country]) if country >= 0 else ""))
    return out


def disagreements(geo):
    """{country: (cities asked, [Wrong, biggest city first])}."""
    layer = geo.layers.layer("world/cities")
    country, code, name = (layer.column(f) for f in ("country", "admin1", "admin1_name"))
    people = np.nan_to_num(np.asarray(layer.column("population"), dtype=float))
    at = answered(geo.admin, layer.lat, layer.lon)
    held = [c for _, _, c in at]
    keys = [f"{c}.{d}" if d and c == h else "" for c, d, h in zip(country, code, held, strict=True)]
    stands_for = divisions(keys, [state for state, _, _ in at])
    asked, wrong = defaultdict(int), defaultdict(list)
    for i, key in enumerate(keys):
        if (want := stands_for.get(key)) and at[i][0]:
            asked[country[i]] += 1
            if at[i][0] != want:
                wrong[country[i]].append(Wrong(i, at[i][1], str(name[i])))
    return {c: (n, sorted(wrong[c], key=lambda w: (-people[w.row], w.row))) for c, n in sorted(asked.items())}


def check_state_lines(geo):
    """The `state-line` findings, one per country."""
    from .quality import Finding

    names = geo.layers.layer("world/cities").column("name")
    out = []
    for country, (asked, wrong) in disagreements(geo).items():
        if len(wrong) >= max(LEAST, SHARE * asked):
            some = ", ".join(f"{names[w.row]} in {w.answered}, not {w.division}" for w in wrong[:3])
            out.append(Finding("state-line", country, f"{len(wrong)} of {asked} cities: {some}"))
    return out
