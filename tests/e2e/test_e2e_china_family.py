"""The China family's boundaries end to end (#24): points on both sides of Shenzhen-Hong Kong and
Zhuhai-Macao, Kinmen and Matsu off Fujian, Taipei, and the areas China holds that other countries
claim, each with what the default view, CN and TW answer. Public places only, a kilometre or more
from the boundary.

- CN reports Hong Kong, Macao and Taiwan as China's admin-1 units (decisions 0004, 0005, 0006).
- TW (0051, the maintainer's rule of 2026-12-16) answers de facto everywhere outside Taiwan and
  names the country "People's Republic of China" (中華人民共和國 in Traditional Chinese) where
  other views say China; China's admin-1 units keep their names.
- TW keeps the ROC's claims (0051, endorsed by the maintainer on 2026-12-17): the Paracels and the
  Spratlys (Taiping Island included) answer Taiwan / Kaohsiung, the Diaoyutai Islands Taiwan /
  Yilan, flagged with their own records (0032, 0029) under the names TW gives them.
- Under CN, Taiwan, Hong Kong and Macao, China's admin-1 units, carry those places' names in every
  language (臺灣, 香港, 澳門 with zh-Hant), as Fujian and Guangdong do.
- A view that merges a territory moves its country and admin-1 only (0055): under CN a Hong Kong,
  Macao or Taiwan point keeps the city and locality the default view answers, on both sides of the
  Shenzhen and Zhuhai boundaries.

Run over the world pack alone and with the China family's packs (chn, hkg, twn) where built; the
Traditional Chinese name needs a schema-3 world pack with names tables ($E2E_NAMES_PACKS_DIR, as
test_e2e_local_names).
"""

import os
from functools import cache
from pathlib import Path

import pytest
from e2e_kit import geocoder, packs_dirs, require_packs

from placewise.constants import worldviews as wv_const
from placewise.packs import open_pack

PRC = "People's Republic of China"
PRC_HANT = "中華人民共和國"

# name, (lat, lon), default answer (cc, admin1 id or None, label suffix), CN answer (cc, admin1 id,
# label suffix); TW answers de facto: the default answer, "China" named PRC
POINTS = [
    # Shenzhen-Hong Kong
    (
        "Shenzhen, Futian",
        (22.5410, 114.0550),
        ("CN", "iso:CN-GD", "Guangdong, China"),
        ("CN", "iso:CN-GD", "Guangdong, China"),
    ),
    (
        "Shenzhen, Lok Ma Chau crossing",
        (22.5300, 114.0600),
        ("CN", "iso:CN-GD", "Guangdong, China"),
        ("CN", "iso:CN-GD", "Guangdong, China"),
    ),
    (
        "Hong Kong, Sheung Shui",
        (22.5010, 114.1280),
        ("HK", None, "Hong Kong"),
        ("CN", "iso:CN-HK", "Hong Kong, China"),
    ),
    (
        "Hong Kong, Lo Wu",
        (22.5290, 114.1130),
        ("HK", None, "Hong Kong"),
        ("CN", "iso:CN-HK", "Hong Kong, China"),
    ),
    (
        "Hong Kong, Mong Kok",
        (22.3193, 114.1694),
        ("HK", None, "Hong Kong"),
        ("CN", "iso:CN-HK", "Hong Kong, China"),
    ),
    # Zhuhai-Macao
    (
        "Zhuhai, Gongbei",
        (22.2210, 113.5460),
        ("CN", "iso:CN-GD", "Guangdong, China"),
        ("CN", "iso:CN-GD", "Guangdong, China"),
    ),
    (
        "Zhuhai, Hengqin",
        (22.1240, 113.5200),
        ("CN", "iso:CN-GD", "Guangdong, China"),
        ("CN", "iso:CN-GD", "Guangdong, China"),
    ),
    ("Macao, peninsula", (22.1987, 113.5439), ("MO", None, "Macao"), ("CN", "iso:CN-MO", "Macao, China")),
    ("Macao, Taipa", (22.1560, 113.5560), ("MO", None, "Macao"), ("CN", "iso:CN-MO", "Macao, China")),
    # Fujian and the islands off it (0004)
    (
        "Xiamen",
        (24.4798, 118.0894),
        ("CN", "iso:CN-FJ", "Fujian, China"),
        ("CN", "iso:CN-FJ", "Fujian, China"),
    ),
    (
        "Kinmen, Jincheng",
        (24.4300, 118.3200),
        ("TW", "iso:TW-KIN", "Taiwan"),
        ("CN", "iso:CN-FJ", "Fujian, China"),
    ),
    (
        "Fuzhou",
        (26.0745, 119.2965),
        ("CN", "iso:CN-FJ", "Fujian, China"),
        ("CN", "iso:CN-FJ", "Fujian, China"),
    ),
    (
        "Matsu, Nangan",
        (26.1597, 119.9497),
        ("TW", "iso:TW-LIE", "Taiwan"),
        ("CN", "iso:CN-FJ", "Fujian, China"),
    ),
    ("Taipei", (25.0330, 121.5654), ("TW", "iso:TW-TPE", "Taiwan"), ("CN", "iso:CN-TW", "Taiwan, China")),
    ("Beijing", (39.9042, 116.4074), ("CN", "iso:CN-BJ", "China"), ("CN", "iso:CN-BJ", "China")),
]
# areas China holds that India claims: TW answers them de facto, China named PRC (0051), flagged
HELD = [
    ("Aksai Chin", (35.2, 79.4), "0010"),
    ("Shaksgam", (36.05, 76.6), "0010"),
]
# the ROC's claims TW keeps (0051): name, point, the island group's record, its admin-1 and name
# under TW
TW_VIEW = "0051"
ROC_CLAIMS = [
    ("Woody Island, Paracels", (16.8340, 112.3380), "0032", "iso:TW-KHH", "Xisha Islands"),
    ("Taiping Island, Spratlys", (10.3770, 114.3660), "0032", "iso:TW-KHH", "Nansha Islands"),
    ("Uotsuri, Senkaku/Diaoyu", (25.7430, 123.4730), "0029", "iso:TW-ILA", "Diaoyutai Islands"),
]
PACK_SETS = [("world",), ("world", "chn", "hkg", "twn")]


