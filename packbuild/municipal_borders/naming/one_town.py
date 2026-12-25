"""Which units may answer where a municipality mostly holds several towns (Sweden's kommuner, Denmark's):
only those that are one town. People name the town they live in, so a unit that holds two would give one
of them the other's name."""

from .towns import NEVER, SECTION


def keep(level, towns, doc, inside):
    """Leave municipal only the units linked to a town with no other town of GeoNames in them
    (`filter.one_town`; a section, Copenhagen's Christianshavn, is no town), those `also` lists and those
    a roll-up makes a part of its `city` (`as: town`): the record says what they are. With `unlinked`
    also those that hold no town at all, whose own name is the only one there. The nearest town answers
    in the others, as without borders."""
    rule = doc.get("filter", {}).get("one_town")
    if not rule or level.name != doc["town"]:
        return
    held = {}
    for t, k in enumerate(inside.tolist()):
        if k >= 0 and towns.kind[t] not in NEVER and towns.kind[t] != SECTION:
            held.setdefault(k, set()).add(towns.ids[t])
    cities = {r["city"] for r in doc.get("rollups", ()) if "city" in r}
    also = set(rule.get("also", ()))
    for k, unit in enumerate(level.units):
        if unit.id in also or unit.geonames in cities:
            continue
        alone = not held.get(k, set()) - {unit.geonames}
        if not alone or not (unit.geonames or rule.get("unlinked")):
            unit.municipal = False
