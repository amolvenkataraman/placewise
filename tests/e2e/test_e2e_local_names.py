"""Names in local languages (#14) over real packs with names tables: for a fixed list of places in
each case of the language policy (CN, HK, MO, TW, BE, CH, CA-QC, India's states, JP, KR, RU and
the Arab world), `name` by default and with explicit language lists, and `name_en`. Every place
of a lookup is named in the languages of the point's admin 1 (else country), so a country's name
depends on where it is seen from: India is ಭಾರತ from Bengaluru and இந்தியா from Chennai
(docs/naming.md, "A point's languages").

The packs are schema-3 `.pw` files built with names (`packbuild.pack3 convert --names`, and the
names packs of `packbuild.localnames packs`), found in $E2E_NAMES_PACKS_DIR (else $E2E_PACKS_DIR).
The test is skipped when no `world` pack there has names tables. The strings are the sources'
(docs/naming.md, "Where names come from"); a data release that changes one updates it here.
"""

import os
from functools import cache
from pathlib import Path

import pytest

ENV = "E2E_NAMES_PACKS_DIR"


@cache
def _packs():
    from e2e_kit import packs_dirs

    from placewise.packs import open_pack

    root = Path(os.environ[ENV]) if os.environ.get(ENV) else packs_dirs()[0]
    packs = [open_pack(p) for p in sorted(root.glob("*.pw"))]
    world = next((p for p in packs if p.name == "world"), None)
    if world is None or not world.manifest.get("names"):
        pytest.skip(f"no world pack with names tables in {root}")
    return [world, *(p for p in packs if p is not world)]  # the world pack first


@cache
def _geocoder(regions=()):
    from placewise.engine import Geocoder
    from placewise.model.settings import NameSettings, Settings

    return Geocoder(packs=_packs(), settings=Settings(names=NameSettings(regions=dict(regions))))


BEIJING, LHASA = (39.9087, 116.3975), (29.6525, 91.1721)
HONG_KONG, MACAO, TAIPEI = (22.2819, 114.1582), (22.1937, 113.5399), (25.0340, 121.5645)
ANTWERP, BRUSSELS = (51.2194, 4.4025), (50.8467, 4.3525)
LUGANO, CHUR, GENEVA = (46.0037, 8.9511), (46.8508, 9.5320), (46.2044, 6.1432)
MONTREAL = (45.5017, -73.5673)
CHENNAI, BENGALURU, MUMBAI = (13.0827, 80.2707), (12.9716, 77.5946), (19.0760, 72.8777)
TOKYO, OSAKA, SEOUL = (35.6938, 139.7034), (34.6937, 135.5023), (37.5665, 126.9780)
MOSCOW, KAZAN = (55.7558, 37.6173), (55.7963, 49.1088)
RIYADH, CAIRO, DUBAI, CASABLANCA = (
    (24.7136, 46.6753),
    (30.0444, 31.2357),
    (25.2048, 55.2708),
    (33.5731, -7.5898),
)

