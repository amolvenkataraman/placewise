"""packbuild.quality's checks of where one place ends and the next begins.

- `border`: a city of the world pack answers with the country GeoNames has it in. Until 2026.12.1 the
  country came from Natural Earth's outlines, drawn for maps at 1:10,000,000: Bad Säckingen (DE)
  answered Switzerland and Gamboru (NG, 85,000 people) Cameroon. GeoNames takes no part in drawing the
  borders (packbuild.borders only leaves one alone where a city speaks against it), so the two are
  independent. Not asked: a city inside a disputed area, whose country the decision register gives,
  and one whose code no country of the world pack has (Natural Earth draws Réunion as France).
- `outline`: a built-up outline (world-towns) doesn't name a town that has borders of its own. The
  outlines run on across municipal limits: until 2026.12.1 central Takasago, a city of 88,000,
  answered Osaka, 65 km away. Two findings, both asked at the cities' own points:
  - a city inside an official municipality (`municipal`, not drawn) whose city or locality an outline
    decides; the municipality's borders come first. An `admin4` municipality isn't seen here.
  - the seat of an admin 2 unit, a city named as the unit, that an outline gives to another unit's city
    more than SUBURB_KM away and not in one metro area with it. `city` is "what you'd tell someone
    far away", so Solna is Stockholm by design and Takasago was not Osaka. Not a finding either: a
    district of one city (DISTRICT, WHOLE_CITIES).
"""

import math

import numpy as np

from placewise.constants import naming
from placewise.constants._keys import city_key

BATCH = 20_000
CITIES = "world/cities"
NOT_A_CITY = frozenset(("PPLX", "PPLQ", "PPLW", "PPLH", "STLMT"))  # a section, or abandoned
SEAT_POPULATION = 1_000
# first-level units that are one city: their second level is its districts, and the city is the answer
WHOLE_CITIES = frozenset((
    "iso:IN-DL", "iso:MR-NKC", "iso:SG-01", "iso:SG-02", "iso:SG-03", "iso:SG-04", "iso:SG-05",
    "iso:TH-10", "iso:TR-34", "iso:VN-CT", "iso:VN-DN", "iso:VN-HN", "iso:VN-HP", "iso:VN-SG",
))  # fmt: skip
WHOLE_REGION = "Greater London"  # Natural Earth's region of the 33 London boroughs' first-level units
DISTRICT = ("区", "區", "구")  # a ward of a Japanese, Chinese or Korean city, by its name
SUBURB_KM = 10.0  # nearer than this a town is its big neighbour's suburb, metro area or not
CURATED = "curated"  # a region's type; the others are metro areas. Osaka and Takasago share Kansai
OUTLINES = "world-towns/"  # what a field's source starts with where an outline decided it
MUNICIPAL_LEVELS = ("admin2", "admin3")
SUFFIXES = ("市", "町", "村", "시", "군")  # what a municipality's name adds to its seat's


def _answers(geo, lat, lon):
    for at in range(0, len(lat), BATCH):
        yield from geo.lookup_many(lat[at : at + BATCH], lon[at : at + BATCH])


def check_borders(geo):
    """`border`: see the module docstring. A city whose lookup has no country is not at a land border."""
    from .quality import Finding  # quality runs these checks

    cities, out = geo.layers.layer(CITIES), []
    drawn = set(geo.layers.layer("world/countries").column("iso2"))
    codes = np.asarray(cities.column("country"), dtype=object)
    rows = np.flatnonzero([c in drawn for c in codes])
    ids, names = cities.column("id"), cities.column("name")
    lat, lon = np.asarray(cities.lat)[rows], np.asarray(cities.lon)[rows]
    for row, r in zip(rows.tolist(), _answers(geo, lat, lon), strict=True):
        got = r.country.codes.get("iso2") if r.country is not None else None
        if got is None or got == codes[row] or r.disputed is not None:
            continue
        out.append(Finding("border", str(ids[row]), f"{names[row]} ({codes[row]}) answers {got}"))
    return out


