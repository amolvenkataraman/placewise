"""World postcodes: Result.postal outside the country packs, from the world-postal pack's `postal`
points (constants.postal; packbuild.sources.geonames_postal), answered by the compiled engine
(crates/placewise-engine, postal.rs).

A point gets the code of the nearest postcode point of its own country (the one the worldview
reports) within that country's reach (`reach_km`, sized from how densely the country's points
lie); in a country with a single code, that code wherever the point is. The codes are points, not
areas, so the answer is always NEAR (rule "nearest"), at the distance to the code's point. Points
whose country pack already gave a postal area keep it, and disputed ground gets none, as country
packs' names don't apply there either.
"""

import numpy as np

from placewise.constants import postal as const
from placewise.model import Place, PlaceKind, Point

from .._layers import codes, source_of


class WorldPostal:
    """The `postal` point layer of the first pack that has one. Falsy when none has."""

    def __init__(self, packs, layers, engine):
        self.layers, self._engine = layers, engine
        self.key = engine.postal_layer()
        if self.key is not None:
            pack = next(p for p in packs if f"{p.name}/{const.LAYER}" == self.key)
            layers.add(pack, const.LAYER, _place)

    def __bool__(self):
        return self.key is not None

    @property
    def source(self):
        return self.layers.source(self.key, const.NEAREST)

    def answer(self, lat, lon, iso2, todo):
        """(row, km) per point: the postcode row answering it and the distance to its point (-1 and
        inf where none, and wherever `todo` is false)."""
        return self._engine.postal(
            np.ascontiguousarray(lat, dtype=np.float64), np.ascontiguousarray(lon, dtype=np.float64),
            [c or "" for c in np.asarray(iso2).tolist()], np.ascontiguousarray(todo, dtype=bool),
        )  # fmt: skip


def _place(get, layer, row):
    return Place(
        get("id"), get("name") or get("id"), PlaceKind.POSTAL_CODE,
        point=Point(float(layer.lat[row]), float(layer.lon[row])),
        codes=codes(get, "place", "country"), source=source_of(layer),
    )  # fmt: skip
