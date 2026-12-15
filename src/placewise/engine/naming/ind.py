"""India naming over the India pack (packbuild/README.md, India pack).

The pack's `states` and `districts` are unions of PIN code areas as the India Post directory files
them (ids `iso:IN-KA`, `indiapost:district:IN-KA:bengaluru-urban`); packs before 2026.12 keyed
them, and their `cities` and `neighbourhoods`, to the Local Government Directory (LGD), whose
licence is refused since. A pack built before the states has only `pincodes`, and the rules fall
back to it.

- admin1: the `states` feature's state (its ISO 3166-2:IN code, mapped to the world pack's older
  codes through constants.countries.ind), "ind/states:polygon"; without `states`, the PIN area's
  state, "ind/pincodes:state". Gurugram is in Haryana even where Natural Earth's coarse line says
  Delhi; the city score then prefers Haryana's cities.
- admin2: the `districts` feature (the district with the name in use: Gurugram, Mysuru).
- locality and city: the `cities` feature where the pack has one (LGD packs: an urban local body
  drawn as its PIN areas); elsewhere, and everywhere in packs without it, the world rules'
  GeoNames score.
- sublocality: the nearest `neighbourhoods` point (LGD packs: a post office's name, "Koramangala
  S.O" -> Koramangala) of the point's own city within IND_NEIGHBOURHOOD_KM; else the PIN area's own
  post office without its type suffix ("Whitefield S.O" -> Whitefield), when it isn't the city's
  name.
- postal: the PIN code area; regions: the pack's curated `regions` layer when it has one.

Features flagged `india_view_only` (ground only India's view puts in India: Gilgit-Baltistan, the
part of Kashmir Pakistan administers, Aksai Chin, the Shaksgam valley) answer only when the IN
view decided the country.
"""

from placewise.constants import naming as const
from placewise.model import Place, PlaceKind

from . import _common as common
from . import rules
from ._points import point_maker

NAMES = const.IND_LAYERS


class Ind:
    """The ind pack's layers and how their Places are made; the rules run in the compiled engine
    (crates/placewise-engine, naming/ind.rs)."""

    country = "IN"

    @staticmethod
    def accepts(pack):
        return NAMES["postal"] in pack

    def __init__(self, pack, layers):
        self.layers = layers
        # a PIN area is named by its code; its `name` is its head post office
        maker = common.area_maker(
            PlaceKind.POSTAL_CODE, "district", "state_code", name=const.IND_PINCODE_NAME
        )
        self.pin = layers.add(pack, NAMES["postal"], maker)

        def optional(role, make):
            return layers.add(pack, NAMES[role], make) if NAMES[role] in pack else None

        optional("state", common.area_maker(PlaceKind.ADMIN1, "iso", "lgd"))
        optional(
            "district",
            common.area_maker(PlaceKind.ADMIN2, "state_code", "lgd", type_of=lambda get: const.DISTRICT),
        )
        optional("city", common.area_maker(PlaceKind.LOCALITY, "state_code", "lgd", "type"))
        optional("neighbourhood", point_maker(PlaceKind.SUBLOCALITY))
        if const.REGIONS in pack:
            layers.add(pack, const.REGIONS, common.region_place)

    def office(self, key, row):
        """The neighbourhood a PIN area's post office names, as a sublocality (made once)."""
        cache = self.layers.cache(f"{key}#area")
        if row not in cache:
            postal = self.layers.place(key, row)
            office = self.layers.value(key, "name", row)
            name = rules.office_area_name(office)
            cache[row] = Place(
                f"indiapost:{postal.name}:{office}", name, PlaceKind.SUBLOCALITY, bbox=postal.bbox,
                source=postal.source,
            )  # fmt: skip
        return cache[row]