# case, (lat, lon), field, name by default, {languages: name}, name_en
CASES = [
    ("CN", BEIJING, "city", "北京市", {("en",): "Beijing", ("fr",): "Pékin", ("ta",): "பெய்ஜிங்"}, "Beijing"),
    ("CN", BEIJING, "country", "中国", {("en",): "China", ("fr",): "Chine"}, "China"),
    ("CN Tibet", LHASA, "city", "ལྷ་ས།", {("en",): "Lhasa"}, "Lhasa"),
    ("CN Tibet", LHASA, "admin1", "བོད་རང་སྐྱོང་ལྗོངས།", {("en",): "Tibet"}, "Tibet"),
    ("HK", HONG_KONG, "country", "香港", {("en",): "Hong Kong", ("zh-Hans",): "香港"}, "Hong Kong"),
    ("HK", HONG_KONG, "admin1", "中西區", {("zh-Hans",): "中西区"}, "Central and Western District"),
    ("MO", MACAO, "country", "澳門", {("en",): "Macao", ("zh-Hans",): "澳门"}, "Macao"),
    ("TW", TAIPEI, "city", "臺北", {("en",): "Taipei", ("zh-Hans",): "台北市"}, "Taipei"),
    ("TW", TAIPEI, "country", "台灣", {("en",): "Taiwan", ("zh-Hans",): "台湾", ("fr",): "Taïwan"}, "Taiwan"),
    ("BE Flanders", ANTWERP, "city", "Antwerpen", {("en",): "Antwerp"}, "Antwerp"),
    ("BE Brussels", BRUSSELS, "city", "Bruxelles", {("en",): "Brussels", ("fr",): "Bruxelles"}, "Brussels"),
    ("BE", ANTWERP, "country", "België", {("en",): "Belgium", ("fr",): "Belgique"}, "Belgium"),
    ("BE Brussels", BRUSSELS, "country", "Belgique", {("nl",): "België"}, "Belgium"),
    ("CH Ticino", LUGANO, "admin1", "Canton Ticino", {("en",): "Ticino"}, "Ticino"),
    ("CH Grisons", CHUR, "admin1", "Kanton Graubünden", {("en",): "Graubünden"}, "Graubünden"),
    ("CH Geneva", GENEVA, "city", "Genève", {("en",): "Geneva"}, "Geneva"),
    ("CH Geneva", GENEVA, "country", "Suisse", {("en",): "Switzerland", ("de",): "Schweiz"}, "Switzerland"),
    ("CH Ticino", LUGANO, "country", "Svizzera", {("en",): "Switzerland"}, "Switzerland"),
    ("CA-QC", MONTREAL, "admin1", "Québec", {("en",): "Quebec", ("zh-Hans",): "魁北克省"}, "Quebec"),
    ("IN-TN", CHENNAI, "admin1", "தமிழ்நாடு", {("en",): "Tamil Nadu"}, "Tamil Nadu"),
    ("IN-TN", CHENNAI, "country", "இந்தியா", {("en",): "India", ("hi",): "भारत"}, "India"),
    ("IN-KA", BENGALURU, "country", "ಭಾರತ", {("en",): "India", ("hi",): "भारत"}, "India"),
    ("IN-MH", MUMBAI, "country", "भारत", {("en",): "India"}, "India"),
    ("IN-KA", BENGALURU, "admin1", "ಕರ್ನಾಟಕ", {("en",): "Karnataka", ("ta",): "கருநாடகம்"}, "Karnataka"),
    ("IN-MH", MUMBAI, "admin1", "महाराष्ट्र", {("en",): "Maharashtra"}, "Maharashtra"),
    ("JP", TOKYO, "admin1", "東京都", {("en",): "Tokyo"}, "Tokyo"),
    ("JP", OSAKA, "city", "大阪市", {("en",): "Osaka"}, "Osaka"),
    ("JP", TOKYO, "country", "日本", {("en",): "Japan"}, "Japan"),
    ("KR", SEOUL, "city", "서울특별시", {("en",): "Seoul"}, "Seoul"),
    ("KR", SEOUL, "country", "대한민국", {("en",): "South Korea"}, "South Korea"),
    ("RU", MOSCOW, "city", "Москва", {("en",): "Moscow"}, "Moscow"),
    ("RU Tatarstan", KAZAN, "admin1", "Татарстан", {("en",): "Tatarstan"}, "Tatarstan"),
    ("SA", RIYADH, "city", "الرياض", {("en",): "Riyadh"}, "Riyadh"),
    ("SA", RIYADH, "country", "المملكة العربية السعودية", {("en",): "Saudi Arabia"}, "Saudi Arabia"),
    ("EG", CAIRO, "city", "القاهرة", {("en",): "Cairo"}, "Cairo"),
    ("AE", DUBAI, "admin1", "إمارة دبي", {("en",): "Dubai"}, "Dubai"),
    ("MA", CASABLANCA, "country", "المغرب", {("en",): "Morocco"}, "Morocco"),
]


@pytest.mark.parametrize(("case", "point", "field", "default", "explicit", "english"), CASES)
def test_local_names(case, point, field, default, explicit, english):
    geo = _geocoder()
    place = getattr(geo.lookup(*point), field)
    assert place is not None, f"{case}: no {field}"
    assert place.name == default, case
    assert place.name_en == english, case
    for languages, expected in explicit.items():
        got = getattr(geo.lookup(*point, languages=list(languages)), field)
        assert got.name == expected, f"{case} with {languages}"


def test_an_operators_region_override_comes_before_the_policy():
    """names.regions {"IN-KA": ["ta", "en"]}: Karnataka in Tamil, then English, instead of Kannada."""
    geo = _geocoder((("IN-KA", ("ta", "en")),))
    assert geo.lookup(*BENGALURU).admin1.name == "கருநாடகம்"
    assert _geocoder().lookup(*BENGALURU).admin1.name == "ಕರ್ನಾಟಕ"


# (lat, lon), label by default, label with languages=["en"]
LABELS = [
    (BENGALURU, "ಬೆಂಗಳೂರು, ಕರ್ನಾಟಕ, ಭಾರತ", "Bengaluru, Karnataka, India"),
    (MUMBAI, "मुंबई, महाराष्ट्र, भारत", "Mumbai, Maharashtra, India"),
    (LUGANO, "Lugano, Canton Ticino, Svizzera", "Lugano, Ticino, Switzerland"),
]


@pytest.mark.parametrize(("point", "default", "english"), LABELS)
def test_every_part_of_a_label_is_in_the_points_languages(point, default, english):
    geo = _geocoder()
    found = geo.lookup(*point)
    assert found.label == default
    assert geo.lookup(*point, languages=["en"]).label == english
    # the Places say what the label says
    parts = [p.name for p in (found.city, found.admin1, found.country)]
    assert ", ".join(parts) == default


def test_disputed_ground_keeps_each_places_own_languages():
    """A claimant's admin 1 doesn't rename places by its language: Stanley stays Stanley under AR
    (not "Puerto Argentino"), and Ukraine stays Україна in Crimea under UA."""
    geo = _geocoder()
    stanley = geo.lookup(-51.6938, -57.8573, worldview="AR")
    assert stanley.admin1.id == "iso:AR-V" and stanley.city.name == "Stanley"
    simferopol = geo.lookup(44.9521, 34.1024, worldview="UA")
    assert simferopol.country.name == "Україна"
