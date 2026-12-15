"""Town and city outlines where no country pack names places: the optional world-towns pack.

Its `towns` layer holds GHS-SMOD urban centres and towns (packbuild.towns), each named after a
GeoNames place of the world pack's `cities` (its `geonames` column). A point inside one, in the
outline's own country (as the worldview reports it) and outside the countries whose packs name
places (constants.towns.LEFT_OUT, and any point a country pack's rules answered), is named from it:

- locality: the city score's place (crates/placewise-engine, cities.rs) when that place lies in the same
  outline (a suburb's own name: Puteaux in Paris' outline), else the outline's place;
- city: the outline's place, unless the locality is a place in its own right that doesn't roll up
  into it (naming.rules.rolls_up: 100,000+ people, or not ten times smaller: Yokohama stays
  Yokohama inside Tokyo's outline).

A field the outline names has the source "world-towns/towns:polygon" (Result.matches: within);
the others keep the city score's. Points outside every outline keep the city score's answer.
"""

from placewise.constants import lookup as const
from placewise.constants import towns as towns_const


class Towns:
    """The world-towns layer of a set of packs, registered for its Places; the compiled engine
    answers which outline each point is in (crates/placewise-engine, naming/towns.rs). Falsy
    when no pack has it."""

    def __init__(self, packs, layers, admin, has_cities):
        self.layers = layers
        self.key = None
        pack = next((p for p in packs if towns_const.LAYER in p.layers and p.name == towns_const.PACK), None)
        if pack is None or not has_cities or admin.worldviews is None:
            return
        layer = pack.layers[towns_const.LAYER]
        if layer.kind != "polygon" or not len(layer):
            return
        self.key = layers.add(pack, towns_const.LAYER)

    def __bool__(self):
        return self.key is not None

    @property
    def source(self):
        return self.layers.source(self.key, const.POLYGON)
