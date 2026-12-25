"""What `packbuild.borders` may move, and the borders it leaves alone.

HELD_PAIRS and HELD_PLACES are not decisions about the ground: they keep today's answer until the
maintainer decides (placewise-data's decision register, the record on land borders)."""

from placewise.constants.countries.countries import BY_ALPHA3

KM = 1 / 111.32  # a kilometre in degrees of latitude; in longitude it is less on the ground, so
#                  every distance below is an upper bound away from the equator
GRID = 1e-7  # the packs' coordinates

SIMPLIFY_KM = 0.05  # official extents, before anything else: their vertices end up in the pack
AGREE_KM = 0.5  # two countries' own lines further apart than this don't agree: nothing moves there
REACH_KM = 20.0  # how far from Natural Earth's line a strip may reach when both sides have a line
ONE_SIDED_KM = 5.0  # and when one side alone has one: past it, something else is going on
DISPUTED_KM = 5.0  # around each of Natural Earth's disputed areas nothing moves
TOWN_KM = 3.0  # around a town GeoNames gives to the country that would lose it, nothing moves
SEAM_KM = 0.06  # gaps between a country's units narrower than twice this are drawing noise
MIN_AREA = 1e-7  # square degrees (about 1,000 m2): smaller strips are vertices for nobody
CRUMB = 1e-5  # square degrees (about 0.1 km2): no smaller exclave is made by a move,
#               except where the ground beside it is held or undecided

# ISO alpha-2 of the countries no line is taken from, whatever file or pack holds one, and why. Their
# neighbours' own lines still speak, one-sided. COD-AB's are by the origin its page on
# data.humdata.org states (read 2026-12-25), which its licence label (CC BY-IGO) doesn't show.
# To leave a country out, add it here and build again: nothing else lists it.
GAUL = "from FAO GAUL as it was before 2024, whose terms were non-commercial"
HUMANITARIAN = "its page says for humanitarian use only"
NO_LINE = {
    "AZ": GAUL,
    "BY": GAUL,
    "CF": HUMANITARIAN,
    "CG": GAUL,
    "CM": "its vertices are OpenStreetMap's (ODbL)",
    "HK": "the units shipped are Natural Earth's own",
    "HU": "from OpenStreetMap (ODbL)",
    "IN": "the units shipped are made of post office areas",
    "KZ": "from OpenStreetMap (ODbL)",
    "MO": "the units shipped are Natural Earth's own",
    "MY": "acquired from GADM (no commercial use, no redistribution)",
    "MZ": HUMANITARIAN,
    "OM": "its terms of reuse are not confirmed",
    "TG": GAUL,
    "TR": HUMANITARIAN,
    "TW": "no neighbour by land",
}
# ISO alpha-3 of the countries whose extent is COD-AB's own file for the country, as its source drew
# it, but for those of NO_LINE. The global file the admin2 packs use has its edges matched to FAO
# GAUL's admin 0, which lies kilometres off in places (Balanbale, A Lưới, Mbamba Bay), so there two
# neighbours always "agree".
_ORIGIN = (
    "AFG", "AGO", "ARM", "BDI", "BFA", "BGD", "BGR", "BHR", "BLR", "BOL", "BTN", "CAF",
    "CHL", "CIV", "CMR", "COD", "COG", "COL", "COM", "CRI", "DOM", "ECU", "ERI", "ETH",
    "GAB", "GIN", "GMB", "GTM", "HND", "HTI", "IDN", "IRQ", "JAM", "KEN", "KGZ", "KHM",
    "KWT", "LAO", "LBN", "LBR", "LBY", "LKA", "MAR", "MDA", "MDG", "MDV", "MEX", "MLI",
    "MMR", "MNG", "MOZ", "MRT", "MWI", "MYS", "NAM", "NER", "NGA", "NPL", "OMN", "PAK",
    "PAN", "PER", "PHL", "PNG", "POL", "PRK", "PRY", "PSE", "QAT", "ROU", "SAU", "SDN",
    "SEN", "SLE", "SOM", "SSD", "SVK", "SWZ", "SYR", "TCD", "THA", "TLS", "TUN", "TUR",
    "UGA", "UKR", "VEN", "VNM", "VUT", "YEM", "ZAF", "ZMB", "ZWE",
)  # fmt: skip
ORIGIN_LINES = tuple(c for c in _ORIGIN if BY_ALPHA3[c].alpha2 not in NO_LINE)

WAR = "the line of control moves with a war"
UNSETTLED = "the two governments don't agree on the line, or have not marked it on the ground"
RECENT = "settled lately: the published files predate the agreement"
NO_SOURCE = "no accepted source draws this border"

# ISO alpha-2 pairs (a Natural Earth unit without a code by its id) whose whole border stays
HELD_PAIRS = {
    ("RU", "UA"): WAR,
    ("AF", "PK"): "Afghanistan does not recognise the Durand Line",
    ("AM", "AZ"): UNSETTLED,
    ("AZ", "GE"): "undelimited in part (David Gareja)",
    ("BT", "CN"): UNSETTLED,
    ("CN", "HK"): NO_SOURCE,
    ("CN", "MO"): NO_SOURCE,
    ("CN", "IN"): UNSETTLED,
    ("DZ", "EH"): "Western Sahara",
    ("DZ", "MA"): UNSETTLED,
    ("EH", "MA"): "Western Sahara",
    ("EH", "MR"): "Western Sahara",
    ("ER", "ET"): "the commission's line of 2002 (Badme) is not marked on the ground",
    ("ET", "SO"): "a provisional line since 1950",
    ("HR", "RS"): "the Danube border is not agreed",
    ("KG", "TJ"): RECENT,
    ("KH", "TH"): "the line around Preah Vihear and the Emerald Triangle is fought over",
    ("AE", "SA"): "the treaty of 1974 is disputed",
    ("SD", "SS"): "not demarcated (Abyei, Kafia Kingi, Heglig)",
    ("SS", "UG"): UNSETTLED,
}
# every border of these: their extent itself is the question
HELD_COUNTRIES = {"IL": "Israel's lines", "PS": "Israel's lines", "XK": "Kosovo's status"}

# (south, west, north, east): places Natural Earth's disputed areas leave out
HELD_PLACES = {
    "Sir Creek (India, Pakistan)": (23.4, 68.0, 24.0, 68.8),
    "Susta (India, Nepal)": (27.2, 83.7, 27.6, 84.15),
    "Al-Fashaga (Ethiopia, Sudan)": (13.2, 35.6, 14.5, 36.8),
    "Koalou (Benin, Burkina Faso)": (10.9, 0.7, 11.5, 1.5),
    "Lake Malawi (Malawi, Tanzania)": (-11.8, 33.93, -9.45, 35.0),
    "Mont Blanc's summit (France, Italy)": (45.80, 6.80, 45.88, 6.95),
    # not contested: the US outline is drawn at 1:500,000 and Canada's stops at the shore, so
    # neither says where in the river the line runs
    "Horseshoe Falls (Canada, United States)": (43.074, -79.081, 43.082, -79.0725),
}


def held_pair(a, b):
    """Why the border between countries `a` and `b` (alpha-2, or a Natural Earth id) stays, or ""."""
    if ":" in a or ":" in b:
        return "a unit without an ISO code"
    for c in (a, b):
        if c in HELD_COUNTRIES:
            return HELD_COUNTRIES[c]
    return HELD_PAIRS.get(tuple(sorted((a, b))), "")
