"""Water: the sea or lake a point is on, and the sea, lake or river beside it, found by the
compiled engine (crates/placewise-engine, water.rs; the relation and label are results/); the
Places are made here.

Reads the `marine`, `lakes`, `reservoirs` and `rivers` layers of the first pack that has each (the
world-water pack; constants in placewise.constants.water, docs/water.md). Reservoirs (Global Dam
Watch's, where no named lake covers them) are read exactly like lakes, after them.

- On a lake: inside its outline and at least LAKE_SHORE_MARGIN_KM (per source) from its shore.
  Result.water is the lake, with the distance and bearing to the nearest shore. Country, admin1
  and city stay as on land.
- On the sea: in no country polygon, at least SEA_SHORE_MARGIN_KM from the nearest one, inside a
  marine polygon (else the one whose edge is within MARINE_SNAP_KM). Result.water is the sea, with
  the distance and bearing to the nearest coast (at any distance); the nearest country, which
  `water` held before, moves to `near` (OFFSHORE).
- On or over: ON, unless the lookup gave an altitude at least OVER_HEIGHT_M above the
  water's surface (seas 0 m, lakes and reservoirs their `elevation_m` column), or, where the
  surface isn't known, at least AIRBORNE_M: then OVER. Nothing else depends on the altitude.
- Near, for points on neither: the nearest lake whose shore is within LAKE_NEAR_KM for its size,
  the nearest marine polygon within SEA_NEAR_KM and the nearest river within RIVER_NEAR_KM, each a
  NEAR entry in Result.near, with no bearing (the distance is to the feature's nearest edge).
- Label, on water: "<On|Over> [the] <name>", then the far-offshore reference ("15 km S of
  Toronto") when the point has no country; land labels are left alone.
"""

from placewise.model import Place, PlaceKind


class Water:
    def __init__(self, packs, layers, engine):
        self.layers = layers
        self.keys = engine.water_layers()  # layer name -> key, for the layers some pack has
        for name, key in self.keys.items():
            pack = next(p for p in packs if f"{p.name}/{name}" == key)
            layers.add(pack, name, maker=_place)

    def __bool__(self):
        return bool(self.keys)

    def layer(self, name):
        key = self.keys.get(name)
        return self.layers.layer(key) if key is not None else None


def _place(get, layer, row):
    codes = {k: get(k) for k in ("type", "wikidata") if get(k)}
    aliases = tuple(x for x in get("aliases").split("|") if x)
    return Place(
        get("id"), get("name") or get("id"), PlaceKind.WATER, bbox=layer.bbox(row), codes=codes,
        aliases=aliases, source=layer.sources[0] if layer.sources else None,
    )  # fmt: skip
