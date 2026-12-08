"""Forms from real location lists that were read wrongly: subdivision codes of countries without a
table, placeholders, restated states, abbreviations in a list, a region name with its own country,
and what a gazetteer adds (admin1 names everywhere, admin1s the packs hold at another level)."""

from typing import ClassVar

import pytest

from placewise.model.places import Place, PlaceKind
from placewise.text import parse_location


def places(parsed):
    return [(p.city, p.admin1_code, p.country_iso2) for p in parsed.parts]


class Gazetteer:
    """Cities and admin1s the way packs hold them: England has no admin1 of its own (council areas
    do), Germany's states and Hungary's capital are there."""

    CITIES: ClassVar[dict] = {
        ("ulm", "DE"): "BW",
        ("munich", "DE"): "BY",
        ("budapest", "HU"): "BU",
        ("madrid", "ES"): "M",
        ("london", "GB"): "WSM",
        ("london", "CA"): "ON",
        ("manchester", "GB"): "MAN",
        ("paris", "FR"): "75",
        ("ontario", "US"): "CA",
        ("austin", "US"): "TX",
        ("a", "NO"): "16",  # a one-letter village: "N/A" must not find it
    }
    ADMIN1: ClassVar[dict] = {
        ("DE", "BW"): "Baden-Württemberg",
        ("DE", "BY"): "Bavaria",
        ("HU", "BU"): "Budapest",
        ("ES", "M"): "Madrid",
        ("FR", "75"): "Paris",
        ("GB", "WSM"): "Westminster",
        ("CA", "ON"): "Ontario",
        ("US", "CA"): "California",
        ("US", "TX"): "Texas",
    }

    def match(self, city, country_iso2, admin1_code):
        for (name, country), admin1 in self.CITIES.items():
            if name != city.lower() or country_iso2 not in (None, country):
                continue
            if admin1_code not in (None, admin1) and (country, admin1_code) in self.ADMIN1:
                continue
            return Place(
                id=f"test:{name}-{country}",
                name=city.title(),
                kind=PlaceKind.LOCALITY,
                codes={"iso2": country, "admin1": admin1},
            )
        return None

    def admin1_name(self, country_iso2, code):
        return self.ADMIN1.get((country_iso2, code))


# --- without a gazetteer --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected", "unparsed"),
    [
        # a US state code between a city and another country's code: the country decides
        ("Budapest, OR, HU", [("Budapest", None, "HU")], ("OR",)),
        ("Madrid, MD, ES", [("Madrid", None, "ES")], ("MD",)),
        # a lower-case placeholder is no country (NA is Namibia only in capitals)
        ("na; US", [(None, None, "US")], ("na",)),
        ("N/A; US", [(None, None, "US")], ("N/A",)),
        # "in" after a work mode is a word, not Indiana
        ("San Francisco, Remote in US", [("San Francisco", "CA", "US")], ()),
        # an aside that only says what the job needs names no place
        (
            "Remote-Friendly (Travel Required) | San Francisco, CA",
            [("San Francisco", "CA", "US")],
            ("Travel Required",),
        ),
    ],
)
def test_list_forms(text, expected, unparsed):
    parsed = parse_location(text)
    assert places(parsed) == expected
    assert parsed.unparsed == unparsed


def test_a_state_written_twice_is_the_state():
    assert places(parse_location("California, CA; San Francisco, CA")) == [
        (None, "CA", "US"),
        ("San Francisco", "CA", "US"),
    ]
    # but a region a city is named after stays the city
    assert places(parse_location("Chicago, IL, New York, NY")) == [
        ("Chicago", "IL", "US"),
        ("New York", "NY", "US"),
    ]
    assert places(parse_location("New York, NY")) == [("New York City", "NY", "US")]


def test_city_abbreviations_in_a_list_are_cities():
    assert places(parse_location("SEA, SF, NY, Chicago")) == [
        ("Seattle", "WA", "US"),
        ("San Francisco", "CA", "US"),
        ("New York City", "NY", "US"),
        ("Chicago", None, None),  # a bare city waits for a gazetteer
    ]
    assert places(parse_location("NYC, NY")) == [("New York City", "NY", "US")]  # one place


def test_a_region_name_with_its_country_in_the_string():
    # Ontario, California is a city, but with Canada certain elsewhere it is the province
    assert places(parse_location("Ontario, CA")) == [("Ontario", "CA", "US")]
    assert places(parse_location("Canada; Ontario, CA")) == [(None, None, "CA"), (None, "ON", "CA")]
    assert places(parse_location("Ontario, CA", context="CA")) == [(None, "ON", "CA")]
    # the province and the city, both written
    assert places(parse_location("Ontario, CAN; Ontario, CA")) == [
        (None, "ON", "CA"),
        ("Ontario", "CA", "US"),
    ]


def test_codes_that_agree_are_left_alone():
    for text, expected in [
        ("Kitchener, ON, CA", [("Kitchener", "ON", "CA")]),
        ("Chennai, TN, IN", [("Chennai", "TN", "IN")]),
        ("San Francisco, US, Canada", [("San Francisco", "CA", "US"), (None, None, "CA")]),
    ]:
        assert places(parse_location(text)) == expected


# --- with a gazetteer -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected", "name"),
    [
        ("Ulm, BW, DE", [("Ulm", "BW", "DE")], "Baden-Württemberg"),
        ("Remote, Munich, BY, DE", [("Munich", "BY", "DE")], "Bavaria"),
        ("Budapest, OR, HU", [("Budapest", "BU", "HU")], "Budapest"),
        ("Madrid, MD, ES", [("Madrid", "M", "ES")], "Madrid"),
        ("Paris, France", [("Paris", "75", "FR")], "Paris"),
    ],
)
def test_subdivisions_of_any_country(text, expected, name):
    parsed = parse_location(text, Gazetteer())
    assert places(parsed) == expected
    assert parsed.parts[0].admin1_name == name and parsed.parts[0].city_verified


def test_an_admin1_the_packs_hold_at_another_level():
    # the packs have no England, so "London" must not fall to London, Ontario
    (part,) = parse_location("London", Gazetteer()).parts
    assert (part.city, part.admin1_code, part.admin1_name, part.country_iso2) == (
        "London",
        "ENG",
        "England",
        "GB",
    )
    for text in (
        "London; Stockholm",
        "London; Europe; Paris",
        "United Kingdom; London",
        "Toronto; London; New York",
    ):
        assert ("London", "ENG", "GB") in places(parse_location(text, Gazetteer())), text
    # a bare city there takes the admin1 of the tables, not the council area
    (part,) = parse_location("Manchester", Gazetteer(), context="GB").parts
    assert (part.admin1_code, part.country_iso2) == ("ENG", "GB")


def test_placeholders_are_not_searched_word_by_word():
    parsed = parse_location("N/A; Canada Locations", Gazetteer())
    assert places(parsed) == [(None, None, "CA")] and "N/A" in parsed.unparsed


def test_a_region_reading_survives_verification():
    # the gazetteer knows Ontario, California, but the string says Canada
    parsed = parse_location("Remote-Friendly (Travel Required) | Canada; Ontario, CA", Gazetteer())
    assert places(parsed) == [(None, None, "CA"), (None, "ON", "CA")]
    # alone it is still the city, now confirmed
    (part,) = parse_location("Ontario, CA", Gazetteer()).parts
    assert (part.city, part.country_iso2, part.city_verified) == ("Ontario", "US", True)
