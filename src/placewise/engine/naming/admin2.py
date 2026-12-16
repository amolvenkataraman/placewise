"""Admin 2 from any pack's `admin2` layer (#25 worldwide, #24 the China family; packbuild
admin2.packs and china), and admin 3 from any pack's `admin3` layer (the share-alike packs,
placewise-data#10).

The layer may hold several countries, each row with its `country` (ISO 3166-1 alpha-2). The rule
runs in the compiled engine (crates/placewise-engine, naming/admin2.rs): a point gets the unit
containing it (on the coast, the nearest within SHORE_KM) whose country is the one the world pack
places it in on de facto ground, outside disputed areas, wherever no country pack's own rules gave
it an admin 2. The worldview doesn't change which unit that is. This registers the layers; their
Places are the engine's (results/makers.rs): kind admin2 (admin3), codes `country`, Place.type the
row's `type` where it has one ("district", "rural township"), and Place.source the row's `source`
where the layer has several.

The share-alike packs' `admin3` layers (China's counties, India's tehsils) answer Result.admin3 by
the same rule; their `admin2` layers (India's, for users who opted in) replace a country pack's
admin 2 where one of their units contains the point.
"""

from placewise.constants import naming as const


def register(packs, layers, name=const.ADMIN2_LAYER):
    """Register every pack's `name` layer (admin2, or admin3); returns their keys."""
    return [layers.add(p, name) for p in packs if name in p]
