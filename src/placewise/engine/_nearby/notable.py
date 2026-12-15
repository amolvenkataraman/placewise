"""Notable places near a point (Result.near), from the world-notable pack's `notable` layer,
answered by the compiled engine (crates/placewise-engine, notable.rs).

Each place reaches as far as its fame allows (constants.notable.NEAR_KM_BY_FAME: the best known
2 km, well known 1 km, the rest 300 m); fame is a percentile within the place's kind
(packbuild.notable). Of the places whose reach covers the point, the MAX_NEAR with the best
score, fame x (1 - distance / reach), are listed nearest first, after the cities and parks.
Airports are left out (Result.airport names the airport). The label never changes.

The layer is split by fame into one point index per reach, so a world-famous place 2 km away is
found however many minor ones stand closer.
"""

import numpy as np

from placewise.constants import notable as const
from placewise.constants.lookup import COMPASS_POINTS
from placewise.geo import compass, initial_bearing
from placewise.model import Nearby, Place, PlaceKind, Point, Relation

from .._layers import codes, source_of

RADIUS = "radius"  # rule name in Result.sources: within the reach its fame gives
_CODES = ("iata", "icao", "ipeds", "aishe", "station_code")
_NONE = np.zeros(0)


class Notable:
    """The `notable` layers of a set of packs. Empty (falsy) when none lists a place."""

    def __init__(self, packs, layers, engine):
        self.layers, self._engine = layers, engine
        for pack in packs:
            layer = pack.layers.get(const.LAYER)
            if layer is not None and layer.kind == "point" and len(layer):
                layers.add(pack, const.LAYER, _place)
        self._any = engine.notable(_NONE, _NONE) is not None

    def __bool__(self):
        return self._any

    def answer(self, lat, lon):
        """Per point: (Nearby, ...) nearest first, and the layer key of the first ("" if none)."""
        lat = np.ascontiguousarray(lat, dtype=np.float64)
        lon = np.ascontiguousarray(lon, dtype=np.float64)
        count, keys, rows, kms = self._engine.notable(lat, lon)
        place, out, at = self.layers.place, [], 0
        rows, kms = rows.tolist(), kms.tolist()
        for i, c in enumerate(count.tolist()):
            near = []
            for j in range(at, at + c):
                p = place(keys[j], rows[j])
                b = float(initial_bearing(lat[i], lon[i], p.point.lat, p.point.lon))
                near.append(Nearby(p, Relation.NEAR, kms[j], b, str(compass(b, COMPASS_POINTS))))
            out.append((tuple(near), keys[at] if c else ""))
            at += c
        return out


def _place(get, layer, row):
    found = {"kind": get("kind")}
    pid = get("id")
    if pid.startswith("wikidata:"):
        found["wikidata"] = pid[len("wikidata:") :]
    found.update(codes(get, *_CODES))
    return Place(
        pid, get("name") or pid, PlaceKind(const.KINDS.get(get("kind"), PlaceKind.LANDMARK.value)),
        point=Point(float(layer.lat[row]), float(layer.lon[row])), codes=found,
        aliases=tuple(a for a in (get("aliases") or "").split("|") if a), source=source_of(layer),
    )  # fmt: skip
