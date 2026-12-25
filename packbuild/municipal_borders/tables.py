"""The units' official names as a names table (docs/pack-format.md, "Names tables"), so that an answer
shows a unit in the reader's language: นนทบุรี in Thai, Nonthaburi in English. The language policy is
the one the published world pack carries."""

import json


def policy(world):
    """The language policy of the world pack at `world`."""
    from placewise import _core

    return json.loads(_core.Pack(str(world)).manifest)["names"]["policy"]


def names(levels):
    """{layer: {unit id: (country, [(tag, name, kind, source)])}} of [(country, Level)]."""
    out = {}
    for code, level in levels:
        table = out.setdefault(level.name, {})
        for unit in level.units:
            entries = [
                (tag, name, "official", level.source)
                for tag, name in sorted(unit.names.items())
                if name and tag != "und"
            ]
            if entries:
                table[unit.id] = (code, entries)
    return {layer: table for layer, table in out.items() if table}


def add(manifest, sections, ids, tables, language_policy):
    """Add the tables to a published pack's `manifest` and `sections` ({name: [name, dtype code,
    shape, bytes]}); `ids` {layer: its ids in row order}."""
    from ..pack3.convert import section_list
    from ..pack3.names import add_location

    if not tables:
        return
    if others := set(manifest.pop("names", {}).get("layers", ())) - set(tables):
        raise ValueError(f"{manifest['name']} has names for {sorted(others)}: rebuild it from its sources")
    for name in [n for n in sections if n.split("/")[0] in tables and "/names/" in n]:
        del sections[name]
    found = {}
    add_location(manifest, found, list(manifest["layers"]), ids, (tables, language_policy, {}))
    sections.update({s[0]: list(s) for s in section_list(found)})
