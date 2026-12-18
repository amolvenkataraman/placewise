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
    """The `postal` point layers: world-postal's, or those of the regional postal packs the release
    planner splits it into (jpn-postal, asia-postal ...), each holding whole countries; a point is
    answered from the first holding its country. Falsy when no pack has one."""

    def __init__(self, packs, layers, engine):
        self.keys = engine.postal_layers()
        for key in self.keys:
            pack = next(p for p in packs if f"{p.name}/{const.LAYER}" == key)
            layers.add(pack, const.LAYER)

    def __bool__(self):
        return bool(self.keys)
