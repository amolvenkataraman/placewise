"""Admin 2 from any pack's `admin2` layer (#25 worldwide, #24 the China family; packbuild
admin2.packs and china).

The layer may hold several countries, each row with its `country` (ISO 3166-1 alpha-2). The rule
runs in the compiled engine (crates/placewise-engine, naming/admin2.rs): a point gets the unit
containing it (on the coast, the nearest within SHORE_KM) whose country is the one the world pack
places it in on de facto ground, outside disputed areas, wherever no country pack's own rules gave
it an admin 2. The worldview doesn't change which unit that is. This registers the layers with
their Place maker: kind admin2, codes `country`, Place.type the row's `type` where it has one
("district", "rural township"), and Place.source the row's `source` where the layer has several.

The share-alike packs' `admin3` layers (China's counties, India's tehsils) answer Result.admin3 by
the same rule; their `admin2` layers (India's, for users who opted in) replace a country pack's
admin 2 where one of their units contains the point.
"""

import dataclasses

from placewise.constants import naming as const
from placewise.model import PlaceKind

from . import _common as common

_AREAS = {
    kind: common.area_maker(kind, "country", type_of=lambda get: get("type"))
    for kind in (PlaceKind.ADMIN2, PlaceKind.ADMIN3)
}


def maker(kind):
    """The Place maker of an admin `kind` layer: its source the row's own where the layer holds
    several (a `source` column)."""
    area = _AREAS[kind]

    def make(get, layer, i):
        place = area(get, layer, i)
        own = get("source") if "source" in layer.fields else None
        return dataclasses.replace(place, source=own) if own else place

    return make


make = maker(PlaceKind.ADMIN2)


def register(packs, layers, name=const.ADMIN2_LAYER, kind=PlaceKind.ADMIN2):
    """Register every pack's `name` layer (admin2, or admin3 with kind ADMIN3); returns their keys."""
    made = make if kind == PlaceKind.ADMIN2 else maker(kind)
    return [layers.add(p, name, made) for p in packs if name in p]
