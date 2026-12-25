"""What placewise answers in a country, for placewise-data's README map (coverage/map.svg).

One level per country, from a coverage report's de facto population shares and feature counts
(packbuild.coverage.report), on seven steps; the first rule that holds wins:

- 0 **No data**: the report has no number for it (no population cell falls in it, or Natural
  Earth's unit is folded into another), or admin 1 answers for under THRESHOLD of its people;
- 4 **Accurate**: a city answers for THRESHOLD, and every point answers from official boundaries,
  the state or province (OFFICIAL_ADMIN1) and the city (CITY_OUTLINES), or official states and
  official municipalities each answer for THRESHOLD of the people (STATE_SHARE, TOWN_SHARE), with
  fewer than SOME of the EXTRAS; 5 **Some extras** with SOME or more, 6 **Most extras** with MOST or more;
- 3 **Mostly accurate**: the country's admin 2 units are municipalities (MUNICIPAL: the city, town
  or village a person would name, which a nearest-point geocoder gets wrong near their edges), or a
  pack marks its municipalities, and they answer for MOSTLY of its people;
- 1 **Region only**: a city (`locality:*`) answers for under THRESHOLD of its people;
- 2 **Approximate**: a city answers, but with the known limits placewise's README lists: the city
  is the nearest GeoNames point rather than a municipal boundary, state lines are Natural Earth's
  1:10m outlines, or (India) states and districts are unions of PIN-code areas.

The EXTRAS count only data a country has beyond the world packs; WORLDWIDE names what nearly every
country has from them (lakes and rivers, landmarks, airports, postcode points, time zones). Metro areas
a model drew (GHS-FUA) are worldwide too: only a country's own list of them is an extra. Below the
greens a country's extras show as stripes (Grade.hatch).

Not city boundaries: outlines drawn from other data (`method` "derived"), and world-towns' built-up
outlines (GHS-SMOD, where buildings are, not a city's legal limit). Not official states: India's,
unions of PIN-code areas missing the districts created since India Post's directory.

Stdlib only: placewise-data's CI imports it.
"""

from dataclasses import dataclass

