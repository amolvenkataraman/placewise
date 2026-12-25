"""The world pack's `cities` (GeoNames) of one country: position, kind, population and every name in
every language the pack has, for linking units to them."""

from dataclasses import dataclass, field

import numpy as np

from .names import key

# how much of a place a feature code says it is: capitals, seats by level, then plain places
KIND_RANK = {"PPLC": 6, "PPLG": 6, "PPLA": 5, "PPLA2": 4, "PPLA3": 3, "PPLA4": 2, "PPLA5": 2}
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
    for r, more in zip(rows.tolist(), every, strict=True):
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
    )


def _table_names(layer, rows):
    """Per row, its names in every language (docs/pack-format.md, "Names tables")."""
    core, base = layer._core, f"{layer.name}/names"
    if not core.pack.has(f"{base}/start"):
        return [[] for _ in rows]
    start, text = core.array(f"{base}/start"), core.array(f"{base}/text")
    blob = core.pack.section(f"{base}/strings")
    out = []
    for r in rows.tolist():
        ats = text[start[r] : start[r + 1]].tolist()
        out.append([blob[at : blob.index(b"\0", at)].decode("utf-8") for at in ats])
    return out
