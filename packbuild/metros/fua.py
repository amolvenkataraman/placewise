"""The JRC's functional urban areas: GHS-FUA R2019A, 9,031 cities with their commuting zones, on a
1 km World Mollweide grid, modelled from the 2015 population and settlement grids.

They are nobody's official metro areas: a model says where most people would commute to a city. So a
row's `method` is "derived", its `type` names the kind, and its name is never an official title.

Kept are the areas Eurostat would call metropolitan (METRO_PEOPLE or more), outside the countries with
their own statistical metro areas (LEFT_OUT), and only where a city of CITY_PEOPLE names them: the
model also joins densely farmed land with no city in it (Kuchai Kot, Bihar: "1.6 million people").

The file's own names are often a far city's ("Guangzhou" for Shenzhen, "Singapore" for Johor Bahru,
"Jakarta" for Cianjur), so the name is a GeoNames place inside the area (`choose`).
"""

import logging
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .. import gpkg
from ..municipal_borders.naming.names import key
from ..polygons import oriented
from ..projection import WORLD_MOLLWEIDE

log = logging.getLogger(__name__)
SOURCE = "ghs-fua"
TABLE = "GHS_FUA_UCDB2015_GLOBE_R2019A_54009_1K_V1_0"
SHA256 = "9934364827132232df67e8984768fb30865a846f5a786db999d49fc37fb7698d"  # of the .gpkg
YEAR = "2015"
METHOD = "derived"  # a model's outline (docs/naming.md, "Regions")
TYPE = "functional urban area"
METRO_PEOPLE = 250_000  # Eurostat's metropolitan regions: functional urban areas from this size
CITY_PEOPLE = 50_000  # the least an urban centre has (Degree of Urbanisation)
NAMED_PEOPLE = 20_000  # enough for the place the file itself names (Lens, whose suburbs are other towns)
CAPITAL_SHARE = 0.05  # a capital names its area unless it is a small part of it (New Delhi in Delhi)
SAME_SHARE = 0.5  # the file's name stands if that place is at least half as big as the biggest
SEAT_SHARE = 0.7  # and a state's seat if nearly the biggest (Vitória; not Bà Rịa, beside Vũng Tàu)
CELL = 1000.0  # metres
ISO3 = {"XKO": "XK"}  # the file's own codes that aren't ISO 3166-1
LEFT_OUT = frozenset(("US", "CA"))  # the usa pack's CBSAs and the can pack's CMAs
NEVER = frozenset(("PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH", "STLMT"))  # no town of their own
CAPITAL = "PPLC"
# In China GeoNames often has a city's people on the subdistrict its government sits in (Changsha for
# Kaiping, Guli for Yongkang), so a place the file doesn't name counts there only from a prefecture up
SEATS_ONLY = frozenset(("CN",))
SEAT = "PPLA"
SEATS = frozenset((CAPITAL, SEAT, "PPLA2"))


@dataclass
class Area:
    number: int  # eFUA_ID
    country: str  # ISO 3166-1 alpha-2
    named: str  # eFUA_name, as published
    people: int  # in 2015, by GHS-POP
    rings: list  # Mollweide metres
    city: int = -1  # the row of `Cities` naming it


@dataclass
class Cities:
    """The world pack's cities, as `choose` reads them."""

    ids: list
    keys: list  # per city, its names' keys
    country: np.ndarray
    kind: np.ndarray
    people: np.ndarray
    lat: np.ndarray
    lon: np.ndarray


def cities(layer):
    columns = [layer.column(f) for f in ("name", "asciiname", "aliases")]
    keys = [{key(t) for c in row for t in c.split("|") if t} for row in zip(*columns, strict=True)]
    return Cities(
        ids=list(layer.column("id")),
        keys=keys,
        country=np.asarray(layer.column("country")),
        kind=np.asarray(layer.column("feature_code")),
        people=np.asarray(layer.column("population"), dtype=np.float64),
        lat=np.asarray(layer.lat),
        lon=np.asarray(layer.lon),
    )