@cache
def _geo(packs):
    require_packs(*packs)
    [world] = require_packs("world")
    if wv_const.WORLDVIEWS not in open_pack(world):
        pytest.skip("the world pack predates its worldviews layer: rebuild it (python -m packbuild.world)")
    return geocoder(*packs)


@cache
def _draws_matsu():
    [world] = require_packs("world")
    return "iso:TW-LIE" in set(open_pack(world)["admin1"].column("id"))


def _needs(name):
    if name.startswith("Matsu") and not _draws_matsu():
        pytest.skip("the world pack predates Matsu: rebuild it with --twn-pack (packbuild.offshore_islands)")


def _lookup(geo, point, view):
    kwargs = {"languages": ["en"]}
    if view is not None:
        kwargs["worldview"] = view
    return geo.lookup(*point, **kwargs)


def _check(r, answer, name, view):
    cc, admin1, suffix = answer
    assert r.cc == cc, (name, view, r.label)
    if admin1 is not None:
        assert r.admin1.id == admin1, (name, view, r.admin1)
    assert r.label.endswith(suffix), (name, view, r.label)


@pytest.mark.parametrize("packs", PACK_SETS, ids=["+".join(p) for p in PACK_SETS])
@pytest.mark.parametrize(("name", "point", "default", "cn"), POINTS, ids=[p[0] for p in POINTS])
def test_each_side_under_the_default_and_cn_views(packs, name, point, default, cn):
    geo = _geo(packs)
    _needs(name)
    _check(_lookup(geo, point, None), default, name, "default")
    r = _lookup(geo, point, "CN")
    _check(r, cn, name, "CN")
    assert r.country.name == "China", (name, r.country)


def _places(r):
    return tuple(None if p is None else p.id for p in (r.city, r.locality, r.sublocality))


@pytest.mark.parametrize("packs", PACK_SETS, ids=["+".join(p) for p in PACK_SETS])
def test_cn_keeps_the_city_the_default_view_answers(packs):
    """0055, over the boundaries: a grid across Shenzhen-Hong Kong and Zhuhai-Macao, and POINTS."""
    geo = _geo(packs)
    grid = [(22.46 + i * 0.008, 114.0 + j * 0.025) for i in range(14) for j in range(10)]
    grid += [(22.12 + i * 0.01, 113.51 + j * 0.01) for i in range(13) for j in range(8)]
    points = [*grid, *(p[1] for p in POINTS)]
    lat, lon = [p[0] for p in points], [p[1] for p in points]
    default = geo.lookup_many(lat, lon, languages=["en"])
    cn = geo.lookup_many(lat, lon, languages=["en"], worldview="CN")
    assert {r.cc for r in default if r.country} >= {"CN", "HK", "MO", "TW"}
    for point, a, b in zip(points, default, cn, strict=True):
        assert _places(a) == _places(b), (point, a.label, b.label)
    by_name = {p[0]: r for p, r in zip(POINTS, cn[len(grid) :], strict=True)}
    assert by_name["Hong Kong, Sheung Shui"].label == "Fanling, Hong Kong, China"
    assert by_name["Shenzhen, Futian"].city.name == "Shenzhen"


def test_an_area_under_cn_agrees_with_its_points():
    geo = _geo(("world",))
    for name, (lat, lon), _, _ in POINTS:
        d = 0.002
        area = geo.lookup_area(lat - d, lon - d, lat + d, lon + d, worldview="CN", languages=["en"])
        corners = [geo.lookup(lat + a, lon + b, worldview="CN") for a in (-d, 0, d) for b in (-d, 0, d)]
        for field in ("country", "admin1", "city", "locality"):
            if field not in area.straddles:
                got = getattr(area.result, field)
                theirs = {p and p.id for p in (getattr(r, field) for r in corners)}
                assert theirs == {got and got.id}, (name, field)


