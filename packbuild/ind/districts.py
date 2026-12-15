"""PIN code areas -> states and districts, from the India Post directory alone (GODL-India).

A PIN area's district and state are the ones most of its post offices are filed under in the
directory (packbuild.sources.ind.indiapost.pincode_districts). PIN areas are delivery zones and
cross administrative lines, so the derived layers are postal approximations.

- "indiapost": the directory's district for the PIN code. Its spelling is matched (folded) to the
  curated districts of its state (datasets/names/ind.json: names, former names and aliases), so
  AURANGABAD in Maharashtra is Chhatrapati Sambhajinagar and AHMEDNAGAR and AHMADNAGAR are one
  district; any other district keeps the directory's name, in title case.
- "neighbours": a PIN area with no office in the directory takes the state and district of the
  neighbour it shares the longest border with, repeated until nothing changes (islands with no
  neighbour get none).

District ids derive from the state and the name shown: `indiapost:district:<ISO 3166-2>:<slug>`,
the slug being the name in lower case ASCII with every other run of characters a hyphen
(`indiapost:district:IN-MH:chhatrapati-sambhajinagar`). The curated names map India Post's old
and new spellings to one name, so an id survives the directory's updates; it changes only when the
district itself is renamed (the curated entry then gets a former name).
"""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from .names import folded, other_names

ID_PREFIX = "indiapost:district:"
_SMALL = {"and", "of", "the"}


def title_case(name):
    """The directory's upper-case name as a name ("24 PARAGANAS NORTH" -> "24 Paraganas North",
    "LAHUL AND SPITI" -> "Lahul and Spiti", "KAIMUR (BHABUA)" -> "Kaimur (Bhabua)")."""
    words = " ".join((name or "").split()).lower().split(" ")
    out = []
    for i, w in enumerate(words):
        if i and w in _SMALL:
            out.append(w)
        else:
            out.append(re.sub(r"(^|[^a-z'])([a-z])", lambda m: m.group(1) + m.group(2).upper(), w))
    return " ".join(out)


def slug(name):
    """ "Chhatrapati Sambhajinagar" -> "chhatrapati-sambhajinagar"."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def district_id(state_code, name):
    return f"{ID_PREFIX}{state_code}:{slug(name)}"


@dataclass(frozen=True)
class District:
    id: str
    name: str
    state_code: str  # "IN-MH"
    aliases: tuple  # former names, then other names, then the directory's other spellings
    indiapost_names: tuple  # the directory's spellings, as published


@dataclass(frozen=True)
class Assignment:
    """Per PIN code (in the pincodes layer's order): its district id ("" for none), state code
    and the rule that gave them; `districts` {id: District}."""

    district: list
    state: list
    rule: list
    districts: dict


def adjacency(features):
    """{(i, j): shared border length} for features (lists of (n, 2) rings) that share edges with
    identical vertices (India Post's areas do), i < j. Lengths are in degrees (for ranking)."""
    owner, a, b = [], [], []
    for i, rings in enumerate(features):
        for r in rings:
            if len(r) < 2:
                continue
            owner.append(np.full(len(r), i, dtype=np.int64))
            a.append(r)
            b.append(np.roll(r, -1, axis=0))
    if not owner:
        return {}
    owner, a, b = np.concatenate(owner), np.vstack(a), np.vstack(b)
    vertices, index = np.unique(np.vstack([a, b]), axis=0, return_inverse=True)
    index = index.ravel()
    u, v = index[: len(a)], index[len(a) :]
    lo, hi = np.minimum(u, v), np.maximum(u, v)
    key = lo.astype(np.int64) * len(vertices) + hi
    order = np.argsort(key, kind="stable")
    key, owner_sorted = key[order], owner[order]
    length = np.hypot(*(a[order] - b[order]).T)
    same = np.flatnonzero(key[1:] == key[:-1])
    out = defaultdict(float)
    for k in same.tolist():
        i, j = int(owner_sorted[k]), int(owner_sorted[k + 1])
        if i != j:
            out[min(i, j), max(i, j)] += float(length[k])
    return dict(out)


def _neighbours(adj, n):
    nb = [dict() for _ in range(n)]
    for (i, j), w in adj.items():
        nb[i][j] = nb[i].get(j, 0.0) + w
        nb[j][i] = nb[j].get(i, 0.0) + w
    return nb


def _spread(values, how, nb, eligible, label, same=None):
    """Fill values[i] == "" for eligible i from the neighbour with the longest shared border,
    until nothing changes; `same(i, value)` may veto a value."""
    changed = True
    while changed:
        changed = False
        updates = {}
        for i in np.flatnonzero(eligible).tolist():
            if values[i]:
                continue
            weight = Counter()
            for j, w in nb[i].items():
                if values[j] and (same is None or same(i, values[j])):
                    weight[values[j]] += w
            if weight:
                updates[i] = max(weight, key=lambda v, weight=weight: (weight[v], v))
        for i, v in updates.items():
            values[i], how[i] = v, label
            changed = True


def assign(pins, rings, indiapost, names):
    """The Assignment for PIN areas `pins` with `rings` (per PIN, its (n, 2) lon/lat rings, as
    regions_layer.feature_rings winds them), `indiapost` (directory district name, ISO state code)
    per PIN and the curated `names` (packbuild.ind.names.Names)."""
    n = len(pins)
    key, how = [""] * n, [""] * n
    spellings = defaultdict(Counter)  # key -> the directory's spellings, by PIN areas
    curated = {}  # key -> curated entry
    for i, (name, state) in enumerate(indiapost):
        if not name or not state:
            continue
        entry = names.district(state, name)
        k = f"{state}|{entry['name']}" if entry else f"{state}|{folded(name)}"
        key[i], how[i] = k, "indiapost"
        spellings[k][name] += 1
        if entry:
            curated[k] = entry
    _spread(key, how, _neighbours(adjacency(rings), n), np.ones(n, dtype=bool), "neighbours")
    districts, id_of = {}, {}
    for k in sorted(spellings):
        state = k.partition("|")[0]
        published = sorted(spellings[k], key=lambda s, c=spellings[k]: (-c[s], s))
        entry = curated.get(k)
        name = entry["name"] if entry else title_case(published[0])
        aliases, seen = [], {folded(name)}
        for other in (*(other_names(entry) if entry else ()), *(title_case(s) for s in published)):
            if folded(other) not in seen:  # one spelling of each name: the curated one first
                seen.add(folded(other))
                aliases.append(other)
        d = District(district_id(state, name), name, state, tuple(aliases), tuple(published))
        if d.id in districts:
            raise ValueError(f"two districts make the id {d.id}: rename one in datasets/names/ind.json")
        districts[d.id], id_of[k] = d, d.id
    return Assignment([id_of.get(k, "") for k in key], [k.partition("|")[0] for k in key], how, districts)
