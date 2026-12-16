"""Admin 2 from any pack's `admin2` layer (#25 worldwide, #24 the China family; packbuild
admin2.packs and china).

The layer may hold several countries, each row with its `country` (ISO 3166-1 alpha-2). The rule
runs in the compiled engine (crates/placewise-engine, naming/admin2.rs): a point gets the unit
containing it (on the coast, the nearest within SHORE_KM) whose country is the one the world pack
places it in on de facto ground, outside disputed areas, wherever no country pack's own rules gave
it an admin 2. The worldview doesn't change which unit that is. This registers the layers; their
Places are the engine's (results/makers.rs): kind admin2, codes `country`, Place.type the row's
`type` where it has one ("district", "rural township"), and Place.source the row's `source` where
the layer has several.
"""

from placewise.constants import naming as const


def register(packs, layers):
    """Register every pack's `admin2` layer; returns their keys."""
    return [layers.add(p, const.ADMIN2_LAYER) for p in packs if const.ADMIN2_LAYER in p]
