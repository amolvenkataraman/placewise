"""Two questions of packbuild.quality about the states.

`state-line`: does the state a lookup answers at a city agree with the
first-level division GeoNames files that city under? The two come from different sources, so where a
state line is drawn wrong, the cities on its wrong side disagree. Data 2026.12.1, on Natural Earth's
lines everywhere but in the US and Canada, put Gwangju in South Jeolla, Gwangmyeong in Seoul and
Azcapotzalco in the State of Mexico.

GeoNames' codes are not ISO's, so a division stands for the state most of its cities are answered in, if
that is most of them (WITNESS): a division that is another level than our states (the Philippines'
regions) says nothing. A city answered in another country is a matter of that border, not of a state
line, and is not asked. GeoNames has mistakes of its own, a few per thousand cities, so a country is
found only when SHARE of its cities disagree.

`state-name`: is a state labelled as another one of its country? `state-line` can't see it, as a division
stands for an outline, whatever that is called: data 2026.12.1 answers Georgetown in "East
Berbice-Corentyne" and Asmara in "Anseba" (packbuild.state_names, which puts them right in the build)."""

from collections import defaultdict
from typing import NamedTuple

import numpy as np

from placewise.constants import lookup

from .state_names import divisions, mislabelled

SHARE = 0.01
LEAST = 3  # cities


class Wrong(NamedTuple):
    row: int  # of the cities layer
    answered: str  # the admin1's name
    division: str  # GeoNames' name of its own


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


def _divided(geo):
    """(the state answered at each city, each city's GeoNames division, what those stand for)."""
    layer = geo.layers.layer("world/cities")
    at = answered(geo.admin, layer.lat, layer.lon)
    keys = [
        f"{c}.{d}" if d and c == h else ""
        for c, d, (_, _, h) in zip(layer.column("country"), layer.column("admin1"), at, strict=True)
    ]
    return at, keys, divisions(keys, [state for state, _, _ in at])


def disagreements(geo, divided=None):
    """{country: (cities asked, [Wrong, biggest city first])}."""
    layer = geo.layers.layer("world/cities")
    country, name = layer.column("country"), layer.column("admin1_name")
    people = np.nan_to_num(np.asarray(layer.column("population"), dtype=float))
    at, keys, stands_for = divided or _divided(geo)
    asked, wrong = defaultdict(int), defaultdict(list)
    for i, key in enumerate(keys):
        if (want := stands_for.get(key)) and at[i][0]:
            asked[country[i]] += 1
            if at[i][0] != want:
                wrong[country[i]].append(Wrong(i, at[i][1], str(name[i])))
    return {c: (n, sorted(wrong[c], key=lambda w: (-people[w.row], w.row))) for c, n in sorted(asked.items())}


def check_states(geo):
    """The `state-line` and `state-name` findings."""
    divided = _divided(geo)
    return [*check_state_lines(geo, divided), *check_state_names(geo, divided)]


def check_state_names(geo, divided=None):
    """The `state-name` findings, one per state labelled as another."""
    from .quality import Finding

    at, keys, stands_for = divided or _divided(geo)
    layer = geo.layers.layer("world/cities")
    world = geo.layers.layer("world/admin1")
    states = {
        i: (c, n)
        for i, c, n in zip(*(world.column(f).tolist() for f in ("id", "country", "name")), strict=True)
    }
    states |= {i: (c, n) for i, n, c in at if i}  # an official state's own name
    named = dict(zip(keys, layer.column("admin1_name").tolist(), strict=True))
    wrong = mislabelled({d: (str(named[d]), i) for d, i in stands_for.items()}, states)
    out = []
    for ident, to in wrong.items():
        city = next(n for n, k in zip(layer.column("name"), keys, strict=True) if stands_for.get(k) == ident)
        out.append(
            Finding(
                "state-name", ident, f"{city} is in {states[ident][1]!r}, and that is {states[to][1]} ({to})"
            )
        )
    return out


def check_state_lines(geo, divided=None):
    """The `state-line` findings, one per country."""
    from .quality import Finding

    names = geo.layers.layer("world/cities").column("name")
    out = []
    for country, (asked, wrong) in disagreements(geo, divided).items():
        if len(wrong) >= max(LEAST, SHARE * asked):
            some = ", ".join(f"{names[w.row]} in {w.answered}, not {w.division}" for w in wrong[:3])
            out.append(Finding("state-line", country, f"{len(wrong)} of {asked} cities: {some}"))
    return out
