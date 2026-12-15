"""The language policy dataset (placewise-data datasets/languages) against the real world pack: every
subdivision id is one of the pack's admin-1 units of that country, every disputed area and
non-ISO unit has its entry, every view named is the pack's; and the cases placewise#14's
acceptance lists read as curated. Skipped without the world pack or a placewise-data checkout."""

from functools import cache

import pytest
from e2e_kit import require_packs

from packbuild import datasets, languages


@cache
def _dataset():
    if not datasets.path(languages.FOLDER, "world.json").is_file():
        pytest.skip(f"no language policy at {datasets.path(languages.FOLDER)}")
    return languages.load("world"), languages.load_countries()


def test_the_dataset_is_valid_against_the_world_pack():
    world, countries = _dataset()
    (path,) = require_packs("world")
    assert languages.check(world, countries, **languages.world_pack_ids(path)) == []


@pytest.mark.parametrize(
    ("country", "admin1", "expected"),
    [
        ("CN", None, ("zh-Hans",)),
        ("HK", None, ("zh-Hant-HK", "en")),
        ("MO", None, ("zh-Hant-MO", "pt")),
        ("TW", None, ("zh-Hant-TW",)),
        ("BE", "iso:BE-VAN", ("nl",)),
        ("BE", "iso:BE-WNA", ("fr",)),
        ("BE", "iso:BE-BRU", ("fr", "nl")),
        ("CH", "iso:CH-TI", ("it",)),
        ("CH", "iso:CH-GR", ("de", "rm", "it")),
        ("CA", "iso:CA-QC", ("fr",)),
        ("CA", "iso:CA-ON", ("en", "fr")),
        ("ES", "iso:ES-B", ("ca", "es")),
        ("ES", "iso:ES-SS", ("eu", "es")),
        ("ES", "iso:ES-PO", ("gl", "es")),
        ("ES", "iso:ES-M", ("es",)),
        ("IN", "iso:IN-TN", ("ta", "en")),
        ("IN", "iso:IN-UP", ("hi", "en", "ur")),
        ("IN", "iso:IN-KA", ("kn", "en")),
        ("JP", None, ("ja",)),
        ("KR", None, ("ko",)),
        ("RU", None, ("ru",)),
        ("RU", "iso:RU-TA", ("ru", "tt")),
        ("SA", None, ("ar",)),
        ("EG", None, ("ar",)),
    ],
)
def test_curated_cases(country, admin1, expected):
    policy = languages.Policy(*_dataset())
    assert policy.languages(country, admin1) == expected


def test_special_administrative_regions_and_taiwan_are_their_own_entries():
    world, _ = _dataset()
    for code in ("HK", "MO", "TW"):
        entry = world["countries"][code]
        assert entry["languages"] != world["countries"]["CN"]["languages"]
        assert entry["alternates"] == {entry["languages"][0]: ["zh-Hans"]}  # mainland readers


def test_disputed_areas_follow_the_de_facto_list_and_name_their_views():
    policy = languages.Policy(*_dataset())
    assert policy.languages("IN", area="area:Arunachal Pradesh") == ("en", "hi")
    assert policy.languages("IN", area="area:Arunachal Pradesh", view="CN") == ("zh-Hans",)
    assert policy.languages("RU", area="area:Kuril Is.", view="JP") == ("ja",)
    assert policy.languages("RU", area="area:Crimea")[0] == "ru"
    assert policy.languages("RU", area="area:Crimea", view="UA")[0] == "uk"
