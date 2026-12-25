"""The names of the world pack's cities in every language it has, for naming the metro area round one
(docs/pack-format.md, "Names tables")."""

import json

SHOWN = ("official", "local")  # the kinds of name an answer shows


def shown_names(layer, rows):
    """Per row of an open layer, (its names region, {tag: the name an answer shows in it}); "en" is
    always there, the stored name where no source gives an English one."""
    core, base = layer._core, f"{layer.name}/names"
    stored = layer.column("name")
    if core.pack.array(f"{base}/start") is None:
        raise ValueError(f"{layer.name}: the world pack has no names tables")
    start, text, tag, kind, region = (
        core.array(f"{base}/{c}") for c in ("start", "text", "tag", "kind", "region")
    )
    blob = core.pack.section(f"{base}/strings")
    meta = json.loads(core.pack.manifest)["names"]
    out = []
    for r in rows:
        shown, last = {}, None
        for e in range(int(start[r]), int(start[r + 1])):
            if tag[e] != last and meta["kinds"][kind[e]] in SHOWN:  # a tag's first entry
                at = int(text[e])
                shown[meta["tags"][tag[e]]] = blob[at : blob.index(b"\0", at)].decode("utf-8")
            last = tag[e]
        shown.pop("und", None)
        shown.setdefault("en", stored[r])
        out.append((meta["regions"][region[r]], shown))
    return out