def read(path, iso2):
    """Every Area of the file of METRO_PEOPLE or more, but LEFT_OUT's; `iso2` maps ISO alpha-3 codes
    to alpha-2."""
    fields = ["eFUA_ID", "eFUA_name", "Cntry_ISO", "FUA_p_2015"]
    out = []
    for row, polygons in gpkg.read_polygons(path, TABLE, fields, f"FUA_p_2015 >= {METRO_PEOPLE}"):
        code = iso2.get(row["Cntry_ISO"]) or ISO3.get(row["Cntry_ISO"])
        if code is None:
            raise ValueError(f"GHS-FUA {row['eFUA_ID']}: unknown country {row['Cntry_ISO']!r}")
        if code not in LEFT_OUT:
            rings = oriented(polygons)
            out.append(
                Area(int(row["eFUA_ID"]), code, row["eFUA_name"] or "", round(row["FUA_p_2015"]), rings)
            )
    return out


def grid_cells(rings):
    """The 1 km cells (column, row) of an outline that follows the grid's lines: per row, those
    between each odd and even vertical edge."""
    crossings = defaultdict(list)
    for ring in rings:
        pts = np.rint(np.asarray(ring) / CELL).astype(np.int64)
        for (x0, y0), (x1, y1) in zip(pts.tolist(), np.roll(pts, -1, axis=0).tolist(), strict=True):
            if x0 == x1:
                for row in range(min(y0, y1), max(y0, y1)):
                    crossings[row].append(x0)
    for row, xs in crossings.items():
        xs.sort()
        for a, b in zip(xs[::2], xs[1::2], strict=True):
            for column in range(a, b):
                yield column, row


def choose(inside, named, places):
    """The city naming an area, of the rows `inside` it (its own country's), or -1.

    The capital, unless it has under CAPITAL_SHARE of the biggest one's people. Else the place the
    file names (either name of "Osaka [Kyoto]"), if at least SAME_SHARE as big as the biggest, unless
    one seat of a state is nearly the biggest (Vitória, where the file says Vila Velha). Else the
    biggest. None under CITY_PEOPLE, but the place the file names from NAMED_PEOPLE."""
    rows = sorted(inside, key=lambda i: (-places.people[i], places.ids[i]))
    given = {key(part) for part in named.replace("]", "").split("[")} - {""}
    agrees = [i for i in rows if places.people[i] >= NAMED_PEOPLE and given & places.keys[i]]
    if not rows or places.people[rows[0]] < CITY_PEOPLE:
        return agrees[0] if agrees else -1
    most = places.people[rows[0]]
    for i in rows:
        if places.kind[i] == CAPITAL and places.people[i] >= CAPITAL_SHARE * most:
            return i
    named_first = [i for i in agrees if places.people[i] >= SAME_SHARE * most]
    if named_first:
        seats = [i for i in rows if places.kind[i] == SEAT and places.people[i] >= SEAT_SHARE * most]
        return seats[0] if len(seats) == 1 else named_first[0]
    if places.country[rows[0]] in SEATS_ONLY and places.kind[rows[0]] not in SEATS:
        return -1
    return rows[0]


def name(areas, places):
    """Set each area's city; the areas that have one, and those left out."""
    x, y = WORLD_MOLLWEIDE.forward(places.lon, places.lat)
    column, row = np.floor(x / CELL).astype(np.int64), np.floor(y / CELL).astype(np.int64)
    at = defaultdict(list)
    for i in np.flatnonzero(~np.isin(places.kind, list(NEVER))).tolist():
        at[int(column[i]), int(row[i])].append(i)
    kept, dropped = [], []
    for area in areas:
        inside = [i for cell in grid_cells(area.rings) for i in at.get(cell, ())]
        area.city = choose([i for i in inside if places.country[i] == area.country], area.named, places)
        (kept if area.city >= 0 else dropped).append(area)
    log.info("ghs-fua: %d areas of %d people or more, %d with no city to name them left out",
             len(areas), METRO_PEOPLE, len(dropped))  # fmt: skip
    return kept, dropped
