"""Labels in other languages than English, over packs with names tables (docs/naming.md, "Labels"):
each contested water has every language's own name for it, a label is written as its script is, and
its parts say what it is made of."""

import pytest
from e2e_kit import named_packs

WATERS = {
    "Lake Ontario": (43.6, -78.0),
    "Sea of Japan (East Sea)": (40.0, 135.0),
    "Persian Gulf (Arabian Gulf)": (27.0, 51.5),
    "Gulf of Mexico": (25.0, -90.0),
}


@pytest.fixture(scope="module")
def geo():
    from placewise.engine import Geocoder

    return Geocoder(packs=named_packs())


@pytest.mark.parametrize(
    ("water", "names"),
    [
        ("Lake Ontario", {"fr": "lac Ontario", "ja": "オンタリオ湖", "zh-Hans": "安大略湖"}),
        ("Sea of Japan (East Sea)", {"ja": "日本海", "ko": "동해"}),
        ("Persian Gulf (Arabian Gulf)", {"ar": "الخليج العربي", "fa": "خلیج فارس"}),
        ("Gulf of Mexico", {"fr": "golfe du Mexique", "ja": "メキシコ湾"}),
    ],
)
def test_a_contested_water_has_each_languages_own_name(geo, water, names):
    place = geo.lookup(*WATERS[water], languages=["en"]).water.place
    assert place.name == place.name_en == water
    for tag, name in names.items():
        r = geo.lookup(*WATERS[water], languages=[tag])
        assert (r.water.place.name, r.water.place.name_en) == (name, water)
        # no English word leads another language's name
        assert r.label == name and [(p.field, p.name) for p in r.label_parts] == [("water", name)]


def test_a_views_own_name_for_a_water_is_not_replaced(geo):
    gulf = WATERS["Gulf of Mexico"]
    for tag in ("en", "fr", "ja"):
        r = geo.lookup(*gulf, worldview="US", languages=[tag])
        assert r.water.place.name == "Gulf of America", tag


def test_chinese_and_japanese_labels_run_from_the_largest_place(geo):
    tokyo = geo.lookup(35.69, 139.70, languages=["ja"])
    assert tokyo.label == "日本東京都"
    assert [p.field for p in tokyo.label_parts] == ["locality", "country"]
    beijing = geo.lookup(39.9042, 116.4074, languages=["zh-Hans"])
    assert beijing.label == "中国北京市"
    assert geo.lookup(35.69, 139.70, languages=["ko"]).label.endswith(", 일본")  # commas elsewhere


def test_ground_only_a_disputed_area_names_is_labelled_with_it(geo):
    r = geo.lookup(15.15, 117.76)
    assert (r.label, r.country, r.disputed.name) == ("Scarborough Shoal", None, "Scarborough Shoal")


@pytest.mark.parametrize("languages", [["en"], ["zh-Hans"], ["uk", "ru"]], ids=lambda v: v[0])
@pytest.mark.parametrize("worldview", [None, "CN", "RU"], ids=str)
def test_search_says_what_a_lookup_at_its_point_says_of_a_dispute(geo, languages, worldview):
    flagged = 0
    for q in ("Simferopol", "Taipei", "Srinagar", "Stanley", "Toronto"):
        e = geo.find(q, limit=1, worldview=worldview, languages=languages)[0]
        r = geo.lookup(e.point.lat, e.point.lon, worldview=worldview, languages=languages)
        assert e.disputed == r.disputed, q
        flagged += e.disputed is not None
    assert flagged >= 3
