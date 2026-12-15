"""Canada naming over the StatCan pack (census divisions and subdivisions, CMAs, FSAs).

- admin1: the subdivision's province ("can/csd:state").
- locality: the census subdivision (CSD), so amalgamated cities come out whole (Scarborough is in
  Toronto). Rural CSDs (townships, rural municipalities) and unorganised ones (improvement
  districts, unorganised territory) are named by the nearest CGNDB settlement inside them within
  CGNDB_LOCALITY_KM (Lake Louise, Field), else the nearest GeoNames place inside within
  RURAL_PLACE_KM; failing both a rural CSD is named itself and an unorganised one not at all.
- city: the locality if it has CITY_KEEP_POPULATION people or is named in its CMA's name;
  otherwise the CMA's first city (in the same province) when that city is CITY_ROLL_UP_RATIO
  times bigger (Pickering -> Toronto; Fort Erie stays). No locality: the GeoNames score.
- sublocality: a CGNDB neighbourhood or community inside the same CSD, the one whose reach (by
  its map scale) the point is deepest inside (Scarborough, Kanata, Malton, Port Credit); else the
  nearest GeoNames place within SUBLOCALITY_KM inside the same CSD.
- admin2 (census division), postal (forward sortation area), regions (the pack's curated
  `regions` and the CMA or CA, smallest first).
"""

from placewise.constants import naming as const
from placewise.model import PlaceKind

from . import _common as common
from ._points import point_maker


class Can:
    """The can pack's layers and how their Places are made; the rules run in the compiled engine
    (crates/placewise-engine, naming/can.rs)."""

    country = "CA"

    @staticmethod
    def accepts(pack):
        return const.CAN_LAYERS["subdivision"] in pack

    def __init__(self, pack, layers):
        names = const.CAN_LAYERS
        layers.add(pack, names["subdivision"], common.area_maker(PlaceKind.LOCALITY, "csdtype", "province"))
        if names["division"] in pack:
            layers.add(
                pack,
                names["division"],
                common.area_maker(
                    PlaceKind.ADMIN2,
                    "cdtype",
                    "province",
                    type_of=lambda get: const.CD_TYPES.get(get("cdtype"), const.CENSUS_DIVISION),
                ),
            )
        if names["postal"] in pack:
            layers.add(pack, names["postal"], common.area_maker(PlaceKind.POSTAL_CODE, "province"))
        if names["metro"] in pack:
            cma_type = common.region_maker(lambda get: const.CMA_TYPES.get(get("kind")))
            layers.add(pack, names["metro"], cma_type)
        if const.REGIONS in pack:
            layers.add(pack, const.REGIONS, common.region_place)
        if names["named"] in pack:
            layers.add(pack, names["named"], point_maker(PlaceKind.LOCALITY))
