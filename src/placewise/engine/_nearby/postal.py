"""World postcodes: Result.postal outside the country packs, from the world-postal pack's `postal`
points (constants.postal; packbuild.sources.geonames_postal), answered by the compiled engine
(crates/placewise-engine, postal.rs), which makes their Places too
(results/makers.rs).

A point gets the code of the nearest postcode point of its own country (the one the worldview
reports) within that country's reach (`reach_km`, sized from how densely the country's points
lie); in a country with a single code, that code wherever the point is. The codes are points, not
areas, so the answer is always NEAR (rule "nearest"), at the distance to the code's point. Points
whose country pack already gave a postal area keep it, and disputed ground gets none, as country
packs' names don't apply there either.
"""

from placewise.constants import postal as const


class WorldPostal:
    """The `postal` point layer of the first pack that has one. Falsy when none has."""

    def __init__(self, packs, layers, engine):
        self.key = engine.postal_layer()
        if self.key is not None:
            pack = next(p for p in packs if f"{p.name}/{const.LAYER}" == self.key)
            layers.add(pack, const.LAYER)

    def __bool__(self):
        return self.key is not None
