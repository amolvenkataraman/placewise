"""Per-view expectations for every Sandbox quick-link point (the v0.3.0 plan, Track E), on the
world and world-water packs: per view, the country and its name (China is the People's Republic of
China under TW, 0051), admin-1, admin-2, the disputed area's name and the decision governing it,
and the water body's name. EXPECTED (worldview_quicklinks.json) gives
the de facto answer of each point and, per view, only what differs from it; every other view must
answer as de facto. Every contested answer names a decision of placewise-data's register.

A point whose answer depends on what the world pack draws has one entry per kind of world
(VARIANTS): Matsu answers Taiwan / Lienchiang only where the world pack carries Lienchiang's
admin-1 (`iso:TW-LIE`, packbuild.offshore_islands, from data 2026.12); over an older world it is
`"<name> (world without iso:TW-LIE)"`.

Regenerate after a reviewed change to the worldview tables (then read the diff); entries of the
other kind of world are kept:
    uv run python tests/e2e/test_e2e_worldview_quicklinks.py
"""

import json
from functools import cache
from pathlib import Path

import pytest

FILE = Path(__file__).with_name("worldview_quicklinks.json")

POINTS = {
    # South Asia
    "Srinagar (Kashmir, Indian-held)": (34.0837, 74.7973),
    "Muzaffarabad (Kashmir, Pakistani-held)": (34.3700, 73.4711),
    "Gilgit (Kashmir, Pakistani-held)": (35.9208, 74.3089),
    "Aksai Chin": (35.2, 79.4),
    "Shaksgam Valley": (36.05, 76.6),
    "Siachen Glacier": (35.42, 77.11),
    "Tawang (Arunachal Pradesh)": (27.5860, 91.8594),
    "Kalapani": (30.2167, 80.9900),
    "Lipulekh Pass": (30.234, 81.028),
    "Doklam": (27.30, 88.93),
    "New Delhi (India PIN/LGD)": (28.6139, 77.2090),
    # China, the SARs, Taiwan and the seas
    "Shenzhen": (22.5431, 114.0579),
    "Hong Kong": (22.2793, 114.1628),
    "Zhuhai": (22.2707, 113.5767),
    "Macau": (22.1987, 113.5439),
    "Taipei": (25.0330, 121.5654),
    "Kinmen": (24.4300, 118.3200),
    "Matsu (Nangan)": (26.1597, 119.9497),
    "Spratly Islands (Itu Aba)": (10.3770, 114.3650),
    "Paracel Islands (Woody Island)": (16.8340, 112.3380),
    "Scarborough Shoal": (15.1500, 117.7600),
    "Senkaku / Diaoyu Islands": (25.7450, 123.4700),
    "Dokdo / Takeshima": (37.2417, 131.8667),
    "Kuril Islands (Iturup)": (45.2270, 147.8790),
    "Sea of Japan / East Sea": (40.0, 135.0),
    # Europe, the Middle East, Africa
    "Simferopol (Crimea)": (44.9521, 34.1024),
    "Donetsk (occupied Ukraine)": (48.0159, 37.8029),
    "Mariupol (occupied Ukraine)": (47.0971, 37.5434),
    "Pristina (Kosovo)": (42.6629, 21.1655),
    "Kyrenia (Northern Cyprus)": (35.3364, 33.3192),
    "Cyprus Green Line (UN buffer zone)": (35.1500, 33.2700),
    "Tiraspol (Transnistria)": (46.8403, 29.6433),
    "Sukhumi (Abkhazia)": (43.0015, 41.0234),
    "Tskhinvali (South Ossetia)": (42.2276, 43.9686),
    "Katzrin (Golan Heights)": (32.9930, 35.6910),
    "Ramallah (West Bank)": (31.9038, 35.2034),
    "East Jerusalem (Old City)": (31.7780, 35.2350),
    "Gaza": (31.5017, 34.4668),
    "Laayoune (Western Sahara)": (27.1536, -13.2033),
    "Hargeisa (Somaliland)": (9.5600, 44.0650),
    "Hala'ib Triangle": (22.2200, 36.3000),
    "Bir Tawil": (21.8700, 33.7500),
    "Abyei": (9.6000, 28.4300),
    "Ilemi Triangle": (4.9000, 35.3000),
    "Persian / Arabian Gulf": (27.0, 51.5),
    # the Americas and oddities
    "Stanley (Falklands / Malvinas)": (-51.6938, -57.8573),
    "Essequibo": (6.0, -59.5),
    "Point Roberts": (48.9850, -123.0600),
    "Northwest Angle": (49.3500, -95.0700),
    "Baarle": (51.4400, 4.9300),
    "Taveuni (antimeridian, Fiji)": (-16.8000, 179.9800),
    "Kiritimati (antimeridian, Kiribati)": (1.8700, -157.4000),
    "North Pole": (89.9, 0.0),
    "South Pole": (-89.9, 0.0),
    "Nautical time zones (central Pacific)": (0.0, -160.0),
    "San Francisco (US ZIP and metro)": (37.7749, -122.4194),
    "Toronto (Canada CMA)": (43.6532, -79.3832),
    # waters around the mainland US
    "Gulf of Mexico / America": (25.0, -90.0),
    "Lake Ontario (US side)": (43.6000, -77.5000),
    "Lake Ontario (Canadian side)": (43.6000, -79.0000),
    "Salish Sea": (48.5000, -123.0000),
    "Gulf of Maine": (43.0000, -68.5000),
}


