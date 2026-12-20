"""GeoNames postal codes (export/zip/allCountries.zip, CC BY 4.0): the world-postal pack's `postal`
points, for the countries outside the country packs (constants.postal says which are left out and
why).

The file is one tab-separated row per code and place (country, code, place name, admin1-3 names
and codes, lat, lon, accuracy), about 1.8 million rows in 124 countries. Some countries keep only
part of their codes: the UK and the Netherlands their outward code and PC4 (the full codes are in
separate files), Chile, Ireland and Malta their first part, China codes ending in 00, Argentina
five characters, Brazil only major codes (GeoNames' readme).

- `keep` drops the countries placewise covers better or GeoNames sources nowhere, Northern
  Ireland's codes (BT), business-mail codes (CEDEX, Germany's large recipients) and impossible
  points.
- `points` drops exact repeats and placeholder points: a coordinate several codes share (a city's
  centre given to each of its codes beside the code's own point).
- `reaches` sizes how far each country's points answer a lookup, from their spacing.
- `postal_layer` writes one row per point: the point with the code's bare id is its primary row
  (the one the name index finds), its other places secondary rows that sharpen reverse lookups.
  A point's id follows its identity, its place and rounded point, not the file's order, which
  GeoNames changes between dumps: given the previous release's postal packs (`previous_ids`) a
  point keeps its id (docs/postal.md, "Ids").
"""

import io
import math
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from placewise.constants import postal as const
from placewise.packs import IdTemplate, PointIndex

from ..layer import LayerData

SOURCE = "geonames"
MEMBER = "allCountries.txt"
_FIELDS = 11  # through the longitude
POINT_DIGITS = 2  # a point's identity: its place and its point to 0.01 degrees (postal_layer)
SAME_POINT_DIGITS = 4  # a renamed place: the same point to 0.0001 degrees
# the ids postal_layer makes, as the pack rebuilds them (docs/pack-format-schema2.md, "Derived ids")
ID_TEMPLATE = IdTemplate(f"{const.ID_PREFIX}:{{country}}:{{name:compact}}", repeat=":{n}")


@dataclass(frozen=True, slots=True)
class Row:
    country: str
    code: str
    place: str
    lat: float
    lon: float
    accuracy: str = ""  # 1 estimated, 4 from a GeoNames place, 6 centre of addresses; "" not given


def read_rows(path):
    """Yield the Rows of a GeoNames postal file (a zip holding allCountries.txt, or a .txt), in
    file order; short lines and unreadable coordinates are skipped."""
    path = Path(path)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z, z.open(MEMBER) as raw:
            yield from _rows(io.TextIOWrapper(raw, encoding="utf-8"))
    else:
        with path.open(encoding="utf-8") as f:
            yield from _rows(f)


def _rows(lines):
    for line in lines:
        r = line.rstrip("\n").split("\t")
        if len(r) < _FIELDS:
            continue
        try:
            lat, lon = float(r[9]), float(r[10])
        except ValueError:
            continue
        accuracy = r[11].strip() if len(r) > _FIELDS else ""
        yield Row(r[0].strip(), r[1].strip(), r[2].strip(), lat, lon, accuracy)


def keep(row):
    """Whether a row may go in the pack (constants.postal: the countries, prefixes and business
    codes left out); points at a pole, off the globe or at 0,0 are dropped too."""
    cc, code = row.country, row.code.upper()
    if not code or cc in const.BETTER_ELSEWHERE or cc in const.LEFT_OUT:
        return False
    if code.startswith(const.LEFT_OUT_PREFIXES.get(cc, ())):
        return False
    if any(word in code.split() for word in const.BUSINESS_CODE_WORDS):
        return False
    if cc in const.BUSINESS_ROWS_WITHOUT_ACCURACY and not row.accuracy:
        return False
    return abs(row.lat) < 90 and abs(row.lon) <= 180 and (row.lat, row.lon) != (0.0, 0.0)


def points(rows):
    """The kept rows that place a code, in file order: exact repeats (country, code and point)
    dropped, and a code's row at a placeholder point (one PLACEHOLDER_CODES or more codes of the
    country share) when the code has a point of its own elsewhere."""
    seen, unique = set(), []
    for r in rows:
        if keep(r) and (k := (r.country, r.code, r.lat, r.lon)) not in seen:
            seen.add(k)
            unique.append(r)
    codes_at = {}
    for r in unique:
        codes_at.setdefault((r.country, r.lat, r.lon), set()).add(r.code)
    placeholder = {k for k, codes in codes_at.items() if len(codes) >= const.PLACEHOLDER_CODES}
    has_own = {(r.country, r.code) for r in unique if (r.country, r.lat, r.lon) not in placeholder}
    return [
        r
        for r in unique
        if (r.country, r.lat, r.lon) not in placeholder or (r.country, r.code) not in has_own
    ]


def reaches(rows):
    """{country: km}: REACH_FACTOR x the REACH_PERCENTILE of each distinct point's distance to its
    nearest neighbour in the same country, within REACH_MIN_KM .. REACH_MAX_KM (the ceiling for a
    country with one point)."""
    by_country = {}
    for r in rows:
        by_country.setdefault(r.country, set()).add((r.lat, r.lon))
    out = {}
    for cc, spots in by_country.items():
        if len(spots) < 2:
            out[cc] = const.REACH_MAX_KM
            continue
        lat, lon = np.array(sorted(spots)).T
        _, km = PointIndex(lat, lon).nearest(lat, lon, k=2)
        spacing = float(np.percentile(np.asarray(km).reshape(-1, 2)[:, 1], const.REACH_PERCENTILE))
        out[cc] = float(np.clip(const.REACH_FACTOR * spacing, const.REACH_MIN_KM, const.REACH_MAX_KM))
    return out


