"""Where placewise.constants.worldviews (what the engine answers today) and the worldview dataset
(what the decision register proposes) disagree."""

from . import DE_FACTO
from .rules import answer


def constants_drift(docs, area_ids):
    """Where placewise.constants.worldviews (what the engine answers today) and the dataset (what
    the register proposes) disagree, as (table, key, today, dataset) tuples. `area_ids` maps the
    worldviews layer's area names to their `ne:<NE_ID>` ids. placewise#20 moves the tables to the
    dataset; until then each difference is one the register changes."""
    from placewise.constants import worldviews as wv
    from placewise.constants.countries.countries import BY_ALPHA3

    def a2(a3):
        return BY_ALPHA3[a3].alpha2 if a3 in BY_ALPHA3 else f"ne:{a3}"

    areas, units = docs["areas"]["areas"], docs["units"]["units"]
    drift = []
    for a3, holder in wv.DE_FACTO_UNITS.items():
        unit = units.get(f"ne:{a3}", {})
        if unit.get("holder") != a2(holder):
            drift.append(("DE_FACTO_UNITS", a3, a2(holder), unit.get("holder")))
    for view, merges in wv.VIEW_UNITS.items():
        for a3, into in merges.items():
            got = answer(units.get(f"iso:{a2(a3)}", {"views": {}}), view)
            if got != a2(into):
                drift.append(("VIEW_UNITS", f"{view} {a3}", a2(into), got))
    for view, table in wv.VIEW_ADMIN1.items():
        for name, admin1 in table.items():
            area = areas.get(area_ids.get(name), {})
            got = (
                area.get("admin1")
                if view == DE_FACTO or view not in area.get("views", {})
                else area["views"][view].get("admin1")
            )
            if got != admin1:
                drift.append(("VIEW_ADMIN1", f"{view} {name}", admin1, got))
    names = docs["names"]["names"]
    for view, table in wv.VIEW_AREA_NAMES.items():
        for name, label in table.items():
            got = names.get(area_ids.get(name), {}).get("views", {}).get(view)
            if got != label:
                drift.append(("VIEW_AREA_NAMES", f"{view} {name}", label, got))
    for a3 in sorted(wv.UNFLAGGED_HOLDERS):
        held = sorted(
            a["ne_name"] for a in areas.values() if a.get("holder") == a2(a3) and a.get("disputed", True)
        )
        if held:
            drift.append(("UNFLAGGED_HOLDERS", a3, "not flagged", f"flagged: {', '.join(held)}"))
    return drift
