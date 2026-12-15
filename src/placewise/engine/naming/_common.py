"""What the per-country naming rules share in Python: their Place makers (crates/placewise-engine,
naming/common.rs has the rules)."""

from placewise.constants import naming as const
from placewise.model import Place, PlaceKind, Point

from .._layers import codes, source_of


def rekind(layers, key, row, kind):
    """The layer row's Place with another kind, made once."""
    cache = layers.cache(f"{key}#{kind.value}")
    if row not in cache:
        p = layers.place(key, row)
        cache[row] = Place(p.id, p.name, kind, point=p.point, bbox=p.bbox, codes=p.codes, source=p.source)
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
