"""packbuild.quality's `ids` check: get() answers every feature's id with that feature.

get() finds a place only through the search index (the compiled Gatherer::ids keeps a code entry
whose row's id is the one asked for), so a row the index leaves out has an id nothing can ask for.
"""


def holds_of(geo):
    """holds(ident): whether the compiled search finds a place with id `ident`, as get() does, without
    building its Entity (a tenth of the time, over every feature of a release)."""
    search = geo.search

    def holds(ident):
        _, found, _ = search.core.get(ident, search.host)
        return isinstance(found, dict) and len(found["groups"]) > 0

    return holds


def check_ids(geo, holds=None):
    """`ids`: get() answers every feature's id, of every layer of every pack, with that feature. An id
    the search holds is not asked again; one it doesn't, or one get() would read differently (with
    space around it), is asked of get() itself, and is a finding unless it answers that id."""
    from .quality import Finding  # quality runs this check

    holds, out = holds or holds_of(geo), []
    for pack in geo.packs:
        for layer in pack:
            for ident in layer.column("id").tolist():
                if ident == ident.strip() and holds(ident):
                    continue
                try:
                    got = geo.get(ident).place.id
                except KeyError:
                    got = None
                if got != ident:
                    said = f"answers {got}" if got else "finds nothing"
                    out.append(Finding("ids", ident, f"{pack.name}/{layer.name}: get() {said}"))
    return out
