"""packbuild.quality's `ids` check: get() answers every place's id with that place.

get() found a place only through the search index (the compiled Gatherer::ids keeps a code entry
whose row's id is the one asked for), so a row the index leaves out had an id nothing could ask
for: 399,001 ids of data 2026.12.1. Since #61 it also finds the row no entry finds
(placewise_search's PackIndex::unindexed). What is no place is not asked: a layer of facts about an
area (FACT_LAYERS), and a row with no name (Natural Earth's unassigned admin 1 slivers, which no
lookup answers either).
"""

# layers of facts about an area, not places: no answer gives their ids, and get() finds none of
# them (placewise_search's UNINDEXED_KINDS names the layers with no index it answers)
FACT_LAYERS = ("timezones", "country_facts")


def holds_of(geo):
    """holds(ident): whether the compiled search finds a place with id `ident`, as get() does, without
    building its Entity (a tenth of the time, over every feature of a release)."""
    search = geo.search

    def holds(ident):
        _, found, _ = search.core.get(ident, search.host)
        return isinstance(found, dict) and len(found["groups"]) > 0

    return holds


def check_ids(geo, holds=None):
    """`ids`: get() answers every place's id, of every layer of every pack but FACT_LAYERS, with that
    place; a row with no name is no place. An id the search holds is not asked again; one it
    doesn't, or one get() would read differently (with space around it), is asked of get() itself,
    and is a finding unless it answers that id."""
    from .quality import Finding  # quality runs this check

    holds, out = holds or holds_of(geo), []
    for pack in geo.packs:
        for layer in pack:
            if layer.name in FACT_LAYERS:
                continue
            ids = layer.column("id").tolist()
            names = layer.column("name").tolist() if "name" in layer.fields else [""] * len(ids)
            for ident, name in zip(ids, names, strict=True):
                if not name or (ident == ident.strip() and holds(ident)):
                    continue
                try:
                    got = geo.get(ident).place.id
                except KeyError:
                    got = None
                if got != ident:
                    said = f"answers {got}" if got else "finds nothing"
                    out.append(Finding("ids", ident, f"{pack.name}/{layer.name}: get() {said}"))
    return out
