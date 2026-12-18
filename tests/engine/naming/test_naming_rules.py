"""The pure naming rules the Python side keeps: roll-ups, post-office names, folding."""

import pytest

from placewise.constants import naming as const
from placewise.engine.naming import rules


@pytest.mark.parametrize(
    ("population", "head", "expected"),
    [
        (99_186, 2_794_356, True),  # Pickering -> Toronto
        (32_901, 136_803, False),  # Fort Erie stays: St. Catharines isn't 10x bigger
        (338_503, 2_794_356, False),  # Markham stays: 100k or more
        (None, 2_794_356, False),  # unknown population: no roll-up
        (5_000, None, False),
    ],
)
def test_roll_up_to_the_metro_head(population, head, expected):
    assert rules.rolls_up(population, head) is expected


def test_roll_up_thresholds_are_the_constants():
    keep, ratio = const.CITY_KEEP_POPULATION, const.CITY_ROLL_UP_RATIO
    assert rules.rolls_up(keep - 1, (keep - 1) * ratio)
    assert not rules.rolls_up(keep, keep * ratio * 10)
    assert not rules.rolls_up(1000, 1000 * ratio - 1)


@pytest.mark.parametrize(
    ("name", "area"),
    [
        ("Whitefield S.O", "Whitefield"),
        ("DLF QE SO", "DLF QE"),
        ("New Delhi GPO", "New Delhi"),
        ("Peddakotla B.O", "Peddakotla"),
        ("Bangalore H.O", "Bangalore"),
        ("Industrial Complex Dundahera S.O.", "Industrial Complex Dundahera"),
        ("Bengaluru G.P.O.", "Bengaluru"),
        ("Gandhi Bazar SO Amritsar", "Gandhi Bazar"),  # the type, then the town it reports to
        ("Old Town S.O (Khorda)", "Old Town"),
        ("Sohna", "Sohna"),
        ("SO", "SO"),  # nothing left: keep the name
        ("Swaraj Dweep SO.", "Swaraj Dweep"),
        ("Chinchvan B. O.", "Chinchvan"),
        ("Hetimpur S O", "Hetimpur"),
        ("Vidyanagar S.O(Ballari)", "Vidyanagar"),
        ("Mahua (Ambah So)B.O", "Mahua"),
        ("Kalimpong MDG", "Kalimpong"),
        ("Lunglei M.D.G", "Lunglei"),
        ("EGMORE MDO", "EGMORE"),
        ("Pattanagere P.O", "Pattanagere"),
        ("PRAYAGRAJ HPO", "PRAYAGRAJ"),
        ("Mavdi NDTSO", "Mavdi"),
        ("Dhoraji DG ND TSO", "Dhoraji DG"),
        ("DEVGARH D.S.O", "DEVGARH"),
        ("Ambada EB.O", "Ambada"),
        ("Baramuri Sub Post Office", "Baramuri"),
        ("Goalpara Head Post Office", "Goalpara"),
        ("Tiruvarur Central University", "Tiruvarur Central University"),
        ("Koramangala VI Bk S.O", "Koramangala VI Bk"),
    ],
)
def test_post_office_area_names(name, area):
    assert rules.office_area_name(name) == area


@pytest.mark.parametrize(
    ("name", "base", "expected"),
    [
        ("East Los Angeles", "Los Angeles", True),
        ("North Las Vegas", "las vegas", True),
        ("Los Angeles", "Los Angeles", False),  # the same name doesn't extend itself
        ("Paradise", "Las Vegas", False),
        ("Losa Angeles", "Los Angeles", False),  # whole words only
        ("East Los", "", False),
    ],
)
def test_a_name_extends_another(name, base, expected):
    assert rules.extends(name, base) is expected
