from placewise.constants import names
from placewise.model import PlaceKind


def test_place_kind_codes_follow_place_kind():
    assert names.PLACE_KINDS == tuple(k.value for k in PlaceKind)


def test_name_kind_codes():
    assert names.NAME_KINDS[names.OFFICIAL] == "official"
    assert names.NAME_KINDS[names.CODE] == "code"
    assert len(set(names.NAME_KINDS)) == len(names.NAME_KINDS)


def test_language_sections_are_distinct_and_unlike_other_entry_columns():
    assert len(set(names.LANG_SECTIONS)) == len(names.LANG_SECTIONS)
    assert not set(names.LANG_SECTIONS) & {"layer", "row", "kind", "rank", "name_kind"}
    assert names.LANG_SETS_U2 == 2**16
