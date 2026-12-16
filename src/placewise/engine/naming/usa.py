"""United States naming over the Census Bureau pack (counties, places, ZCTAs, CBSAs, CSAs).

- admin1: the county's state ("usa/counties:state").
- locality: the census place containing the point; inside a metro area, the ZIP Code's postal
  city (the ZCTA's `postal_place`, within POSTAL_CITY_KM) corrects how people talk:
  - a census-designated place (CDP) takes its postal city when that is an incorporated place
    (Paradise -> Las Vegas), unless the CDP's own name extends it (East Los Angeles stays, under
    Los Angeles); a CDP of fewer than CDP_KEEP_POPULATION people also takes a postal city that is
    another CDP. The CDP is then the sublocality.
  - unincorporated land (no place) takes its postal city (SFO -> San Francisco).
  Incorporated places are always themselves.
- city: the locality; for a CDP that keeps its name, its incorporated postal city (East Los
  Angeles -> Los Angeles). No locality: the metro's largest principal city in the state (OMB list
  2) within METRO_CITY_KM, else the GeoNames score.
- sublocality: the nearest GeoNames place within SUBLOCALITY_KM inside the same census place.
- borough (New York City's five counties), admin2 (county), postal (ZCTA, from the optional usa-zip
  pack; without it, none), regions (the pack's curated `regions` and the CBSA and CSA, smallest
  first).

The postal city is the ZCTA's `postal_place`: from the ZCTAs when usa-zip is open, else from the
usa pack's `postal_cities` (the same areas, kept only where a postal city can name a locality:
packbuild.us_zip), so the locality is the same either way.
"""

from placewise.constants import naming as const


class Usa:
    """The usa pack's layers, registered; the rules run in the compiled engine (crates/placewise-
    engine, naming/usa.rs), which makes their Places too (results/makers.rs: counties as admin2
    typed by their LSAD, places as localities, ZIP Code areas, the curated regions, CBSAs and CSAs;
    a New York City county as its borough)."""

    country = "US"

    @staticmethod
    def accepts(pack):
        return const.USA_LAYERS["county"] in pack and const.USA_LAYERS["place"] in pack

    def __init__(self, pack, layers):
        names = const.USA_LAYERS
        self.layers = layers
        self.county = layers.add(pack, names["county"])
        self.place = layers.add(pack, names["place"])
        self.postal = None
        if names["postal"] in pack:  # packs built before the ZIP Code areas moved to usa-zip
            self.postal = layers.add(pack, names["postal"])
        for name in (names["postal_cities"], const.REGIONS, names["cbsa"], names["csa"]):
            if name in pack:
                layers.add(pack, name)

    def add_packs(self, packs):
        """The ZIP Code areas from the usa-zip pack, when it is open and the usa pack lacks them."""
        zips = next((p for p in packs if const.USA_LAYERS["postal"] in p), None)
        if self.postal is None and zips is not None:
            self.postal = self.layers.add(zips, const.USA_LAYERS["postal"])
