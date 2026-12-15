"""Water: the sea or lake a point is on, and the sea, lake or river beside it, found by the
compiled engine (crates/placewise-engine, water.rs); the relation, phrase and Answers are made here.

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
- On or over (`relation`): ON, unless the lookup gave an altitude at least OVER_HEIGHT_M above the
  water's surface (seas 0 m, lakes and reservoirs their `elevation_m` column), or, where the
  surface isn't known, at least AIRBORNE_M: then OVER. Nothing else depends on the altitude.
- Near, for points on neither: the nearest lake whose shore is within LAKE_NEAR_KM for its size,
  the nearest marine polygon within SEA_NEAR_KM and the nearest river within RIVER_NEAR_KM, each a
  NEAR entry in Result.near, with no bearing (the distance is to the feature's nearest edge).
- Label, on water: "<On|Over> [the] <name>", then the far-offshore reference ("15 km S of
  Toronto") when the point has no country; land labels are left alone.
"""

from dataclasses import dataclass, replace

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.constants import water as const
from placewise.constants.overrides import SOURCE_PREFIX
from placewise.geo import compass, initial_bearing
from placewise.model import Nearby, Place, PlaceKind, Relation


@dataclass(frozen=True, slots=True)
class Answer:
    """One point's water: the body it is on (or None), its Result.sources rule, and near entries."""

    on: Nearby | None
    source: str | None
    near: tuple

    def apply(self, fields, label, near, sources, has_country):
        """(label, near) with this answer folded into a Result's fields and sources (in place)."""
        extra = list(self.near)
        if self.on is not None:
            if fields["water"] is not None:  # the nearest country, far offshore
                extra.append(fields["water"])
            fields["water"] = self.on
            sources["water"] = self.source
            place = self.on.place
            text = phrase(self.on.relation, place.name, place.codes.get("type", ""))
            if not has_country and label.startswith(lookup_const.OFFSHORE_LABEL):
                text += label[len(lookup_const.OFFSHORE_LABEL) :]
            label = text
        return label, tuple(sorted((*near, *extra), key=lambda x: x.distance_km))


def relation(altitude_m, surface_m):
    """ON or OVER for a point `altitude_m` above mean sea level (NaN: not given) on water whose
    surface is `surface_m` above it (NaN: unknown)."""
    if altitude_m != altitude_m:
        return Relation.ON
    if surface_m == surface_m:
        return Relation.OVER if altitude_m - surface_m >= const.OVER_HEIGHT_M else Relation.ON
    return Relation.OVER if altitude_m >= const.AIRBORNE_M else Relation.ON


def in_flight(results, altitude):
    """`results` with the water bodies the overrides added (whose surface isn't known) OVER where
    the altitude is AIRBORNE_M or more; the labels don't name them, so they stay."""
    out = list(results)
    for i in np.flatnonzero(altitude >= const.AIRBORNE_M).tolist():
        r = out[i]
        w = r.water
        added = r.sources.get("water", "").startswith(SOURCE_PREFIX)
        if added and w is not None and w.relation == Relation.ON:
            out[i] = replace(r, water=replace(w, relation=Relation.OVER))
    return out


def phrase(relation, name, kind):
    """ "On Lake Tahoe", "On the North Atlantic Ocean", "Over Lake Ontario"."""
    word = const.OVER_WORD if relation == Relation.OVER else const.ON_WORD
    return f"{word} {article(name, kind)}{name}"


def article(name, kind):
    """ "the " where English puts it before the name, else ""."""
    if name.lower().startswith(f"{const.THE} "):
        return ""
    if kind in const.THE_TYPES or name.endswith(const.THE_SUFFIXES) or name.startswith(const.THE_PREFIXES):
        return f"{const.THE} "
    return ""


class Water:
    def __init__(self, packs, layers, engine):
        self.layers, self._engine = layers, engine
        self.keys = engine.water_layers()  # layer name -> key, for the layers some pack has
        for name, key in self.keys.items():
            pack = next(p for p in packs if f"{p.name}/{name}" == key)
            layers.add(pack, name, maker=_place)

    def __bool__(self):
        return bool(self.keys)

    def layer(self, name):
        key = self.keys.get(name)
        return self.layers.layer(key) if key is not None else None

    def answer(self, a, lat, lon):
        """Fill a["wet"]: the water each point is on and beside (the engine's dict: key, row, km,
        at_lat, at_lon, snapped, surface, near)."""
        at = np.asarray(a["water_at"], dtype=np.float64)
        a["wet"] = self._engine.water(
            np.ascontiguousarray(lat, dtype=np.float64), np.ascontiguousarray(lon, dtype=np.float64),
            a["cmode"].tolist(), np.ascontiguousarray(a["water_km"], dtype=np.float64),
            np.ascontiguousarray(at[:, 0]), np.ascontiguousarray(at[:, 1]),
        )  # fmt: skip

    # -- per point, for the Results -----------------------------------------------------------------

    def rows(self, a, lat, lon):
        """An Answer per point (None where there is no water to report)."""
        n = len(lat)
        out = [None] * n
        wet = a["wet"]
        key, row, km = wet["key"], wet["row"].tolist(), wet["km"].tolist()
        at_lat, at_lon = wet["at_lat"], wet["at_lon"]
        altitude = a.get("altitude")  # metres above sea level per point (NaN: not given), or None
        on_pts = np.array([i for i, k in enumerate(key) if k is not None], dtype=np.int64)
        deg, word = np.full(n, np.nan), np.full(n, "", dtype=object)
        aimed = on_pts[np.isfinite(at_lat[on_pts])]
        if len(aimed):
            b = np.atleast_1d(initial_bearing(lat[aimed], lon[aimed], at_lat[aimed], at_lon[aimed]))
            deg[aimed], word[aimed] = b, np.atleast_1d(compass(b, lookup_const.COMPASS_POINTS))
        near = {}
        for nkey, nrow, nkm in wet["near"]:
            for i in np.flatnonzero(nrow >= 0).tolist():
                place = self.layers.place(nkey, int(nrow[i]))
                near.setdefault(i, []).append(Nearby(place, Relation.NEAR, float(nkm[i])))
        surface, snapped = wet["surface"], wet["snapped"]
        for i in on_pts.tolist():
            how = Relation.ON
            if altitude is not None:
                how = relation(float(altitude[i]), float(surface[i]))
            bearing = None if np.isnan(deg[i]) else float(deg[i])
            on = Nearby(self.layers.place(key[i], row[i]), how, km[i], bearing, word[i] or None)
            rule = const.NEAREST if snapped[i] else const.POLYGON
            out[i] = Answer(on, f"{key[i]}:{rule}", tuple(near.pop(i, ())))
        for i, entries in near.items():
            out[i] = Answer(None, None, tuple(entries))
        return out


def _place(get, layer, row):
    codes = {k: get(k) for k in ("type", "wikidata") if get(k)}
    aliases = tuple(x for x in get("aliases").split("|") if x)
    return Place(
        get("id"), get("name") or get("id"), PlaceKind.WATER, bbox=layer.bbox(row), codes=codes,
        aliases=aliases, source=layer.sources[0] if layer.sources else None,
    )  # fmt: skip