def compact(code):
    """A code without its spaces and hyphens, as people also type it ("100 00" -> "10000")."""
    return code.replace(" ", "").replace("-", "")


def place_key(place):
    """A place name as a point's identity holds it: case, Unicode form and spacing folded."""
    return " ".join(unicodedata.normalize("NFKC", place).casefold().split())


def point_key(lat, lon, digits=POINT_DIGITS):
    """A point as its identity holds it: rounded to POINT_DIGITS decimals (about a km)."""
    return (round(lat, digits), round(lon, digits))


def identity(place, lat, lon):
    """(place key, point key, the point to SAME_POINT_DIGITS): what a point's id follows."""
    return (place_key(place), point_key(lat, lon), point_key(lat, lon, SAME_POINT_DIGITS))


def previous_ids(paths):
    """{(country, compact code): {n: (place key, point key)}} of the postal packs at `paths` (the
    previous release's world-postal, or the packs the plan split it into): n is the id's repeat
    number, 1 for the code's bare id."""
    from placewise.packs import open_pack

    out = {}
    for path in paths:
        layer = open_pack(Path(path)).layers[const.LAYER]
        ids, places = layer.column("id"), layer.column("place")
        for i, pid in enumerate(ids):
            _, country, code, *n = str(pid).split(":")
            ident = identity(str(places[i] or ""), float(layer.lat[i]), float(layer.lon[i]))
            out.setdefault((country, code), {})[int(n[0]) if n else 1] = ident
    return out


def _numbers(group, before):
    """The repeat number of each of a code's points (`group`: [(file index, identity)] in file
    order): a point keeps the number its identity had before (`before`, {n: identity}; matched on
    place and rounded point, else on the place alone, else on the very point, a renamed place,
    each where one point of either side has it), the bare id (1) goes to the first point in file
    order when no point kept it, and the others follow the code's highest number in (place,
    point) order."""
    got, free = {}, dict(before)
    for match in (lambda x: x[:2], lambda x: x[0], lambda x: x[2]):
        mine, theirs = {}, {}
        for i, ident in group:
            if i not in got:
                mine.setdefault(match(ident), []).append(i)
        for n, ident in free.items():
            theirs.setdefault(match(ident), []).append(n)
        for key, rows in mine.items():
            if len(rows) == 1 and len(theirs.get(key, ())) == 1:
                got[rows[0]] = theirs[key][0]
                del free[theirs[key][0]]
    left = [(ident, i) for i, ident in group if i not in got]
    if 1 not in got.values():
        if left:
            first = min(i for _, i in left)
            got[first] = 1
            left = [(ident, i) for ident, i in left if i != first]
        else:  # the bare id's point is gone and every other point kept its number: the lowest takes it
            got[min(got, key=got.get)] = 1
    top = max([*before, *got.values()])
    for k, (_, i) in enumerate(sorted(left)):
        got[i] = top + 1 + k
    return got


def postal_layer(rows, reach, previous=None):
    """The `postal` point layer: id (postal:<country>:<code>, then :2, :3 ... for the code's other
    points: `_numbers`, stable across releases given the previous release's ids, `previous_ids`),
    name (the code as written), codes (it and its compact form, for the name index only), place,
    country (alpha-2), reach_km (whole km, rounded up) and secondary (true but on the point with
    the code's bare id). The pack derives the ids from country and name (ID_TEMPLATE) and stores
    the others."""
    previous = previous or {}
    groups = {}
    for i, r in enumerate(rows):
        ident = identity(r.place, r.lat, r.lon)
        groups.setdefault((r.country, compact(r.code)), []).append((i, ident))
    number = [0] * len(rows)
    for key, group in groups.items():
        for i, n in _numbers(group, previous.get(key, {})).items():
            number[i] = n
    ids, codes, secondary = [], [], []
    for r, n in zip(rows, number, strict=True):
        base = f"{const.ID_PREFIX}:{r.country}:{compact(r.code)}"
        ids.append(base if n == 1 else f"{base}:{n}")
        codes.append("|".join(dict.fromkeys((r.code, compact(r.code)))))
        secondary.append(n != 1)
    columns = {
        "id": ids,
        "name": [r.code for r in rows],
        "codes": codes,
        "place": [r.place for r in rows],
        "country": [r.country for r in rows],
        "reach_km": np.array([math.ceil(reach[r.country]) for r in rows], dtype=np.uint8),
        "secondary": np.array(secondary, dtype=bool),
    }
    types = {k: "str" for k in columns} | {"reach_km": "u1", "secondary": "bool"}
    lat = np.array([r.lat for r in rows], dtype=np.float64)
    lon = np.array([r.lon for r in rows], dtype=np.float64)
    return LayerData(
        const.LAYER, "point", columns, (SOURCE,), lat=lat, lon=lon, types=types, id_template=ID_TEMPLATE
    )