THRESHOLD = 0.9  # of the country's people
LEVELS = (0, 1, 2, 3, 4, 5, 6)
LABELS = {
    0: "No data",
    1: "Region only",
    2: "Approximate",
    3: "Mostly accurate",
    4: "Accurate",
    5: "Some extras",
    6: "Most extras",
}
MEANINGS = {
    0: "not measured, or nothing below the country",
    1: "country and state or province; no city for most people",
    2: "a city, but with known limits: the nearest point, Natural Earth state lines",
    3: "the city, town or village from municipal boundaries for 70% or more of people",
    4: "official state and city boundaries: every point answers accurately",
    5: "accurate, with 2 or 3 of the 6 extras",
    6: "accurate, with 4 or more of the 6 extras",
}
MOSTLY = 0.7  # of the country's people, for "Mostly accurate"
# countries whose admin 2 units are municipalities (the city, town or village a person would name):
# {code: (pack layer, the units)}, from each source's record in placewise-data
# research/admin2-sources.md. Départements, Kreise, provinces and the like are not.
MUNICIPAL = {
    "BR": ("bra/admin2", "municípios (IBGE via COD-AB)"),
    "MX": ("mex/admin2", "municipios (INEGI via COD-AB)"),
    "JP": ("jpn/admin2", "shi, machi, mura and Tokyo's special wards (MLIT N03)"),
    "CO": ("col/admin2", "municipios (DANE via COD-AB)"),
    "AU": ("aus/admin2", "local government areas (ABS)"),
    "TW": ("twn/admin2", "townships, cities and districts (NLSC)"),
    "KR": ("asia/admin2", "si, gun and gu (COD-AB)"),
    # placewise-data#14: COD-AB's admin 2 in the regional packs is the municipality
    "NL": ("western-europe/admin2", "gemeenten (COD-AB)"),
    "LU": ("western-europe/admin2", "communes (COD-AB)"),
    "NO": ("northern-europe/admin2", "kommuner (COD-AB)"),
    "SE": ("northern-europe/admin2", "kommuner (COD-AB)"),
    "FI": ("northern-europe/admin2", "kunnat (COD-AB)"),
    "DK": ("northern-europe/admin2", "kommuner (COD-AB)"),
    "LT": ("northern-europe/admin2", "savivaldybės (COD-AB)"),
    "LV": ("northern-europe/admin2", "pagasti and towns (COD-AB)"),
    "EE": ("northern-europe/admin2", "omavalitsused (COD-AB)"),
    "IS": ("northern-europe/admin2", "sveitarfélög (COD-AB)"),
    "PT": ("southern-europe/admin2", "concelhos (COD-AB)"),
    "HR": ("southern-europe/admin2", "gradovi and općine (COD-AB)"),
    "RS": ("southern-europe/admin2", "gradovi and opštine (COD-AB)"),
    "SI": ("southern-europe/admin2", "naselja, the settlements (COD-AB)"),
    "BG": ("eastern-europe/admin2", "obshtini (COD-AB)"),
    "GT": ("world-country/admin2", "municipios (COD-AB)"),
    "CR": ("world-country/admin2", "cantones (COD-AB)"),
    "PA": ("world-country/admin2", "distritos (COD-AB)"),
    "HN": ("world-country/admin2", "municipios (COD-AB)"),
    "EC": ("south-america/admin2", "cantones (COD-AB)"),
    "PY": ("south-america/admin2", "distritos (COD-AB)"),
}
# official boundaries the engine answers from (pack/layer): states or provinces, and cities
OFFICIAL_ADMIN1 = ("usa/states", "can/provinces")
# (India's cities left with the Local Government Directory in 2026.12: no pack has them)
CITY_OUTLINES = ("usa/places", "can/csd")
# the shares of people an official state and an official municipality answer for, whatever the pack
# (packbuild.coverage.layers.official: outlines drawn from other data are in neither)
STATE_SHARE, TOWN_SHARE = "official_state:*", "official_town:*"
# park outlines by layer name, whatever the pack: every one is a public register's (docs/parks.md)
PARK_OUTLINES = ("parks_national", "parks_state", "parks_regional")
LOCAL_PARKS = ("parks_local",)
SHARE_ALIKE = "-sa"  # the end of the name of a pack of OpenStreetMap data: never counted
POSTCODE_AREAS = ("usa-zip/zcta", "can/fsa", "ind/pincodes")
PRESENT = 0.05  # of the people: less is a neighbour's metro area reaching over a border
# extra: ("share", key, minimum share of people), ("features", layers): at least one in the country, or
# ("parks", layer names of any pack), the same. `metro` and `region` hold no modelled outline
# (packbuild.coverage.layers.modelled): the areas a country's own list names, or a cited definition
RULES = {
    "counties and districts": ("share", "admin2:*", THRESHOLD),
    "postcode areas": ("features", POSTCODE_AREAS),
    "metro areas": ("share", "metro:*", PRESENT),
    "curated regions": ("share", "region:*", PRESENT),
    "park outlines": ("parks", PARK_OUTLINES),
    "city and county parks": ("parks", LOCAL_PARKS),
}
EXTRAS = tuple(RULES)
SOME, MOST = 2, 4
# in the world packs for nearly every country, so not counted: named on the map and in map.md
WORLDWIDE = ("lakes and rivers", "landmarks", "airports", "postcode points", "time zones")
MODELLED_METRO = "modelled_metro:*"  # the same way in every country, where a release has them


def worldwide(doc):
    """WORLDWIDE as `doc`'s release has it."""
    modelled = ("modelled metro areas",) if MODELLED_METRO in doc.get("keys", ()) else ()
    return (*WORLDWIDE, *modelled)


@dataclass(frozen=True)
class Grade:
    level: int
    extras: tuple = ()  # the EXTRAS the country has, in EXTRAS order
    missing: tuple = ()  # the ones it lacks (none when not measured)
    why: str = ""

    @property
    def label(self):
        return LABELS[self.level]

    @property
    def hatch(self):
        """ "most" or "some" when a level below the greens has that many extras, else None."""
        if self.level >= 5:
            return None
        return "most" if len(self.extras) >= MOST else "some" if len(self.extras) >= SOME else None


