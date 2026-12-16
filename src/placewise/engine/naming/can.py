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


class Can:
    """The can pack's layers, registered; the rules run in the compiled engine (crates/placewise-
    engine, naming/can.rs), which makes their Places too (results/makers.rs)."""

    country = "CA"

    @staticmethod
    def accepts(pack):
        return const.CAN_LAYERS["subdivision"] in pack

    def __init__(self, pack, layers):
        names = const.CAN_LAYERS
        for name in (names["subdivision"], names["division"], names["postal"], names["metro"], const.REGIONS,
                     names["named"]):  # fmt: skip
            if name in pack:
                layers.add(pack, name)
