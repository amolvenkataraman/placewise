"""Draft a record: its units and rule are given, and each state gets the world pack's admin1 it
overlaps. What can't be matched stays without an id (`id` ""), for a person to say what it is."""

from placewise.constants.countries.countries import BY_ALPHA3

from ..municipal_borders.measure import people
from ..municipal_borders.read import files
from . import dissolve, match


def names_of(doc, found, keys):
    """{state: the name its units' file gives it} where the units carry one."""
    column = doc["state"].get("column", "")
    name = column.replace("_pcode", "_name") if column.endswith("_pcode") else ""
    out = {}
    for u, k in zip(found, keys, strict=True):
        if k is not None and name and u.attributes.get(name):
            out.setdefault(k, u.attributes[name])
    return out


def overlap(doc, cache, packs):
    """(the state of each unit, {state: name}, the Pairs, the world's admin1 layer) of a record."""
    from placewise.packs import open_pack

    path = files.pack_path(packs, "world")
    world = open_pack(path)
    found, feats = dissolve.units(doc, cache, packs)
    shapes = [dissolve.polygon(f) for f in feats]
    keys = dissolve.state_of(doc, found, shapes, cache, packs)
    cells = people.cells(cache, path, BY_ALPHA3[doc["iso3"]].alpha2)
    of_cell = match.cell_states(shapes, keys, cells)
    pairs = match.pairs(of_cell, match.world_rows(world, cells), cells.people)
    return keys, names_of(doc, found, keys), pairs, world["admin1"]


def fill(doc, cache, packs):
    """The record with a `states` entry for each state it has none for, and what it could not match:
    [(state, name, its biggest Pairs)]."""
    keys, names, pairs, admin1 = overlap(doc, cache, packs)
    ids, linked = admin1.column("id"), match.links(pairs)
    states, open_ = dict(doc.get("states", {})), []
    for key in sorted({k for k in keys if k}):
        if key in states:
            continue
        states[key] = {"id": str(ids[linked[key].row]) if key in linked else ""}
        if key in names:
            states[key]["name"] = names[key]
        if key not in linked:
            most = [x for x in pairs if x.state == key][:4]
            shares = [(str(ids[x.row]) if x.row >= 0 else "", x) for x in most]
            open_.append((key, names.get(key, ""), shares))
    return doc | {"states": dict(sorted(states.items()))}, open_
