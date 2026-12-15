"""Naming over the country packs: three names per point (docs/naming.md).

`sublocality` (what a local adds), `locality` (the municipality, corrected for how people talk) and
`city` (what you'd tell someone far away), plus admin2, borough, postal and regions, by each
country's rules (usa, can, ind) wherever its pack is loaded. A pack's rules apply only to points
the world pack places in that country, on ground whose data agrees (disputed areas keep the world
answer), so the world-only behaviour is unchanged everywhere else.

The rules run in the compiled engine (crates/placewise-engine, naming/), in two steps around the
GeoNames city score: the boundaries (polygon lookups, and the admin1 correction the score must
see), then the names. They answer layer rows; this package registers the country packs' layers
with their Place makers and turns the rows into Places. `tables()` hands the engine the rules'
constants.
"""

import numpy as np

from placewise.constants import lookup as lookup_const
from placewise.constants import naming as const
from placewise.constants import towns as towns_const
from placewise.constants.countries.ind import subregions
from placewise.model import PlaceKind

from . import _common as common
from .can import Can
from .ind import Ind
from .usa import Usa

RULES = (Usa, Can, Ind)
FIELDS = ("sublocality", "locality", "city", "borough", "admin2", "postal")


def tables():
    """The naming constants the engine reads (placewise.constants.naming and .towns), read when
    the engine is made."""
    aliases = {
        code: [a for a in state.aliases if len(a) == 2 and a.isupper()]
        for code, state in subregions.BY_CODE.items()
    }
    return {
        "shore_km": const.SHORE_KM,
        "sublocality_km": const.SUBLOCALITY_KM,
        "rural_place_km": const.RURAL_PLACE_KM,
        "postal_city_km": const.POSTAL_CITY_KM,
        "metro_city_km": const.METRO_CITY_KM,
        "cgndb_locality_km": const.CGNDB_LOCALITY_KM,
        "ind_neighbourhood_km": const.IND_NEIGHBOURHOOD_KM,
        "cgndb_candidates": const.CGNDB_CANDIDATES,
        "ind_neighbourhood_candidates": const.IND_NEIGHBOURHOOD_CANDIDATES,
        "cgndb_sublocality_km": [(float(s), float(km)) for s, km in const.CGNDB_SUBLOCALITY_KM],
        "city_keep_population": const.CITY_KEEP_POPULATION,
        "city_roll_up_ratio": const.CITY_ROLL_UP_RATIO,
        "cdp_keep_population": const.CDP_KEEP_POPULATION,
        "sublocality_excluded": sorted(const.SUBLOCALITY_EXCLUDED_FEATURE_CODES),
        "city_excluded": sorted(lookup_const.CITY_EXCLUDED_FEATURE_CODES),
        "csd_unorganized": sorted(const.CSD_UNORGANIZED),
        "csd_rural": sorted(const.CSD_RURAL),
        "office_suffixes": list(const.OFFICE_SUFFIXES),
        "cgndb_locality_terms": sorted(const.CGNDB_LOCALITY_TERMS),
        "cgndb_sublocality_terms": sorted(const.CGNDB_SUBLOCALITY_TERMS),
        "nyc_boroughs": dict(const.NYC_BOROUGHS),
        "ind_aliases": {k: v for k, v in aliases.items() if v},
        "towns_pack": towns_const.PACK,
        "towns_layer": towns_const.LAYER,
        "towns_left_out": sorted(towns_const.LEFT_OUT),
    }


class Naming:
    """The country packs' layers, registered with their Place makers."""

    def __init__(self, packs, layers):
        self.layers = layers
        self.rules = {}
        for cls in RULES:
            pack = next((p for p in packs if cls.accepts(p)), None)
            if pack is not None:
                rule = cls(pack, layers)
                if hasattr(rule, "add_packs"):  # layers a rule reads from optional packs (usa-zip)
                    rule.add_packs(packs)
                self.rules[cls] = rule

    def __bool__(self):
        return bool(self.rules)

    def _place(self, key, row, make):
        if make == "":
            return self.layers.place(key, row)
        if make == "sublocality":
            p = self.layers.place(key, row)
            kind = PlaceKind.SUBLOCALITY
            return p if p.kind == kind else common.rekind(self.layers, key, row, kind)
        if make == "borough":
            return self.rules[Usa].borough(key, row)
        return self.rules[Ind].office(key, row)

    def names(self, raw, n):
        """The engine's picks as {field: object array (n,)} of Places, plus "regions" (tuples,
        smallest first), "sources" (one dict per point the rules answered, else None) and "km"
        ({"city": km} where a rule measured how far a fallback city is, else None)."""
        out = {f: np.full(n, None, dtype=object) for f in (*FIELDS, "regions", "sources", "km")}
        answered = raw["answered"]
        sources = [{} if a else None for a in answered.tolist()]
        made = {}
        for field in FIELDS:
            column = out[field]
            for i, pick in enumerate(raw[field]):
                if pick is None:
                    continue
                key, row, make, rule = pick
                place = made.get(pick[:3])
                if place is None:
                    place = made[pick[:3]] = self._place(key, row, make)
                column[i] = place
                sources[i][field] = f"{key}:{rule}"
        for i, src in enumerate(raw["admin1"]):
            if src is not None:
                sources[i]["admin1"] = src
        for i, items in enumerate(raw["regions"]):
            if items:
                items = common.sort_regions(self.layers, items)
                out["regions"][i] = tuple(self.layers.place(k, r) for k, r in items)
                sources[i]["regions"] = self.layers.source(items[0][0], lookup_const.POLYGON)
        out["sources"][:] = sources
        for i in np.flatnonzero(~np.isnan(raw["city_km"])).tolist():
            out["km"][i] = {"city": float(raw["city_km"][i])}
        return out
