"""The names world-admin ships of the `world` pack's (packbuild.world_admin): the display names, one
per tag, in LANGUAGES and in each place's local languages, with its stored name and the English fallback.
Aliases stay out, as the pack has no search."""

NAMED = ("countries", "admin1")
# the languages every place is named in where a source has the name; its local languages besides
LANGUAGES = ("en", "zh", "ja", "ko", "fr", "de", "es", "pt", "it", "ru", "hi", "ar")


def display_names(entries):
    """The entries of a names table's feature that world-admin keeps, of [(tag, text, kind, source,
    where)]: per tag the display name (the first official or local one), in LANGUAGES, in the
    place's local languages or untagged (`where` "location"), and the English fallback. A regional
    tag's name is left out where its shorter tag has the same text (zh-Hant-TW beside zh-Hant):
    a request for it finds that."""
    from .localnames import tags
    from .localnames.candidates import TRANSLIT
    from .localnames.ship.tables import DISPLAY, LOCATION

    shown, out = {}, []
    for tag, text, kind, source, where in entries:
        language = tags.language(tag)
        if where != LOCATION and language not in LANGUAGES:
            continue
        if kind in DISPLAY and tag not in shown:
            shown[tag] = text
        elif not (kind == TRANSLIT and language == "en"):
            continue
        out.append((tag, text, kind, source))
    return [
        e for e in out
        if not (tags.split(e[0])[2] and shown.get(tags.join(*tags.split(e[0])[:2], "")) == e[1])
    ]  # fmt: skip


def names_for(path):
    """(tables, language policy, decisions) for packbuild.pack3.convert.Converter from the names table
    file `path`: the `world` pack's NAMED layers, `display_names` of each feature."""
    from .localnames.ship.tables import read_table
    from .pack3 import names

    tables = {layer: {} for layer in NAMED}
    for (pack, layer, ident), region, entries in read_table(path):
        if pack == "world" and layer in tables and (kept := display_names(entries)):
            tables[layer][ident] = (region, kept)
    return tables, names.policy(), names.decisions(path, "world")
