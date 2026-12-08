"""Forms from real location lists that were read wrongly: subdivision codes and names of countries
without a table, placeholders, restated states, abbreviations and state names in a list of cities,
a region name with its own country, French regions, and what a gazetteer adds (admin1 names
everywhere, admin1s the packs hold at another level)."""

from typing import ClassVar

import pytest

from placewise.model.places import Place, PlaceKind
from placewise.text import parse_location


def places(parsed):
    return [(p.city, p.admin1_code, p.country_iso2) for p in parsed.parts]


class Gazetteer:
    """Cities and admin1s the way packs hold them: England has no admin1 of its own (council areas
    do), France has departments, Germany's states, Australia's and China's provinces are there."""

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
        ("lyon", "FR"): "69",
        ("sydney", "AU"): "NSW",
        ("shenzhen", "CN"): "GD",
        ("hamburg", "DE"): "HH",
        ("berlin", "DE"): "BE",
        ("cape town", "ZA"): "WC",
        ("seattle", "US"): "WA",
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
        ("US", "WA"): "Washington",
        ("FR", "69"): "Rhône",
        ("AU", "NSW"): "New South Wales",
        ("AU", "QLD"): "Queensland",
        ("AU", "WA"): "Western Australia",
        ("CN", "GD"): "Guangdong",
        ("DE", "HH"): "Hamburg",
        ("DE", "BE"): "Berlin",
        ("ZA", "WC"): "Western Cape",
        ("SA", "04"): "Eastern Province",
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

    def admin1_named(self, country_iso2, text):
        wanted = {text.lower(), text.lower().removesuffix(" province")}
        for (country, code), name in self.ADMIN1.items():
            if country == country_iso2 and wanted & {name.lower(), code.lower()}:
                return code
        return None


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
        # the packs' French department is read as its region
        ("Paris, France", [("Paris", "IDF", "FR")], "Île-de-France"),
        ("Lyon, France", [("Lyon", "ARA", "FR")], "Auvergne-Rhône-Alpes"),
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


@pytest.mark.parametrize(
    ("text", "expected", "name"),
    [
        ("Sydney, NSW, AU", [("Sydney", "NSW", "AU")], "New South Wales"),
        ("Shenzhen, Guangdong Province, CN", [("Shenzhen", "GD", "CN")], "Guangdong"),
        ("Queensland, Australia", [(None, "QLD", "AU")], "Queensland"),
        ("Western Australia, Australia", [(None, "WA", "AU")], "Western Australia"),
        ("Saudi Arabia, Eastern Province", [(None, "04", "SA")], "Eastern Province"),
        ("Cape Town, Western Cape", [("Cape Town", "WC", "ZA")], "Western Cape"),  # the city's country
    ],
)
def test_subdivision_names_of_countries_without_a_table(text, expected, name):
    parsed = parse_location(text, Gazetteer())
    assert places(parsed) == expected and parsed.parts[0].admin1_name == name


def test_a_subdivision_that_is_also_a_city():
    # a city stays a city, unless it follows a city inside it
    assert places(parse_location("Berlin, Germany", Gazetteer())) == [("Berlin", "BE", "DE")]
    assert places(parse_location("Hamburg, Berlin, DE", Gazetteer())) == [
        ("Hamburg", "HH", "DE"),
        ("Berlin", "BE", "DE"),
    ]
    (part,) = parse_location("Eastern Province", Gazetteer(), context="SA").parts
    assert (part.city, part.admin1_code) == (None, "04")


def test_french_regions_without_a_gazetteer():
    assert places(parse_location("Paris, IDF, FR")) == [("Paris", "IDF", "FR")]
    (part,) = parse_location("Nantes, Pays de la Loire, France").parts
    assert (part.admin1_code, part.admin1_name) == ("PDL", "Pays de la Loire")
    assert places(parse_location("Rennes, Bretagne")) == [("Rennes", "BRE", "FR")]
    assert places(parse_location("NOR")) == [(None, None, "NO")]  # Norway's code stays Norway


def test_a_state_name_after_a_city_elsewhere_is_another_city():
    parsed = parse_location("San Francisco, Seattle, New York, Chicago; US")
    assert [p.city for p in parsed.parts] == ["San Francisco", "Seattle", "New York City", "Chicago", None]
    assert places(parse_location("Seattle, New York", Gazetteer())) == [
        ("Seattle", "WA", "US"),
        ("New York City", "NY", "US"),
    ]
    # a city in that state, or one placewise doesn't know, keeps it
    for text, admin1 in [
        ("Albany, New York", "NY"),
        ("Smallville, New York", "NY"),
        ("Seattle, Washington", "WA"),
    ]:
        assert places(parse_location(text))[0][1] == admin1, text
