"""The compiled search's side of the boundary: its host (placewise.text's tables, reverse lookup,
overrides), its constants kept equal to placewise.constants, and its keys equal to the ones the
packs were written with (placewise.constants._keys)."""

import numpy as np
import pytest

from placewise import _core
from placewise.constants import lookup as lookup_const
from placewise.constants import names as nc
from placewise.constants import search as const
from placewise.constants._keys import city_key, key
from placewise.constants.countries.conventions import ALPHA3_ANY_CASE
from placewise.search.host import TEXT, Host

NUMBERS = (
    "FUZZY_BELOW_PRIOR",
    "AIRPORT_TAIL_FACTOR",
    "MATCH_POWER",
    "PRIOR_FLOOR",
    "PREFIX_FLOOR",
    "FUZZY_FACTOR",
    "FUZZY_ALIAS_FACTOR",
    "CONTEXT_MISS_FACTOR",
    "CONTEXT_LATER_READING",
    "CITY_ALIAS_FACTOR",
    "NEAR_SCALE_KM",
    "NEAR_FLOOR",
    "NEAR_FULL_REACH_RANK",
    "NEAR_MIN_SCALE_KM",
    "OVERRIDE_BOOST",
    "SHADOW_MIN_RANK",
    "SHADOW_FACTOR",
    "TYPING_FACILITY_FACTOR",
    "CODE_AFTER_POSTAL",
    "WATER_WORD_FACTOR",
    "DEDUPE_POINT_KM",
    "DEDUPE_PARK_KM",
    "SERVED_CITY_KM",
    "SERVED_CITY_FACTOR",
    "SERVED_CITY_D0_KM",
    "AIRPORT_AFTER_CITY",
    "COUNTRY_CODE_BELOW_AIRPORT",
    "CODE_MAX_CHARS",
    "SPACED_CODE_LETTERS",
    "CANDIDATES_PER_PACK",
    "POOL_FACTOR",
    "TWIN_CANDIDATES",
    "PREFIX_FILTERED_LIMIT",
    "SHADOW_CANDIDATES",
    "SERVED_COLUMN",
    "GEO_SCHEME",
)
NAME_INDEX = (
    "FUZZY_MIN_SHARED",
    "FUZZY_EDIT_POOL",
    "FUZZY_MAX_EDIT_RATIO",
    "TRIGRAM_KEEP_MIN",
    "TRIGRAM_KEEP_TOTAL",
    "POINT_DENSITY_PER_KM2",
    "POINT_MIN_RADIUS_KM",
    "POINT_MAX_RADIUS_KM",
    "POINT_DEFAULT_RADIUS_KM",
    "PLACE_KINDS",
    "NAME_KINDS",
)
SETS = (
    "GENERIC_SUFFIXES",
    "GENERIC_PREFIXES",
    "AIRPORT_WORDS",
    "WATER_WORDS",
    "AIRPORT_TAILS",
    "TWIN_KINDS",
    "TWIN_NAME_KINDS",
    "SHADOWING_KINDS",
    "FACILITY_KINDS",
)


@pytest.fixture(scope="module")
def rust():
    return _core.search_constants()


def test_constants_are_the_same_on_both_sides(rust):
    for name in NUMBERS:
        assert rust[name] == getattr(const, name), name
    for name in NAME_INDEX:
        value = getattr(nc, name)
        assert (list(value) if isinstance(value, tuple) else value) == rust[name], name
    for name in SETS:
        assert set(rust[name]) == set(getattr(const, name)), name
    assert rust["NAME_KIND_FACTOR"] == [const.NAME_KIND_FACTOR[k] for k in nc.NAME_KINDS]
    assert dict(rust["SETTLEMENT_PREFERENCE"]) == const.SETTLEMENT_PREFERENCE
    assert set(rust["CITY_EXCLUDED_FEATURE_CODES"]) == set(lookup_const.CITY_EXCLUDED_FEATURE_CODES)
    assert set(rust["ALPHA3_ANY_CASE"]) == set(ALPHA3_ANY_CASE)
    assert rust["DEFAULT_PACK"] == lookup_const.DEFAULT_PACK
    # the Entities' (crates/placewise-search/src/entities.rs)
    assert rust["CONTEXT_BORDER_KM"] == const.CONTEXT_BORDER_KM
    assert rust["REVERSE_CACHE_SIZE"] == const.REVERSE_CACHE_SIZE
    assert rust["CODE_COLUMNS"] == list(const.CODE_COLUMNS)
    assert dict(rust["CONTEXT_LEVEL"]) == const.CONTEXT_LEVEL
    assert rust["CONTEXT_LEVEL_DEFAULT"] == const.CONTEXT_LEVEL_DEFAULT
    assert const.PARK_KIND == "park"


@pytest.mark.parametrize(
    "text",
    ["St. Paul", "Québec", "N.Y.", "Trinidad & Tobago", "O’Hare", "Saint–Jean-sur_Richelieu", "Ｔｏｋｙｏ",
     "N Y C", "Mt Fuji, Ft Worth", "İstanbul", "ΟΔΥΣΣΕΥΣ", "Straße", "  ", "x²", "São Paulo", "Ⅻ",
     "Bengaluru (Bangalore)", "a b c d", "हैदराबाद", "東京"],
)  # fmt: skip
def test_keys_are_the_ones_the_packs_were_written_with(text):
    assert _core.city_key(text) == city_key(text)
    assert _core.key(text) == key(text)


def test_edit_distance():
    assert _core.edit_distance("toronto", "torono", 2) == 1
    assert _core.edit_distance("kitten", "sitting", 2) == 3  # past the limit: limit + 1


def test_text_host_reads_what_text_names():
    assert ("US", "IL") in TEXT.readings("IL")
    assert TEXT.readings("Toronto") == []
    assert TEXT.city_alias("Bombay")[:2] == ("Mumbai", "IN")
    assert TEXT.city_alias("Toronto") is None
    assert TEXT.region_id("GTA") == "region:gta"
    assert TEXT.coordinates("43.6426, -79.3871") == pytest.approx((43.6426, -79.3871))
    assert TEXT.coordinates("Toronto") is None


class _Overrides:
    def __init__(self):
        self.asked = []

    def resolve_name(self, text, country=None, near=None):
        self.asked.append((text, country, near))
        return ["region:x"]


def test_host_answers_without_layers_and_passes_overrides_through():
    class _NoAdmin:
        countries = None

    overrides = _Overrides()
    host = Host(_NoAdmin(), overrides)
    assert host.locate(np.array([1.0, 2.0]), np.array([3.0, 4.0])) == [(None, None), (None, None)]
    assert host.override_ids("GTA", "CA", (43.0, -79.0)) == ["region:x"]
    assert overrides.asked == [("GTA", "CA", (43.0, -79.0))]
    assert Host(_NoAdmin(), None).override_ids("GTA", None, None) == []
    assert host.generic_park("Open Space") and not host.generic_park("Willow Park")
