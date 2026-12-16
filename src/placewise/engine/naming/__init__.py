"""Naming over the country packs: three names per point (docs/naming.md).

`sublocality` (what a local adds), `locality` (the municipality, corrected for how people talk) and
`city` (what you'd tell someone far away), plus admin2, borough, postal and regions, by each
country's rules (usa, can, ind) wherever its pack is loaded. A pack's rules apply only to points
the world pack places in that country, on ground whose data agrees (disputed areas keep the world
answer), so the world-only behaviour is unchanged everywhere else. Any pack's `admin2` layer
answers admin2 where no country pack's rules did (admin2.py).

The rules run in the compiled engine (crates/placewise-engine, naming/), in two steps around the
GeoNames city score: the boundaries (polygon lookups, and the admin1 correction the score must
see), then the names; its Results step sorts the regions and writes the sources. They answer
layer rows; this package registers the country packs' layers with their Place makers and makes
the Places of the rows (`Naming.place`). `tables()` hands the engine the rules' constants.
"""

from placewise.constants import lookup as lookup_const
from placewise.constants import naming as const
from placewise.constants import towns as towns_const
from placewise.constants.countries.ind import subregions
from placewise.model import PlaceKind

from . import _common as common
from . import admin2
from .can import Can
from .ind import Ind
from .usa import Usa

RULES = (Usa, Can, Ind)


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
        self.admin2 = admin2.register(packs, layers)
        self.admin3 = admin2.register(packs, layers, const.ADMIN3_LAYER, PlaceKind.ADMIN3)

    def __bool__(self):
        return bool(self.rules) or bool(self.admin2) or bool(self.admin3)

    def place(self, key, row, make):
        """The Place of a layer row as a naming rule makes it (crates/placewise-engine,
        naming::Make): "" the layer's own, "sublocality" re-kinded, "borough" a New York City
        county as its borough, "office" a PIN area's post office as the neighbourhood it names."""
        if make == "":
            return self.layers.place(key, row)
        if make == "sublocality":
            p = self.layers.place(key, row)
            kind = PlaceKind.SUBLOCALITY
            return p if p.kind == kind else common.rekind(self.layers, key, row, kind)
        if make == "borough":
            return self.rules[Usa].borough(key, row)
        return self.rules[Ind].office(key, row)
