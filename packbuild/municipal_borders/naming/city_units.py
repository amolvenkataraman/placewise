"""The city of a unit where GeoNames has no town of that name: a unit of another layer, such as the
kabupaten Badung for the kecamatan Kuta (`city_unit`, which the engine reads)."""

from ..read import files
from .names import key


def fill(level, doc, packs):
    """Give the units without a city the one a `unit` roll-up names; returns the problems."""
    problems = []
    for rule in doc.get("rollups", ()):
        if "unit" not in rule or level.name != doc["town"]:
            continue
        layer, rows = files.pack_rows(rule["unit"], rule["unit"]["layer"], packs, doc["iso3"])
        ids, names, found = layer.column("id"), layer.column("name"), {}
        for r in rows.tolist():
            found.setdefault(str(names[r]), []).append(str(ids[r]))
        missing = set()
        for unit in level.units:
            if not unit.municipal or unit.city_geonames or unit.city_unit:
                continue
            name = unit.attributes[rule["name"]]
            same = found.get(name, ())
            if len(same) == 1:
                unit.city_unit, unit.city_name = same[0], name
                unit.city_keys = frozenset({key(name)})
            else:
                missing.add(f"rollups: {len(same)} units of {rule['unit']['pack']} are named {name}")
        problems += sorted(missing)
    return problems
