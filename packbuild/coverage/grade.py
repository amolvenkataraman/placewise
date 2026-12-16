"""What placewise answers in a country, for placewise-data's README map (coverage/map.svg).

One level per country, from a coverage report's de facto population shares and feature counts
(packbuild.coverage.report), on six steps; the first rule that holds wins:

- 0 **No data**: the report has no number for it (no population cell falls in it, or Natural
  Earth's unit is folded into another), or admin 1 answers for under THRESHOLD of its people;
- 1 **Region only**: a city (`locality:*`) answers for under THRESHOLD of its people;
- 2 **Approximate**: a city answers, but with the known limits placewise's README lists: the city
  is the nearest GeoNames point rather than a municipal boundary, state lines are Natural Earth's
  1:10m outlines, or (India) states and districts are unions of PIN-code areas;
- 3 **Accurate**: every point answers from official boundaries, the state or province
  (OFFICIAL_ADMIN1) and the city (CITY_OUTLINES), with fewer than SOME of the EXTRAS;
- 4 **Some extras**: accurate, and SOME or more of the EXTRAS;
- 5 **Most extras**: accurate, and MOST or more of them.

Not city boundaries: world-towns' built-up outlines (GHS-SMOD, where buildings are, not a city's
legal limit), and admin 2 units even where they are municipalities, while the engine names the city
from points there. Not official states: India's, unions of PIN-code areas missing the districts
created since India Post's directory.

Stdlib only: placewise-data's CI imports it.
"""

from dataclasses import dataclass

THRESHOLD = 0.9  # of the country's people
LEVELS = (0, 1, 2, 3, 4, 5)
LABELS = {
    0: "No data",
    1: "Region only",
    2: "Approximate",
    3: "Accurate",
    4: "Some extras",
    5: "Most extras",
}
MEANINGS = {
    0: "not measured, or nothing below the country",
    1: "country and state or province; no city for most people",
    2: "a city, but with known limits: the nearest point, Natural Earth state lines",
    3: "official state and city boundaries: every point answers accurately",
    4: "accurate, with 3 to 5 of the 9 extras",
    5: "accurate, with 6 or more of the 9 extras",
}
# official boundaries the engine answers from (pack/layer): states or provinces, and cities
OFFICIAL_ADMIN1 = ("usa/states", "can/provinces")
CITY_OUTLINES = ("usa/places", "can/csd", "ind/cities")
_PARKS = ("usa-parks", "can-parks", "eur-parks")
PARK_OUTLINES = tuple(f"{p}/parks_{tier}" for p in _PARKS for tier in ("national", "state", "regional"))
LOCAL_PARKS = ("usa-parks-local/parks_local", "can-parks/parks_local")
WATER = ("world-water/lakes", "world-water/reservoirs", "world-water/rivers")
# extra: ("share", key, minimum share of people) or ("features", layers): at least one in the country
RULES = {
    "counties and districts": ("share", "admin2:*", THRESHOLD),
    "postcodes": ("share", "postal:*", THRESHOLD),
    "metro areas": ("share", "metro:*", 0.0),
    "curated regions": ("share", "region:*", 0.0),
    "park outlines": ("features", PARK_OUTLINES),
    "city and county parks": ("features", LOCAL_PARKS),
    "lakes and rivers": ("features", WATER),
    "landmarks": ("features", ("world-notable/notable",)),
    "airports": ("features", ("world/airports",)),
}
EXTRAS = tuple(RULES)
SOME, MOST = 3, 6


@dataclass(frozen=True)
class Grade:
    level: int
    extras: tuple = ()  # the EXTRAS the country has, in EXTRAS order
    missing: tuple = ()  # the ones it lacks (none when not measured)
    why: str = ""

    @property
    def label(self):
        return LABELS[self.level]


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
    return features(doc, rule[1], code) > 0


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
    if city < THRESHOLD:
        return Grade(1, have, missing, f"a city answers for only {round(100 * city)}% of people")
    if not features(doc, CITY_OUTLINES, code):
        return Grade(2, have, missing, "the city is the nearest GeoNames point, not a municipal boundary")
    if not features(doc, OFFICIAL_ADMIN1, code):
        return Grade(2, have, missing, "city boundaries, but state lines are approximate")
    level = 5 if len(have) >= MOST else 4 if len(have) >= SOME else 3
    return Grade(
        level, have, missing, f"official state and city boundaries, {len(have)} of {len(EXTRAS)} extras"
    )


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