def check_outlines(geo):
    """`outline`: see the module docstring. The key is the unit's id, or the city's in a municipality."""
    from .quality import Finding

    cities, out = geo.layers.layer(CITIES), {}
    people = np.nan_to_num(np.asarray(cities.column("population"), dtype=np.float64))
    kinds = cities.column("feature_code")
    rows = np.flatnonzero(
        [p >= SEAT_POPULATION and k not in NOT_A_CITY for p, k in zip(people, kinds, strict=True)]
    )
    rows = rows[np.argsort(-people[rows], kind="stable")]
    ids, names = np.asarray(cities.column("id"), dtype=object), cities.column("name")
    lat, lon = np.asarray(cities.lat), np.asarray(cities.lon)
    municipal, home, seats = _municipal(geo), {}, []  # home: city id -> its row, admin 2 unit and metros
    for row, r in zip(rows.tolist(), _answers(geo, lat[rows], lon[rows]), strict=True):
        ident = str(ids[row])
        by_outline = [f for f in ("city", "locality") if r.sources.get(f, "").startswith(OUTLINES)]
        held = [u for u in (getattr(r, level, None) for level in MUNICIPAL_LEVELS) if u is not None]
        inside = next((u for u in held if u.id in municipal), None)
        if by_outline and inside is not None and ident not in municipal[inside.id]:
            text = f"{names[row]}, in {inside.name}, takes its {' and '.join(by_outline)} from an outline"
            out[ident] = Finding("outline", ident, text)
        if r.admin2 is None:
            continue
        home[ident] = (row, r.admin2.id, {p.id for p in r.regions if p.type != CURATED})
        if "city" in by_outline and r.city is not None and r.city.id != ident and ident not in out:
            seats.append((row, r))
    parts = _whole_cities(geo)
    for row, r in seats:
        unit, (at, city_unit, metros) = r.admin2, home.get(r.city.id, (None, None, set()))
        if at is None or city_unit == unit.id or unit.id in out or unit.name.endswith(DISTRICT):
            continue
        if r.admin1 is not None and r.admin1.id in parts:
            continue
        km = _km(lat[row], lon[row], lat[at], lon[at])
        if km <= SUBURB_KM or metros & home[str(ids[row])][2]:
            continue
        if _called(unit) & ({_bare(names[row])} | _names_of(geo, str(ids[row]))):
            text = f"{names[row]}, seat of {unit.name}, answers {r.city.name}, {km:.0f} km away"
            out[unit.id] = Finding("outline", unit.id, text)
    return list(out.values())


def _municipal(geo):
    """{id of an official municipality: the ids of the towns in it that govern themselves}."""
    out = {}
    for pack in geo.packs:
        for level in (n for n in MUNICIPAL_LEVELS if n in pack):
            layer = pack[level]
            if naming.MUNICIPAL_FIELD not in layer.fields:
                continue
            fields = (naming.MUNICIPAL_FIELD, naming.METHOD_FIELD, naming.OWN_TOWNS_FIELD)
            empty = [""] * len(layer.column("id"))
            marked, method, own = (layer.column(f) if f in layer.fields else empty for f in fields)
            for ident, m, how, towns in zip(layer.column("id"), marked, method, own, strict=True):
                if m == "1" and how != naming.METHOD_DERIVED:
                    out[str(ident)] = frozenset(str(towns).split(naming.LIST_SEPARATOR))
    return out


def _km(lat, lon, lat2, lon2):
    a, b, turn = math.radians(lat), math.radians(lat2), math.radians(lon2 - lon)
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(turn / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _whole_cities(geo):
    units = geo.layers.layer("world/admin1")
    if units is None:
        return WHOLE_CITIES
    pairs = zip(units.column("id"), units.column("region"), strict=True)
    return WHOLE_CITIES | {str(ident) for ident, region in pairs if region == WHOLE_REGION}


def _bare(name):
    """A name's key without the suffix that says what kind of municipality it is (高砂市: 高砂)."""
    name = name.strip()
    return city_key(name[:-1] if len(name) > 2 and name.endswith(SUFFIXES) else name)


def _called(place):
    texts = (place.name, place.name_en, *(n.text for n in place.names))
    return {_bare(t) for t in texts if t} - {""}


def _names_of(geo, ident):
    """Every name the packs have for the city `ident`: a unit is often named in one script and its seat
    in another (高砂市, Takasago)."""
    try:
        return _called(geo.get(ident).place)
    except KeyError:
        return set()
