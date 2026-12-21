"""Data packs: write them (`write_pack`, `archive`, `write_index`) and read them (`open_pack`).
`PointIndex` is the layers' nearest-neighbour search, for any set of points. `Pack.names` is
the name index (`NameIndex`) forward search reads; `NameData` is what write_pack builds it from.
`once` is the thread-safe cached property the lazy indexes use (and the engine's, over them).

The on-disk format is docs/pack-format-schema2.md (schema 2).
"""

from ._ids import IdTemplate
from ._lazy import once
from ._names.index import Candidates, EntryLanguages, NameIndex, Resolved
from ._names.write import NameData
from ._point_index import PointIndex
from .reader import Layer, Pack, PackFormatError, PackIntegrityError, PointLayer, PolygonLayer, open_pack
from .writer import LayerData, archive, pack_info, write_index, write_pack

__all__ = [
    "Candidates",
    "EntryLanguages",
    "IdTemplate",
    "Layer",
    "LayerData",
    "NameData",
    "NameIndex",
    "Pack",
    "PackFormatError",
    "PackIntegrityError",
    "PointIndex",
    "PointLayer",
    "PolygonLayer",
    "Resolved",
    "archive",
    "once",
    "open_pack",
    "pack_info",
    "write_index",
    "write_pack",
]