# point -> the world pack's admin-1 id its answer depends on
VARIANTS = {"Matsu (Nangan)": "iso:TW-LIE"}


@cache
def _admin1_ids():
    from e2e_kit import require_packs

    from placewise.packs import open_pack

    return frozenset(open_pack(require_packs("world")[0])["admin1"].column("id"))


def key(name):
    """The expectation's key for point `name` over the world pack in use."""
    needs = VARIANTS.get(name)
    return name if needs is None or needs in _admin1_ids() else f"{name} (world without {needs})"


@cache
def _geo():
    from e2e_kit import geocoder

    return geocoder("world", "world-water")


def answer(r):
    """What a view decides of a Result, as EXPECTED records it."""
    d = r.disputed
    return {
        "country": r.country.id if r.country else None,
        "country_name": r.country.name if r.country else None,
        "admin1": r.admin1.id if r.admin1 else None,
        "admin2": r.admin2.id if r.admin2 else None,
        "disputed": [d.name, d.decision] if d else None,
        "water": r.water.place.name if r.water else None,
        "decision": r.sources.get("worldview", "").rpartition(":")[2] or None,
    }


def views():
    return sorted(v.upper() for v in _geo().admin.worldviews.available)


def answers(point):
    """{"de_facto": answer, view: the fields that differ}, for every view."""
    geo = _geo()
    base = answer(geo.lookup(*point))
    out = {"de_facto": base}
    for view in views():
        a = answer(geo.lookup(*point, worldview=view))
        diff = {k: v for k, v in a.items() if v != base[k]}
        if diff:
            out[view] = diff
    return out


def _order(k):
    """POINTS' order, a point's variants beside it."""
    names = list(POINTS)
    base = k.partition(" (world without ")[0]
    return (names.index(base) if base in names else len(names), k)


@cache
def _expected():
    return json.loads(FILE.read_text(encoding="utf-8"))


def test_every_point_has_expectations():
    variants = {f"{n} (world without {i})" for n, i in VARIANTS.items()}
    assert set(_expected()) - variants == set(POINTS)


@pytest.mark.parametrize("name", list(POINTS))
def test_quicklink_per_view(name):
    assert answers(POINTS[name]) == _expected()[key(name)]


def test_every_contested_answer_names_a_decision():
    for name, per_view in _expected().items():
        base = per_view["de_facto"]
        for view, diff in per_view.items():
            a = {**base, **diff}
            if a["disputed"] is not None:
                assert a["disputed"][1], (name, view)
            if view != "de_facto" and {"country", "admin1", "admin2"} & set(diff):
                assert a["decision"], (name, view)


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    have = json.loads(FILE.read_text(encoding="utf-8")) if FILE.is_file() else {}
    fresh = {key(n): answers(p) for n, p in POINTS.items()}
    other = {
        k: v for k, v in have.items() if k not in fresh and k.partition(" (world without ")[0] in VARIANTS
    }
    other.update({n: have[n] for n in VARIANTS if n in have and n not in fresh})
    FILE.write_text(
        json.dumps(
            dict(sorted({**other, **fresh}.items(), key=lambda kv: _order(kv[0]))),
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {FILE}")
