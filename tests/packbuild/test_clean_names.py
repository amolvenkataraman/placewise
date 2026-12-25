"""packbuild.clean_names: letters lost to a wrong encoding, and a source's word for "no name"."""

import pytest

from packbuild.admin2 import units
from packbuild.clean_names import real, repaired
from packbuild.sources.ind._common import text
from packbuild.sources.parks import tiers


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Parco naturale dellÃ¢Â\x80Â\x99Alta Val Borbera", "Parco naturale dell’Alta Val Borbera"),  # twice
        ("dellâ€™Alta", "dell’Alta"),  # once, as Windows-1252
        ("Ã©cole", "école"),
        ("NDC DHANBADÃ¡", "NDC DHANBAD"),  # a DOS no-break space on top
        ("São Tomé", "São Tomé"),
        ("SÃO PAULO", "SÃO PAULO"),
        ("Ângela", "Ângela"),
        ("AMATLÁN", "AMATLÁN"),
        ("Βέροια", "Βέροια"),
        ("दिल्ली", "दिल्ली"),
    ],
)
def test_utf8_read_as_latin1_is_read_back_and_nothing_else_is_touched(raw, clean):
    assert repaired(raw) == clean


@pytest.mark.parametrize("raw", ["n.a349", "Tbd", "Zemam Out", "", None, "  "])
def test_a_sources_word_for_no_name_is_no_name(raw):
    assert real(raw) == ""


def test_the_readers_use_it():
    assert units._names_first({"es": "n.a349", "en": ""}) == {}
    assert units._names_first({"ar": "أسوان", "en": "Zemam Out"}) == {"ar": "أسوان"}
    assert text("NDC DHANBADÃ¡ \x00") == "NDC DHANBAD"
    assert text("NDC DHANBAD\xa0") == "NDC DHANBAD"  # its post office's row: the id ended in the space
    assert tiers.place_name("Tbd", "Tbd") == "" and tiers.place_name("Tbd", "Mesa Trail") == "Mesa Trail"
    assert tiers.eea_name("Riserva dellÃ¢Â\x80Â\x99Isolotto") == "Riserva dell’Isolotto"
