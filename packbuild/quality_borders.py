"""packbuild.quality's checks of where one place ends and the next begins.

- `border`: a city of the world pack answers with the country GeoNames has it in. Until 2026.12.1 the
  country came from Natural Earth's outlines, drawn for maps at 1:10,000,000: Bad Säckingen (DE)
  answered Switzerland and Gamboru (NG, 85,000 people) Cameroon. GeoNames takes no part in drawing the
  borders (packbuild.borders only leaves one alone where a city speaks against it), so the two are
  independent. Not asked: a city inside a disputed area, whose country the decision register gives,
  and one whose code no country of the world pack has (Natural Earth draws Réunion as France).
- `outline`: the seat of an admin 2 unit, a city named as the unit, isn't answered as another unit's
  city. world-towns outlines are built-up areas, which run on across municipal limits: central
  Takasago, a city of 88,000, answered Osaka, 60 km away. Not a finding: the districts of one city,
  which are its parts (DISTRICT, and the first-level units of WHOLE_CITIES).
"""

import numpy as np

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
    """`outline`: see the module docstring. The key is the unit's id, so one finding is one unit."""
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
    unit_of = {}  # city id -> its admin 2 unit
    seats = []
    for row, r in zip(rows.tolist(), _answers(geo, lat[rows], lon[rows]), strict=True):
        if r.admin2 is None:
            continue
        unit_of[ids[row]] = r.admin2.id
        if r.city is not None and r.city.id != ids[row]:
            seats.append((row, r))
    parts = _whole_cities(geo)
    for row, r in seats:
        unit, home = r.admin2, unit_of.get(r.city.id)
        if home is None or home == unit.id or unit.id in out or unit.name.endswith(DISTRICT):
            continue
        if r.admin1 is not None and r.admin1.id in parts:
            continue
        if _called(unit) & ({_bare(names[row])} | _names_of(geo, str(ids[row]))):
            text = f"{names[row]}, seat of {unit.name}, answers {r.city.name}"
            out[unit.id] = Finding("outline", unit.id, text)
    return list(out.values())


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