def features(doc, layers, code):
    """How many features of `layers` the report counts in country `code`."""
    n = 0
    for layer in layers:
        attributes = (doc.get("features", {}).get(layer) or {}).get("attributes") or {}
        counts = next(iter(attributes.values()), {}).get(code)
        n += counts[0] if counts else 0
    return n


def _has(doc, code, share, rule):
    if rule[0] == "share":
        value = share.get(rule[1]) or 0.0
        return value >= rule[2] if rule[2] else value > 0
    layers = rule[1]
    if rule[0] == "parks":
        names = (n.partition("/") for n in doc.get("features", {}))
        layers = [f"{p}/{name}" for p, _, name in names if name in rule[1] and not p.endswith(SHARE_ALIKE)]
    return features(doc, layers, code) > 0


def grade(doc, code):
    """The Grade of country `code` in coverage report `doc`."""
    entry = doc["worldviews"]["de_facto"]["countries"].get(code) or {}
    share = entry.get("population_share")
    if not share or share.get("admin0:*") is None:
        return Grade(0, why="not measured: no population cell falls in it")
    have = tuple(name for name, rule in RULES.items() if _has(doc, code, share, rule))
    missing = tuple(name for name in EXTRAS if name not in have)
    city = share.get("locality:*") or 0.0
    if (share.get("admin1:*") or 0.0) < THRESHOLD:
        return Grade(0, have, missing, "nothing below the country for most people")
    state, town = share.get(STATE_SHARE) or 0.0, share.get(TOWN_SHARE) or 0.0
    official = features(doc, CITY_OUTLINES, code) and features(doc, OFFICIAL_ADMIN1, code)
    official = official or (state >= THRESHOLD and town >= THRESHOLD)
    if official and city >= THRESHOLD:
        level = 6 if len(have) >= MOST else 5 if len(have) >= SOME else 4
        why = f"official state and city boundaries, {len(have)} of {len(EXTRAS)} extras"
        return Grade(level, have, missing, why)
    layer = MUNICIPAL.get(code, ("",))[0]
    municipal = share.get("admin2:*") or 0.0
    if layer and features(doc, (layer,), code) and municipal >= MOSTLY:
        pct = round(100 * municipal)
        why = f"municipal boundaries ({layer}) give the city, town or village for {pct}% of people"
        return Grade(3, have, missing, why)
    if town >= MOSTLY:
        why = (
            f"municipal boundaries give the city, town or village for {round(100 * town)}% of people, "
            f"official state boundaries the state for {round(100 * state)}%"
        )
        return Grade(3, have, missing, why)
    if city < THRESHOLD:
        return Grade(1, have, missing, f"a city answers for only {round(100 * city)}% of people")
    if features(doc, CITY_OUTLINES, code):
        return Grade(2, have, missing, "city boundaries, but state lines are approximate")
    return Grade(2, have, missing, "the city is the nearest GeoNames point, not a municipal boundary")


LIBRARY = "reverse_geocoder"  # the nearest-point library the README map compares placewise with
NEAREST = (
    "the city, state and country are those of the nearest GeoNames point; near a border it can name "
    "the wrong country"
)


def library(g):
    """What a nearest-point library (reverse_geocoder and the like: GeoNames points in a k-d tree)
    answers where placewise has Grade `g`: at best Approximate, and no extras. Modelled from
    placewise's report (the same GeoNames points), not measured."""
    if g.level >= 2:
        return Grade(2, why=NEAREST)
    return Grade(g.level, why=f"as for placewise, whose GeoNames points are the library's too: {g.why}")


def grades(doc):
    """{country code: Grade} over a coverage report's de facto countries ("-", the cells no
    country claims, left out)."""
    return {c: grade(doc, c) for c in doc["worldviews"]["de_facto"]["countries"] if c != "-"}


def admin_depth(share):
    """The deepest admin level (0 to 3) answered for THRESHOLD of the people at every level above."""
    level = 0
    for n in (1, 2, 3):
        if ((share or {}).get(f"admin{n}:*") or 0.0) < THRESHOLD:
            break
        level = n
    return level
