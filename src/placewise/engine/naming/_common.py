"""What the per-country naming rules share in Python: their Place makers, and turning the compiled
engine's layer rows into Places (crates/placewise-engine, naming/common.rs has the rules)."""

import numpy as np

from placewise.constants import naming as const
from placewise.model import Place, PlaceKind, Point

from .._layers import codes, source_of


def places_for(layers, key, rows, kind=None):
    """Object array of the Places for layer rows (None where -1), each made once; `kind`
    re-kinds them (a census place as a sublocality)."""
    rows = np.asarray(rows, dtype=np.int64)
    out = np.full(len(rows), None, dtype=object)
    if not len(rows):
        return out
    unique, inverse = np.unique(rows, return_inverse=True)
    made = np.full(len(unique), None, dtype=object)
    for j, r in enumerate(unique.tolist()):
        if r >= 0:
            p = layers.place(key, r)
            made[j] = p if kind is None or p.kind == kind else rekind(layers, key, r, kind)
    out[:] = made[inverse.ravel()]
    return out


def rekind(layers, key, row, kind):
    """The layer row's Place with another kind, made once."""
    cache = layers.cache(f"{key}#{kind.value}")
    if row not in cache:
        p = layers.place(key, row)
        cache[row] = Place(p.id, p.name, kind, point=p.point, bbox=p.bbox, codes=p.codes, source=p.source)
    return cache[row]


def sort_regions(layers, items):
    """Regions (key, row) smallest first (a stable sort: on a tie, the order found)."""
    return sorted(items, key=lambda kr: region_area(layers, *kr))


def region_area(layers, key, row):
    """A region's area (km2): the layer's area_km2 column if it has one, else its outlines',
    computed once."""
    cache = layers.cache(f"{key}#area")
    if row not in cache:
        layer = layers.layer(key)
        value = layer.value("area_km2", row) if "area_km2" in layer.fields else None
        cache[row] = value if value is not None else sum(o.area_km2 for o in layer.feature(row).outlines)
    return cache[row]


def region_maker(type_of):
    """A Place maker for a region layer; `type_of(get)` gives Place.type ("metro", "combined",
    "curated" ...; constants.naming.REGION_TYPES)."""

    def make(get, layer, i):
        return Place(
            get("id"), get("name") or get("id"), PlaceKind.REGION, bbox=layer.bbox(i),
            codes=codes(get, "kind", "type", "country"), source=source_of(layer), type=type_of(get) or None,
        )  # fmt: skip

    return make


def region_place(get, layer, i):
    """A curated region's Place (the `regions` layer of a country pack): type "curated"."""
    return CURATED_REGION(get, layer, i)


def area_maker(kind, *fields, point=("intpt_lat", "intpt_lon"), name="name", type_of=None):
    """A Place maker for a polygon layer: `kind`, its `name` field (falling back to the id), the
    given code fields, the internal point if the layer has one and, with `type_of(get)`,
    Place.type (an admin2's "county", "census division" ...)."""

    def make(get, layer, i):
        at = None
        if point[0] in layer.fields:
            lat, lon = layer.value(point[0], i), layer.value(point[1], i)
            at = Point(lat, lon) if lat is not None and lon is not None else None
        found = codes(get, *fields)
        return Place(get("id"), get(name) or get("id"), kind, point=at, bbox=layer.bbox(i), codes=found,
                     source=source_of(layer), type=type_of(get) or None if type_of else None)  # fmt: skip

    return make


CURATED_REGION = region_maker(lambda get: const.REGION_CURATED)
