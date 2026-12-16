"""Notable places near a point (Result.near), from the world-notable pack's `notable` layer,
answered by the compiled engine (crates/placewise-engine, notable.rs), which makes their
Places too (results/makers.rs).

Each place reaches as far as its fame allows (constants.notable.NEAR_KM_BY_FAME: the best known
2 km, well known 1 km, the rest 300 m); fame is a percentile within the place's kind
(packbuild.notable). Of the places whose reach covers the point, the MAX_NEAR with the best
score, fame x (1 - distance / reach), are listed nearest first, after the cities and parks,
leaving out a place of the same name as a park the point is in or a city or park near it.
Airports are left out (Result.airport names the airport). The label never changes.

The layer is split by fame into one point index per reach, so a world-famous place 2 km away is
found however many minor ones stand closer.
"""

from placewise.constants import notable as const


class Notable:
    """The `notable` layers of a set of packs. Empty (falsy) when none lists a place."""

    def __init__(self, packs, layers, engine):
        for pack in packs:
            layer = pack.layers.get(const.LAYER)
            if layer is not None and layer.kind == "point" and len(layer):
                layers.add(pack, const.LAYER)
        self._any = engine.has_notable()

    def __bool__(self):
        return self._any
