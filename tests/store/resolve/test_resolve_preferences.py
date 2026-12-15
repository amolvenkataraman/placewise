"""The resolver's preferences and matching rules."""

import pytest

from placewise.store.resolve import Preferences, ResolveError
from placewise.store.resolve.preferences import code_overlap, tag_matches


def test_preferences_are_canonical():
    p = Preferences.make(
        languages=["ta", "local", "ta"], regions=["in-tn", "*", (1, 2, 3, 4)], kinds=["country", "base"]
    )
    assert p.languages == ("ta", "local")  # order kept: it is the caller's preference
    assert p.regions == ("*", "IN-TN", (1.0, 2.0, 3.0, 4.0))
    assert p.kinds == ("base", "country")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"regions": ["India"]}, "ISO 3166"),
        ({"regions": [(10, 0, 5, 1)]}, "out of range"),
        ({"regions": [(1, 2, 3)]}, "four numbers"),
        ({"languages": ["english please"]}, "BCP-47"),
        ({"kinds": ["names"]}, "follow from languages"),
        ({"region_languages": {"Tamil Nadu": ["ta"]}}, "ISO 3166"),
    ],
)
def test_bad_preferences_are_refused(kwargs, message):
    with pytest.raises(ResolveError, match=message):
        Preferences.make(**kwargs)


@pytest.mark.parametrize(
    ("a", "b", "overlap"),
    [
        ("IN", "IN-TN", True),
        ("IN-TN", "IN", True),
        ("IN-TN", "IN-KA", False),
        ("IN", "ID", False),
        ("*", "US", True),
    ],
)
def test_code_overlap(a, b, overlap):
    assert code_overlap(a, b) is overlap


@pytest.mark.parametrize(
    ("have", "want", "match"),
    [
        ("zh-Hans", "zh", True),
        ("pt", "pt-BR", True),
        ("zh-Hant-HK", "zh-hant", True),
        ("zh-Hans", "zh-Hant", False),
        ("en", "eo", False),
    ],
)
def test_tag_matches(have, want, match):
    assert tag_matches(have, want) is match
