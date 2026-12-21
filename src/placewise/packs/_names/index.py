"""Read a pack's name index (docs/pack-format-schema2.md, "Name index"): exact, prefix, fuzzy and code
lookups that answer with vectorised `Candidates`, and `resolve` from a candidate to its feature.
The compiled search (placewise._core.NameIndex, crates/placewise-search, index.rs) answers them
from the memory-mapped files, the same lookups forward search ranks.

Every lookup normalises its text the way the writer did (`city_key` for names, `key` for codes),
so passing raw text or an already normalised key gives the same answer.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from placewise.constants import names as nc
from placewise.constants.earth import MEAN_RADIUS_KM
from placewise.geo import normalize_lon
from placewise.model import BBox, Outline

from .._lazy import once

_KM_PER_DEGREE = math.pi * MEAN_RADIUS_KM / 180


@dataclass(frozen=True, slots=True, eq=False)
class Candidates:
    """Matches from one pack's name index, one element per (matched name, feature), best first.

    Arrays, all the same length:
      entry       int64    the matched entry in its NameIndex (NameIndex.key(entry) is its key)
      layer       int16    index into NameIndex.layers
      row         int64    the feature's row in that layer
      kind        uint8    index into placewise.constants.names.PLACE_KINDS (PlaceKind values)
      rank        float32  prior prominence in [0, 1] (population, area, tier, fame), higher first
      name_kind   uint8    index into placewise.constants.names.NAME_KINDS (official, alias ...)
      match_score float32  how well the text matched, in (0, 1]: 1 for exact and code matches
      lat, lon    float64  a point of the feature: the point itself for point layers, a point
                           guaranteed inside it for polygon layers (as Resolved.lat/lon)
      radius_km   float32  the feature's size around that point (as Resolved.radius_km)
    """

    entry: np.ndarray
    layer: np.ndarray
    row: np.ndarray
    kind: np.ndarray
    rank: np.ndarray
    name_kind: np.ndarray
    match_score: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    radius_km: np.ndarray

    def __len__(self):
        return len(self.entry)

    @classmethod
    def empty(cls):
        return cls(
            entry=np.zeros(0, np.int64),
            layer=np.zeros(0, np.int16),
            row=np.zeros(0, np.int64),
            kind=np.zeros(0, np.uint8),
            rank=np.zeros(0, np.float32),
            name_kind=np.zeros(0, np.uint8),
            match_score=np.zeros(0, np.float32),
            lat=np.zeros(0, np.float64),
            lon=np.zeros(0, np.float64),
            radius_km=np.zeros(0, np.float32),
        )

    def take(self, index):
        """The candidates at `index` (an int array or boolean mask), in that order."""
        return Candidates(**{f: getattr(self, f)[index] for f in self.__slots__})


@dataclass(frozen=True, slots=True)
class EntryLanguages:
    """The languages a name index entry is a name in, and the script of its key.

    tags    BCP-47 tags, ascending: every language a source gives the entry's key to its feature
            in; ("und",) for a name no source gives the language of; () for a code
    script  the key's ISO 15924 script ("Latn", "Hani", "Jpan" ...), "" for none: no letters,
            letters of several scripts, or of a script placewise_search::script names no block for
    """

    tags: tuple[str, ...]
    script: str


@dataclass(frozen=True, slots=True)
class Resolved:
    """A candidate's feature, ready to become an Entity.

    `lat`, `lon` is the point itself for point layers and, for polygon layers, a point guaranteed
    to be inside the feature (its label point when that is inside, else one computed at build
    time). `radius_km`: polygon layers, the farthest outline vertex from that point; point layers,
    the layer's radius column (`radius_km`, `radius_m`), else a disc for its population, else a
    default. `bbox`: the feature's box; for points, the point's disc. `outlines` is empty for
    point layers and unless resolve() was asked for them.
    """

    layer: str
    row: int
    id: str
    name: str
    columns: dict
    lat: float
    lon: float
    radius_km: float
    bbox: BBox
    outlines: tuple[Outline, ...] = ()


class NameIndex:
    """One pack's name index (`Pack.names`), read by the compiled search: every file memory-mapped
    on first use."""

    def __init__(self, path, pack, meta=None):
        self.path = Path(path)
        self._pack = pack
        if meta is None:  # schema 2: names/names.json; schema 3 gives it from the manifest
            meta = json.loads((self.path / nc.NAMES_JSON).read_text(encoding="utf-8"))
        if meta.get("format") != nc.NAMES_FORMAT:
            raise ValueError(f"{self.path}: name index format {meta.get('format')} is not supported")
        self.meta = meta
        self.layers = tuple(meta["layers"])  # Candidates.layer indexes this

    def __len__(self):
        """Number of entries (name and code variants) in the index."""
        return int(self.meta["entries"])

    def __repr__(self):
        return f"<NameIndex {self._pack.name}: {len(self)} entries>"

    @once
    def _compiled(self):
        from placewise import _core

        return _core.NameIndex(self._pack._core.pack)

    # --- lookups --------------------------------------------------------------------------------

    def exact(self, text, limit=None) -> Candidates:
        """Entries whose name key equals city_key(text), highest rank first."""
        found = Candidates(**self._compiled.exact(str(text)))
        return found if limit is None else found.take(np.arange(min(len(found), max(int(limit), 0))))

    def prefix(self, text, limit=10) -> Candidates:
        """Up to `limit` features with a name key starting with city_key(text), highest rank first
        (one candidate per feature); match_score = len(query key) / len(matched key)."""
        return Candidates(**self._compiled.prefix(str(text), max(int(limit), 0)))

    def fuzzy(self, text, limit=10) -> Candidates:
        """Up to `limit` features whose name key is near city_key(text) (trigram overlap, then
        Damerau-Levenshtein), best match_score first, then rank; one candidate per feature;
        match_score = 1 - edits / max(len(query key), len(key))."""
        return Candidates(**self._compiled.fuzzy(str(text), max(int(limit), 0)))

    def codes(self, text) -> Candidates:
        """Entries whose code (IATA, ICAO, ISO, postal code, Wikidata QID, park code ...) equals
        key(text), and rows whose id equals text; "wikidata:Q42" also finds the bare QID. Exact
        only, highest rank first, one candidate per feature."""
        return Candidates(**self._compiled.codes(str(text)))

    def key(self, entry) -> str:
        """The normalised key of an entry (what it matched on)."""
        return self._compiled.key(int(entry))

    def languages(self, entry) -> EntryLanguages | None:
        """What an entry is a name in (docs/pack-format.md, "Each entry's languages and script"),
        None when the index records it for no entry (written before it)."""
        found = self._compiled.languages(int(entry))
        return None if found is None else EntryLanguages(tags=tuple(found[0]), script=found[1])

    # --- features -------------------------------------------------------------------------------

    def layer_kind(self, layer) -> str:
        """'point' or 'polygon' for a layer index or name."""
        return self._pack[self._layer_name(layer)].kind

    def resolve(self, layer, row, outlines=False) -> Resolved:
        """The feature at `row` of `layer` (an index into `layers`, or a layer name); its
        outlines only when asked (building them costs time for big polygons)."""
        name = self._layer_name(layer)
        data = self._pack[name]
        row = int(row)
        columns = data.row(row)
        lat, lon, radius = self._compiled.locate(self.layers.index(name), row)
        lat, lon, radius = float(lat), float(lon), float(radius)
        if data.kind == "polygon":
            bbox = data.bbox(row)
            shapes = data.feature(row).outlines if outlines else ()
        else:
            bbox, shapes = _disc_bbox(lat, lon, radius), ()
        return Resolved(
            layer=name,
            row=row,
            id=columns.get("id") or "",
            name=columns.get("name") or "",
            columns=columns,
            lat=lat,
            lon=lon,
            radius_km=radius,
            bbox=bbox,
            outlines=tuple(shapes),
        )

    def _layer_name(self, layer):
        if isinstance(layer, str):
            if layer not in self.layers:
                raise KeyError(f"the name index of {self._pack.name!r} has no layer {layer!r}")
            return layer
        return self.layers[int(layer)]


def _disc_bbox(lat, lon, radius_km):
    """The box around a disc; west > east when it crosses the antimeridian."""
    dlat = radius_km / _KM_PER_DEGREE
    south, north = max(lat - dlat, -90.0), min(lat + dlat, 90.0)
    cos = math.cos(math.radians(lat))
    if north >= 90 or south <= -90 or cos * 180 <= dlat:
        return BBox(south, -180.0, north, 180.0)
    dlon = dlat / cos
    return BBox(south, float(normalize_lon(lon - dlon)), north, float(normalize_lon(lon + dlon)))
