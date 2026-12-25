"""What `packbuild.borders` may move, and the borders it leaves alone.

HELD_PAIRS and HELD_PLACES are not decisions about the ground: they keep today's answer until the
maintainer decides (placewise-data's decision register, the record on land borders)."""

from placewise.constants.countries.countries import BY_ALPHA3

from ..admin2 import candidates

KM = 1 / 111.32  # a kilometre in degrees of latitude; in longitude it is less on the ground, so
#                  every distance below is an upper bound away from the equator
GRID = 1e-7  # the packs' coordinates

SIMPLIFY_KM = 0.05  # official extents, before anything else: their vertices end up in the pack
AGREE_KM = 0.5  # two countries' own lines further apart than this don't agree: nothing moves there
REACH_KM = 20.0  # how far from Natural Earth's line a strip may reach when both sides have a line
ONE_SIDED_KM = 5.0  # and when the only line is the one that gains by it: past that, something else is
#                     going on. A line that leaves ground to the neighbour is believed: Uzbekistan's
#                     leaves Zhetisay to Kazakhstan, which Natural Earth has 20 km inside Uzbekistan
DISPUTED_KM = 5.0  # around each of Natural Earth's disputed areas nothing moves
LAKE_KM = 1.0  # a lone line that leaves a lake out may only stop at its shore: this far around, nothing moves
TOWN_KM = 3.0  # around a town GeoNames gives to the country that would lose it, nothing moves
SEAM_KM = 0.06  # gaps between a country's units narrower than twice this are drawing noise
MIN_AREA = 1e-7  # square degrees (about 1,000 m2): smaller strips are vertices for nobody
CRUMB = 1e-5  # square degrees (about 0.1 km2): no smaller exclave is made by a move,
#               except where the ground beside it is held or undecided

# ISO alpha-2 of the countries no line is taken from, whatever file or pack holds one, and why. Their
# neighbours' own lines still speak, one-sided
NO_LINE = {
    "EG": "the units shipped may be UN SALB's (packbuild/municipal_records/EGY.json)",
    "HK": "the units shipped are Natural Earth's own",
    "IN": "the units shipped are made of post office areas",
    "MO": "the units shipped are Natural Earth's own",
    "RO": "the licence of the file is to be confirmed (packbuild/municipal_records/ROU.json)",
    "TW": "no neighbour by land",
}

# ISO alpha-3 of the countries COD-AB's original files (Source Cooperative) are read for. One that
# packbuild.admin2.candidates refuses or holds for its origin gives no line, and nor do these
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
ORIGIN_OPEN = {
    "IDN": "part of its lines are OpenStreetMap's too, and which copied the other isn't shown",
}


def refused(iso3):
    """Why COD-AB's file of a country gives no line, or ""."""
    held = candidates.COD_REFUSED.get(iso3) or candidates.COD_HELD.get(iso3) or ORIGIN_OPEN.get(iso3)
    return held or NO_LINE.get(BY_ALPHA3[iso3].alpha2, "")


ORIGIN_LINES = tuple(c for c in _ORIGIN if not refused(c))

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
    # settled by the treaty of 1961, but Nepal's government lists these as open (a panel of 2021 on
    # Humla, pillar 57 in Dolakha); Everest and Kodari are not among them
    "Humla (China, Nepal)": (29.85, 81.15, 30.55, 82.6),
    "Gorkha (China, Nepal)": (28.25, 84.4, 28.85, 85.2),
    "Dolakha (China, Nepal)": (27.88, 86.02, 28.25, 86.45),
    "Kimathanka (China, Nepal)": (27.75, 87.3, 28.0, 87.6),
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
