"""What a record may be missing, from the localities of places in each unit:

- roll-ups: units whose people often write a bigger city nearby (the districts of Lima, a
  kecamatan of Bandung);
- spellings: names the source spells otherwise than the people there;
- links: units whose town has another name than the unit (Tingo María, in the distrito Rupa-Rupa).

A suggestion is only that: whoever prepares the record decides, and says in `why` what else shows it
(the city's own government, its postal addresses)."""

from collections import Counter, defaultdict

import numpy as np

from ..naming.names import key, tidy
from ..naming.towns import NEVER, SECTION

LEAST_PLACES = 15  # a unit with fewer says nothing
LEAST_SHARE = 0.2  # of its places that write the city
LEAST_TOWN = 3  # places writing the town a unit may be, for a link
LEAST_LINK = 0.2  # of its places that write the town inside it
LEAST_SPELLED = 5  # places that spell a name another way
WITHIN_KM = 60.0
_KM = 111.2


def find(level, towns, written, lat, lon):
    """(roll-ups, links): roll-ups are [(city town number, [(unit number, places, share writing its
    own name, share writing the city)])], most units first, without the units that already roll up;
    links [(unit number, town number, places, share writing the unit, share writing the town)]."""
    by_key = _biggest_by_key(towns)
    unit = level.locate(lat, lon)
    count, own, other = Counter(), Counter(), defaultdict(Counter)
    index = towns.index()
    for i in np.flatnonzero(unit >= 0).tolist():
        k, t = int(unit[i]), int(written.at[i])
        u = level.units[k]
        if not u.municipal or u.city_geonames:
            continue
        count[k] += 1
        mine = u.keys | (towns.keys[index[u.geonames]] if u.geonames in index else frozenset())
        if written.is_one_of(t, mine):
            own[k] += 1
        elif (city := _city(by_key, written.keys[t], towns, lat[i], lon[i])) is not None:
            other[k][city] += 1
    inside = level.locate(towns.lat, towns.lon)
    out, links = defaultdict(list), []
    for k in sorted(other):
        city, n = min(other[k].items(), key=lambda x: (-x[1], x[0]))
        if int(inside[city]) == k:
            if not level.units[k].geonames and n >= LEAST_TOWN and n >= LEAST_LINK * count[k]:
                links.append((k, city, count[k], own[k] / count[k], n / count[k]))
            continue
        ident = level.units[k].geonames
        smaller = ident not in index or towns.population[index[ident]] < towns.population[city]
        if count[k] >= LEAST_PLACES and n >= LEAST_SHARE * count[k] and smaller:
            out[city].append((k, count[k], own[k] / count[k], n / count[k]))
    return sorted(out.items(), key=lambda x: (-len(x[1]), x[0])), links


def spellings(level, written, lat, lon):
    """{unit name: how places in it mostly write the same name}, where that is another spelling
    (Türkiye's file has "Kadiköy" for Kadıköy)."""
    unit = level.locate(lat, lon)
    seen = defaultdict(Counter)
    for i in np.flatnonzero(unit >= 0).tolist():
        u, text = level.units[int(unit[i])], tidy(written.texts[written.at[i]])
        if key(text) == key(u.name) and not text.isupper() and not text.islower():
            seen[u.name][text] += 1
    out = {}
    for name in sorted(seen):
        text, n = min(seen[name].items(), key=lambda x: (-x[1], x[0]))
        if text != name and n >= LEAST_SPELLED and n >= 2 * seen[name][name]:
            out[name] = text
    return out


def _biggest_by_key(towns):
    out = defaultdict(list)
    for t in range(len(towns)):
        if towns.kind[t] not in NEVER and towns.kind[t] != SECTION:
            for name in towns.keys[t]:
                out[name].append(t)
    return out


def _city(by_key, keys, towns, lat, lon):
    """The biggest town of that name within WITHIN_KM of a point."""
    found = [t for k in keys for t in by_key.get(k, ()) if _km(towns, t, lat, lon) <= WITHIN_KM]
    return max(found, key=lambda t: (int(towns.population[t]), -t), default=None)


def _km(towns, t, lat, lon):
    dy = (towns.lat[t] - lat) * _KM
    dx = (towns.lon[t] - lon) * _KM * np.cos(np.radians(lat))
    return float(np.hypot(dx, dy))


def as_rules(found, level, towns, spec):
    """The suggestions as `rollups` entries of a record, to copy after a look."""
    column, prefix = spec.get("id", {}).get("column", "id"), spec.get("id", {}).get("prefix", "")
    out = []
    for city, units in found:
        ids = [level.units[k].id.removeprefix(prefix) for k, *_ in units]
        low, high = (round(100 * f(share for *_, share in units)) for f in (min, max))
        why = f"{low} to {high}% of the places there write {towns.name[city]} (Overture)"
        out.append({"city": towns.ids[city], "where": {"column": column, "in": ids}, "why": why})
    return out


def apply(doc, found):
    """Put a level's suggestions (check's `suggested_*`) into a record; what the record already says
    stays. Whoever asks for this reviews the result: it is what places write, not a decision."""
    if found["suggested_spelling"]:
        spelling = doc.setdefault("clean", {}).get("spelling", {})
        doc["clean"]["spelling"] = dict(sorted((found["suggested_spelling"] | spelling).items()))
    if found["suggested_links"]:
        links = {ident: town for ident, (town, *_) in found["suggested_links"].items()}
        doc["links"] = links | doc.get("links", {})
    for rule in found["suggested_rollups"]:
        doc.setdefault("rollups", []).append(rule)
    return doc
