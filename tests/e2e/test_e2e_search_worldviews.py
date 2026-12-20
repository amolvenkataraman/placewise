"""What `find` says of places in disputed areas is what `lookup` says at the place's point, under
every view (docs/search.md, "How sure the context is"): whatever layer the place comes from, admin 2
units and the disputed areas themselves included, its country follows the worldview tables."""

import pytest
from test_e2e_search_ranking import _admin2, _all, _geo

VIEWS = ("de_facto", "CN", "IN", "RU", "TR", "UA")
NAMES = (
    "Abyei", "Scarborough Shoal", "Crimea", "Simferopol", "Sevastopol", "Donetsk", "Northern Cyprus",
    "Kyrenia", "Famagusta", "Gilgit", "Srinagar", "Itanagar", "Laayoune", "Sukhumi", "Tskhinvali",
    "Tiraspol", "Hebron", "Hong Kong", "Bir Tawil", "Spratly Islands", "Rockall", "Bassas da India",
)  # fmt: skip


@pytest.mark.parametrize("view", VIEWS)
def test_a_found_places_country_is_the_lookups(view):
    geo, _ = _all()
    flagged = 0
    for name in NAMES:
        for e in geo.find(name, limit=10, worldview=view):
            r = geo.lookup(e.point.lat, e.point.lon, worldview=view)
            flagged += r.disputed is not None
            # ISO alpha-2 on both sides: Northern Cyprus, which has none, gives None
            assert e.country == r.cc, (name, e.place.id)
            assert (e.disputed and e.disputed.name) == (r.disputed and r.disputed.name), (name, e.place.id)
    assert flagged >= len(NAMES) - 3  # the names do lead into disputed areas


def _first(name, ident, **kw):
    return next(e for e in _all()[0].find(name, limit=10, **kw) if e.place.id == ident)


@pytest.mark.parametrize(
    ("name", "ident", "countries"),
    [
        ("Abyei", "geonames:380308", {"de_facto": None, "CN": "SD", "RU": "SD"}),  # 0027
        ("Scarborough Shoal", "ne:SCR", {"de_facto": None, "CN": "CN"}),  # 0032
        ("Simferopol", "geonames:693805", {"de_facto": "RU", "UA": "UA", "RU": "RU"}),
        ("Kyrenia", "geonames:146412", {"de_facto": None, "CN": "CY"}),
    ],
)
def test_the_country_found_follows_the_view(name, ident, countries):
    got = {view: _first(name, ident, worldview=view).country for view in countries}
    assert got == countries


def test_sudans_abyei_locality_is_not_the_abyei_area():
    """OCHA's admin 2 "Abyei" is the locality around Muglad, north of the disputed area and in none
    of it: Sudan's in every view, where the town of Abyei has no country by default (0027)."""
    geo = _geo(_admin2)
    unit = next(e for e in geo.find("Abyei", limit=10, geometry=True) if e.place.id == "codab:SDN.018.007")
    assert unit.country == "SD" and unit.contains(11.0333, 27.7333)  # Muglad
    assert not unit.contains(9.5953, 28.4349)  # Abyei
    assert geo.lookup(9.5953, 28.4349).cc is None