@pytest.mark.parametrize("packs", PACK_SETS, ids=["+".join(p) for p in PACK_SETS])
@pytest.mark.parametrize(("name", "point", "default", "cn"), POINTS, ids=[p[0] for p in POINTS])
def test_tw_is_de_facto_with_china_named_the_prc(packs, name, point, default, cn):
    """Under TW each point answers what the default view does (de facto), except that China is
    named "People's Republic of China": same country, admin-1 and disputed flag."""
    geo = _geo(packs)
    _needs(name)
    base, tw = _lookup(geo, point, None), _lookup(geo, point, "TW")
    assert (tw.cc, tw.admin1.id) == (base.cc, base.admin1.id), name
    assert (tw.disputed is None) == (base.disputed is None), name
    if base.cc == "CN":
        assert tw.country.name == PRC and tw.label == base.label.removesuffix("China") + PRC, tw.label
    else:
        assert tw.country.name == base.country.name and tw.label == base.label, tw.label


@pytest.mark.parametrize(("name", "point", "decision"), HELD, ids=[p[0] for p in HELD])
def test_areas_china_holds_are_china_under_tw(name, point, decision):
    """The re-check of #24's note: Aksai Chin and Shaksgam once answered a PRC unit labelled
    Taiwan under TW; under 0051 they answer China, named the PRC, flagged as before."""
    geo = _geo(("world",))
    for view, country in ((None, "China"), ("CN", "China"), ("TW", PRC)):
        r = _lookup(geo, point, view)
        assert (r.cc, r.country.name) == ("CN", country), (name, view)
        assert "Taiwan" not in r.label, (name, view, r.label)
        assert r.disputed is not None and r.disputed.decision == decision, (name, view)


@pytest.mark.parametrize(
    ("name", "point", "decision", "admin1", "area"), ROC_CLAIMS, ids=[p[0] for p in ROC_CLAIMS]
)
def test_tw_keeps_the_rocs_claims(name, point, decision, admin1, area):
    """0051's exceptions to de facto: under TW the island groups the ROC claims in practice
    answer Taiwan, flagged in every view with the group's own record."""
    geo = _geo(("world",))
    r = _lookup(geo, point, "TW")
    assert (r.cc, r.admin1.id, r.country.name) == ("TW", admin1, "Taiwan"), (TW_VIEW, name, r.label)
    assert r.disputed is not None and (r.disputed.decision, r.disputed.name) == (decision, area), name
    for view in (None, "CN"):
        r = _lookup(geo, point, view)
        assert r.cc != "TW", (TW_VIEW, name, view, r.label)
        assert r.disputed is not None and r.disputed.decision == decision, (name, view)


@cache
def _names_geo():
    from placewise.engine import Geocoder

    env = os.environ.get("E2E_NAMES_PACKS_DIR")
    root = Path(env) if env else packs_dirs()[0]
    packs = [open_pack(p) for p in sorted(root.glob("*.pw"))]
    world = next((p for p in packs if p.name == "world"), None)
    if world is None or not world.manifest.get("names"):
        pytest.skip(f"no world pack with names tables in {root}")
    return Geocoder(packs=[world, *(p for p in packs if p is not world)])


@pytest.mark.parametrize("languages", [["zh-Hant"], ["zh-Hant-TW"]], ids=["zh-Hant", "zh-Hant-TW"])
def test_tw_names_china_the_prc_in_traditional_chinese(languages):
    geo = _names_geo()
    for _, point, default, _ in POINTS:
        if default[0] != "CN":
            continue
        r = geo.lookup(*point, worldview="TW", languages=languages)
        assert r.country.name == PRC_HANT and r.label.endswith(PRC_HANT), r.label
        assert geo.lookup(*point, languages=languages).country.name != PRC_HANT


# CN's admin-1 units named as a country: the point, the unit, its Traditional Chinese name
CN_UNITS = [
    ("Taipei", (25.0330, 121.5654), "iso:CN-TW", "iso:TW"),
    ("Hong Kong, Mong Kok", (22.3193, 114.1694), "iso:CN-HK", "iso:HK"),
    ("Macao, peninsula", (22.1987, 113.5439), "iso:CN-MO", "iso:MO"),
]


@pytest.mark.parametrize(("name", "point", "unit", "country"), CN_UNITS, ids=[u[0] for u in CN_UNITS])
def test_cn_units_named_as_a_country_take_its_names(name, point, unit, country):
    """Under CN, Taiwan's, Hong Kong's and Macao's admin-1 unit has the place's names in every
    language, the same as the default view's country: not the English name whatever the
    languages asked (#24)."""
    geo = _names_geo()
    for languages in (["zh-Hant"], ["zh-Hans"], ["en"]):
        own = geo.lookup(*point, languages=languages).country
        assert own.id == country, (name, own)
        r = geo.lookup(*point, worldview="CN", languages=languages)
        assert r.admin1.id == unit and r.admin1.name == own.name, (name, languages, r.admin1, own.name)
        assert r.admin1.name_en == own.name_en, (name, languages, r.admin1)
