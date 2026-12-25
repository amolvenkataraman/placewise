"""Official metro areas: a country's own list of the units each is made of, drawn as their union.

A list is a JSON file (placewise-data `datasets/metros/<iso3>.json`): `country`, `status`, `source` (a
registry id), `year`, `definition` (whose list it is, with its URL), `units` (the layers of finished packs
the members are rows of, best first: a member comes from the first that has it), `complete` and `metros`,
each with `id`, `name` (as published, in `language`), `short_name`, `type` (as published), `members` and
`not_drawn` (the names of members no layer has a unit for, usually []) and, where the source says how many
units a metro area has, `counted`: a list with more or fewer is refused.

A country with a complete list has no modelled areas. Where a country has no list of all of them, only
laws that make some (`complete` false: Barcelona's, Greater Santiago's), the modelled ones stay, but for
those whose city an official one holds."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from placewise.model import Feature, Outline

from ..municipal_borders.naming.names import key
from ..regions_layer import feature_rings, region_area_km2, union
from .fua import NAMED_PEOPLE

STATUSES = ("draft", "approved")
FIELDS = {"country", "status", "language", "source", "year", "definition", "units", "complete", "metros"}
SLIVER_KM2 = 0.5  # a smaller hole is two members' borders overlapping, not a unit left out
METRO_FIELDS = {"id", "name", "short_name", "type", "members", "not_drawn"}


class ListError(ValueError):
    """A list that can't be drawn: a member the pack lacks, or one in two metro areas."""


@dataclass
class Official:
    country: str
    source: str
    year: str
    language: str
    id: str
    name: str
    short_name: str
    type: str
    feature: object
    city: int = -1


def load(folder, drafts=False):
    """Every list in a folder, checked, in file order; drafts only when asked for."""
    files = sorted(Path(folder).glob("*.json"))
    docs = [check(json.loads(p.read_text(encoding="utf-8")), p.name) for p in files]
    return [d for d in docs if drafts or d["status"] != "draft"]


def check(doc, where):
    if set(doc) != FIELDS or doc["status"] not in STATUSES or not doc["units"]:
        raise ListError(f"{where}: needs exactly {sorted(FIELDS)}, status one of {STATUSES}, and units")
    owner, ids = {}, set()
    for m in doc["metros"]:
        if set(m) - {"counted"} != METRO_FIELDS or not m["members"]:
            raise ListError(f"{where}: {m.get('id')} needs exactly {sorted(METRO_FIELDS)}, and members")
        if m["id"] in ids:
            raise ListError(f"{where}: {m['id']} is listed twice")
        ids.add(m["id"])
        have = len(m["members"]) + len(m["not_drawn"])
        if m.get("counted", have) != have:
            raise ListError(f"{where}: {m['id']} has {have} members, its source counts {m['counted']}")
        for unit in m["members"]:
            if unit in owner:
                raise ListError(f"{where}: {unit} is in {owner[unit]} and {m['id']}")
            owner[unit] = m["id"]
    return doc


def units(layers, wanted, open_layer):
    """({unit id: feature}, the registry ids of their outlines) of the wanted ids, each from the first of
    `layers` that has it; `open_layer("jpn-states/states")` gives an open polygon layer."""
    found, sources = {}, set()
    for name in layers:
        opened = open_layer(name)
        rows = [(i, u) for i, u in enumerate(opened.column("id")) if u in wanted and u not in found]
        found |= {u: opened.feature(i) for i, u in rows}
        if "source" in opened.fields:
            column = opened.column("source")
            sources |= {column[i] for i, _ in rows}
        elif rows:
            sources |= set(opened.sources)
    return found, sources


def draw(doc, open_layer):
    """(a list's metro areas as Officials, the registry ids of their units' outlines)."""
    wanted = {u for m in doc["metros"] for u in m["members"]}
    found, sources = units(doc["units"], wanted, open_layer)
    out = []
    for m in doc["metros"]:
        if missing := [u for u in m["members"] if u not in found]:
            raise ListError(f"{m['id']}: no unit {', '.join(missing)} in {', '.join(doc['units'])}")
        feature = filled(union(m["id"], feature_rings([found[u] for u in m["members"]])))
        out.append(
            Official(doc["country"], doc["source"], doc["year"], doc["language"], m["id"], m["name"],
                     m["short_name"], m["type"], feature)
        )  # fmt: skip
    return out, sources


def replaced(areas, drawn, places):
    """The modelled areas left beside the drawn official ones: not those whose city one of them holds."""
    held = np.zeros(len(areas), dtype=bool)
    lat, lon = (np.array([axis[a.city] for a in areas]) for axis in (places.lat, places.lon))
    for m in drawn:
        ours = np.flatnonzero([a.country == m.country for a in areas])
        for outline in m.feature.outlines:
            held[ours] |= outline.contains(lat[ours], lon[ours])
    return [a for a, out in zip(areas, held.tolist(), strict=True) if not out]


def filled(feature):
    """The union without the slivers its members' separately simplified borders leave in it: a gap
    between two members is a hole, and where two overlap a shell of its own, which even-odd reads as
    one more hole."""
    outlines = []
    for shell, *holes in (o.rings for o in feature.outlines):
        kept = [h for h in holes if _km2(h) >= SLIVER_KM2]
        outlines.append((_km2(shell), Outline((shell, *kept))))
    small = [i for i, (km2, _) in enumerate(outlines) if km2 < SLIVER_KM2]
    if small:
        lat, lon = np.array([np.mean(outlines[i][1].rings[0], axis=0) for i in small]).T
        inside = np.zeros(len(small), dtype=bool)
        for km2, outline in outlines:
            if km2 >= SLIVER_KM2:
                inside |= outline.contains(lat, lon)
        gone = {i for i, held in zip(small, inside.tolist(), strict=True) if held}
        outlines = [o for i, o in enumerate(outlines) if i not in gone]
    return Feature(tuple(o for _, o in outlines), {}, feature.id)


def _km2(ring):
    return abs(region_area_km2(Feature((Outline((ring,)),))))


def link(metros, places, names):
    """Set each metro area's city: the biggest of its country inside it that has one of its names
    ("Tlaxcala-Apizaco" is either). `names(rows)` gives the names cities show in every language
    (links.shown_names): the world pack keeps "Ciudad de México" only there."""
    for country in {m.country for m in metros}:
        big = np.flatnonzero((places.country == country) & (places.people >= NAMED_PEOPLE)).tolist()
        for i, (_, shown) in zip(big, names(big), strict=True):
            places.keys[i] = places.keys[i] | {key(t) for t in shown.values()}
    for m in metros:
        wanted = [key(m.short_name), *(key(p) for p in m.short_name.split("-"))]
        ours = np.flatnonzero(places.country == m.country)
        named = [i for i in ours.tolist() if not places.keys[i].isdisjoint(wanted)]
        lat, lon = places.lat[named], places.lon[named]
        held = np.zeros(len(named), dtype=bool)
        for outline in m.feature.outlines:
            held |= outline.contains(lat, lon)
        inside = [i for i, h in zip(named, held.tolist(), strict=True) if h]
        inside.sort(key=lambda i: (-places.people[i], places.ids[i]))
        m.city = next((i for w in wanted for i in inside if w in places.keys[i]), -1)
