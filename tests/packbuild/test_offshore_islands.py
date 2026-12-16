"""packbuild.offshore_islands: Matsu and Kinmen's undrawn islands from the twn pack, on synthetic
layers (the real build is checked by tests/e2e/test_e2e_worldviews.py)."""

import pytest

from packbuild import offshore_islands as oi
from placewise.model import Feature, Outline
from placewise.packs.writer import LayerData


def square(lat, lon, d=0.05):
    return Outline((((lat, lon), (lat, lon + d), (lat + d, lon + d), (lat + d, lon), (lat, lon)),))


KINMEN_NE = square(24.40, 118.30, 0.15)
CHINA = square(23.0, 116.0, 2.0)  # 23-25 N, 116-118 E: the coast, west of Kinmen


def layers():
    countries = LayerData(
        "countries",
        "polygon",
        {"id": ["iso:CN", "iso:TW"], "name": ["China", "Taiwan"], "adm0_a3": ["CHN", "TWN"]},
        ("naturalearth",),
        features=[Feature((CHINA,), {}, "iso:CN"), Feature((square(22, 120, 3), KINMEN_NE), {}, "iso:TW")],
    )
    admin1 = LayerData(
        "admin1",
        "polygon",
        {
            "id": ["iso:CN-FJ", oi.KINMEN],
            "name": ["Fujian", "Kinmen"],
            "country": ["CN", "TW"],
            "code": ["FJ", "KIN"],
            "adm0_a3": ["CHN", "TWN"],
            "adm0_a3_cn": ["CHN", "CHN"],
            "geonames": ["geonames:1811017", "geonames:1678008"],
        },
        ("naturalearth",),
        features=[Feature((CHINA,), {}, "iso:CN-FJ"), Feature((KINMEN_NE,), {}, oi.KINMEN)],
    )
    return countries, admin1


def twn():
    return {
        oi.TWN_LIENCHIANG: (square(26.15, 119.92), square(26.36, 120.47)),
        # Greater Kinmen again (Natural Earth draws it) and Wuqiu, which it does not
        oi.TWN_KINMEN: (square(24.42, 118.32), square(24.98, 119.44)),
    }


def test_matsu_becomes_taiwans_admin1_lienchiang():
    countries, admin1 = oi.add(*layers(), twn())
    i = admin1.columns["id"].index(oi.LIENCHIANG)
    row = {k: v[i] for k, v in admin1.columns.items()}
    assert row == {
        "id": "iso:TW-LIE",
        "name": "Lienchiang",
        "country": "TW",
        "code": "LIE",
        "adm0_a3": "TWN",
        "adm0_a3_cn": "CHN",  # Natural Earth's columns are Kinmen's: the same country in every view
        "geonames": "",
    }
    assert admin1.features[i].outlines == twn()[oi.TWN_LIENCHIANG]
    assert oi.SOURCE in admin1.sources and oi.SOURCE in countries.sources
    taiwan = countries.features[countries.columns["id"].index("iso:TW")]
    assert set(twn()[oi.TWN_LIENCHIANG]) <= set(taiwan.outlines)


def test_only_the_kinmen_islands_natural_earth_lacks_are_added():
    countries, admin1 = oi.add(*layers(), twn())
    wuqiu = twn()[oi.TWN_KINMEN][1]
    assert admin1.features[1].outlines == (KINMEN_NE, wuqiu)
    taiwan = countries.features[1].outlines
    assert wuqiu in taiwan and twn()[oi.TWN_KINMEN][0] not in taiwan
    assert countries.features[0].outlines == (CHINA,)  # China untouched


def test_ground_another_country_holds_is_refused():
    bad = {**twn(), oi.TWN_LIENCHIANG: (square(24.0, 117.0),)}  # inside the China square
    with pytest.raises(ValueError, match="lies in iso:CN's polygon"):
        oi.add(*layers(), bad)


def test_a_natural_earth_that_draws_matsu_is_not_doubled():
    countries, admin1 = oi.add(*layers(), twn())
    with pytest.raises(ValueError, match="already has iso:TW-LIE"):
        oi.add(countries, admin1, twn())
