"""The world pack's `cities` (GeoNames) of one country: position, kind, population and every name in
every language the pack has, for linking units to them."""

import json
from dataclasses import dataclass, field

import numpy as np

from .names import key

# how much of a place a feature code says it is: capitals, seats by level, then plain places
KIND_RANK = {"PPLC": 6, "PPLG": 6, "PPLA": 5, "PPLA2": 4, "PPLA3": 3, "PPLA4": 2, "PPLA5": 2}
DISPLAY = ("official", "local")  # the kinds of name an answer shows
SECTION = "PPLX"  # a part of a town: links to a unit only when nothing better does
NEVER = frozenset(("PPLH", "PPLQ", "PPLW", "PPLCH", "STLMT"))  # historical, abandoned, destroyed


@dataclass
class Towns:
    ids: list
    name: list
    lat: np.ndarray
    lon: np.ndarray
    kind: list
    population: np.ndarray
    keys: list = field(default_factory=list)  # per town, the set of its names' keys
    shown: list = field(default_factory=list)  # per town, the name an answer shows there
    english: list = field(default_factory=list)  # per town, the name it shows in English, or ""

    def __len__(self):
        return len(self.ids)

    def rank(self, i):
        return 0 if self.kind[i] == SECTION else KIND_RANK.get(self.kind[i], 1)

    def index(self):
        return {ident: i for i, ident in enumerate(self.ids)}


def load(world_path, iso2):
    """The Towns of a country, in id order."""
    from placewise.packs import open_pack

    layer = open_pack(world_path)["cities"]
    ids = layer.column("id")
    rows = np.flatnonzero(layer.column("country") == iso2).tolist()
    rows = np.array(sorted(rows, key=lambda r: int(ids[r].split(":")[1])), dtype=np.int64)
    every = _table_names(layer, rows)
    plain = [layer.column(f) for f in ("name", "asciiname", "aliases", "former_names")]
    keys = []
    for r, (more, *_) in zip(rows.tolist(), every, strict=True):
        texts = [t for c in plain for t in c[r].split("|")] + more
        keys.append({k for t in texts if (k := key(t))})
    return Towns(
        ids=[ids[r] for r in rows],
        name=[layer.column("name")[r] for r in rows],
        lat=np.asarray(layer.lat)[rows],
        lon=np.asarray(layer.lon)[rows],
        kind=[layer.column("feature_code")[r] for r in rows],
        population=np.asarray(layer.column("population"))[rows].astype(np.int64),
        keys=keys,
        shown=[shown for _, shown, _ in every],
        english=[english for *_, english in every],
    )


def _table_names(layer, rows):
    """Per row, its names in every language, the one an answer shows where the place is (the first display
    name along its region's languages, else the stored one) and the English one (docs/pack-format.md, "Names
    tables"; docs/naming.md, "Resolution order")."""
    core, base = layer._core, f"{layer.name}/names"
    stored = layer.column("name")
    if core.pack.array(f"{base}/start") is None:
        return [([], stored[r], "") for r in rows.tolist()]
    columns = ("start", "text", "tag", "kind", "region")
    start, text, tag, kind, region = (core.array(f"{base}/{c}") for c in columns)
    blob = core.pack.section(f"{base}/strings")
    meta = json.loads(core.pack.manifest)["names"]
    out = []
    for r in rows.tolist():
        a, b = int(start[r]), int(start[r + 1])
        texts = [blob[at : blob.index(b"\0", at)].decode("utf-8") for at in text[a:b].tolist()]
        display = {}
        for e, words in zip(range(a, b), texts, strict=True):
            first = e == a or tag[e] != tag[e - 1]
            if first and meta["kinds"][kind[e]] in DISPLAY:
                display[meta["tags"][tag[e]]] = words
        languages = _policy(meta, meta["regions"][region[r]])
        shown = next((n for t in languages if (n := resolve(display, t))), stored[r])
        out.append((texts, shown, display.get("en", "")))
    return out


def resolve(display, tag):
    """The display name an answer takes for a requested tag: its own, then a more specific tag's (`es`
    finds `es-CL`, where Chile's Pucón is "Buscarlo"), then a less specific one's; or None."""
    nearer = (t for t in display if t.startswith(tag + "-"))
    wider = (t for t in display if tag.startswith(t + "-"))
    return next((display[t] for t in (tag, *nearer, *wider) if t in display), None)


def _policy(meta, region):
    return meta["policy"].get(region) or meta["policy"].get(region.split("-")[0], ())
