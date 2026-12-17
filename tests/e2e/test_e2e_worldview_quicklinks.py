"""Per-view expectations for every Sandbox quick-link point (the v0.3.0 plan, Track E and the G3
gate), in worldview_quicklinks.json, which this test and the Sandbox's quick-link spec
(web/sandbox/e2e/quicklinks.spec.ts, CI's sandbox-quicklinks job) both check. Per point:

- `answers`: the de facto answer on the world and world-water packs and, per view, only what
  differs from it (every other view answers as de facto): the country and its name (China is the
  People's Republic of China under TW, 0051), admin-1, admin-2, the disputed area's name and its
  decision, the water body's name, the worldview decision and the English label;
- `decisions`: per view, every decision of placewise-data's register the answer rests on (the
  worldview rule, the disputed area's, and the records of the names it shows: `names.json`,
  `view_only`, `names/overrides.json`), de facto's and each view's whose list differs: each view's
  answer is tied to the (so far proposed) decisions it depends on. Checked against the datasets
  ($PACKBUILD_DATASETS) and the register beside them;
- `names`: the names the answer shows in the languages the view's government uses (its first
  language in `datasets/languages/world.json`) and the answering country's, for de facto and the
  views that differ. They need the names packs (`world-names-*`), which no release carries yet:
  checked only when $E2E_NAMES_PACKS_DIR holds them with the world and world-water packs
  (`names_packs` records the build they were read from), so CI checks the rest.

A point whose answer depends on what the world pack draws has one entry per kind of world
(VARIANTS): Matsu answers Taiwan / Lienchiang only where the world pack carries Lienchiang's
admin-1 (`iso:TW-LIE`, packbuild.offshore_islands, from data 2026.12); over an older world it is
`"<name> (world without iso:TW-LIE)"`.

Regenerate after a reviewed change to the worldview tables or the register (then read the diff);
entries of the other kind of world are kept, and `names` only when $E2E_NAMES_PACKS_DIR is set:
    uv run python tests/e2e/test_e2e_worldview_quicklinks.py
"""

import json
import os
from functools import cache
from pathlib import Path

import pytest

FILE = Path(__file__).with_name("worldview_quicklinks.json")
NAMES_ENV = "E2E_NAMES_PACKS_DIR"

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
VARIANT = " (world without "


@cache
def _admin1_ids(world=None):
    from e2e_kit import require_packs

    from placewise.packs import open_pack

    return frozenset(open_pack(world or require_packs("world")[0])["admin1"].column("id"))


def key(name, world=None):
    """The expectation's key for point `name` over the world pack in use (or `world`)."""
    needs = VARIANTS.get(name)
    return name if needs is None or needs in _admin1_ids(world) else f"{name}{VARIANT}{needs})"


def _names_world():
    return sorted(Path(os.environ[NAMES_ENV]).glob("world-2*"))[0]


@cache
def _geo():
    from e2e_kit import geocoder

    return geocoder("world", "world-water")


def answer(r):
    """What a view decides of a Result, as `answers` records it."""
    d = r.disputed
    return {
        "country": r.country.id if r.country else None,
        "country_name": r.country.name if r.country else None,
        "admin1": r.admin1.id if r.admin1 else None,
        "admin2": r.admin2.id if r.admin2 else None,
        "disputed": [d.name, d.decision] if d else None,
        "water": r.water.place.name if r.water else None,
        "decision": r.sources.get("worldview", "").rpartition(":")[2] or None,
        "label": r.label,
    }


def views():
    return sorted(v.upper() for v in _geo().admin.worldviews.available)


def _results(point, geo=None, languages=("en",)):
    geo = geo or _geo()
    out = {"de_facto": geo.lookup(*point, languages=list(languages))}
    for view in views():
        out[view] = geo.lookup(*point, worldview=view, languages=list(languages))
    return out


def _diff(per_view):
    """{"de_facto": value, view: what differs} of {view: dict}; {view: value} for lists."""
    base = per_view["de_facto"]
    out = {"de_facto": base}
    for view, v in per_view.items():
        if view == "de_facto":
            continue
        if isinstance(base, dict):
            d = {k: x for k, x in v.items() if x != base[k]}
            if d:
                out[view] = d
        elif v != base:
            out[view] = v
    return out


def answers(point):
    """{"de_facto": answer, view: the fields that differ}, for every view."""
    return _diff({v: answer(r) for v, r in _results(point).items()})


@cache
def _data():
    """The worldview tables, name overrides and language policy (None without the datasets)."""
    from packbuild import datasets, worldviews

    root = datasets.root()
    if not (root / "worldviews").is_dir():
        return None
    docs = worldviews.load()
    # place id -> [(decision, the views it holds for; None: every view)]: a country's entry in
    # names.json decides only the views naming it otherwise (China under TW, 0051); a disputed
    # area's or a water body's decides its default name too (a dual name, 0033)
    by_id = {}
    for k, e in docs["names"]["names"].items():
        only = {*e.get("views", {}), *e.get("languages", {})} if e["kind"] == "country" else None
        by_id.setdefault(k, []).append((e["decision"], only))
    for k, e in docs["subdivisions"].get("view_only", {}).items():
        by_id.setdefault(k, []).append((e["decision"], None))
    for o in docs["overrides"]["overrides"]:
        by_id.setdefault(o["id"], []).append((o["decision"], None))
    langs = json.loads((root / "languages" / "world.json").read_text(encoding="utf-8"))["countries"]
    index = root.parent / "decisions" / "index.json"
    register = json.loads(index.read_text(encoding="utf-8")) if index.is_file() else None
    return by_id, langs, register


def _need_data():
    data = _data()
    if data is None:
        pytest.skip("no placewise-data datasets ($PACKBUILD_DATASETS)")
    return data


def view_languages(view, r, langs):
    """The first language of the view's government and of the answering country (BCP-47)."""
    data = _data()
    gov = None
    if view != "de_facto" and data and data[2]:
        gov = data[2].get("view_codes", {}).get(view, {}).get("iso")
    out = []
    for iso in (gov, r.country.codes.get("iso2") if r.country else None):
        tag = langs.get(iso, {}).get("languages", [None])[0] if iso else None
        if tag and tag not in out:
            out.append(tag)
    return out


def decisions(view, r, by_id):
    """The register ids answer `r` under `view` rests on, sorted."""
    a = answer(r)
    ids = {a["decision"], a["disputed"][1] if a["disputed"] else None}
    places = [a["country"], a["admin1"], a["admin2"], r.water.place.id if r.water else None]
    for pid in places:
        ids |= {d for d, only in by_id.get(pid, ()) if only is None or view in only}
    return sorted(i for i in ids if i)


def all_decisions(point, results=None):
    by_id = _need_data()[0]
    return _diff({v: decisions(v, r, by_id) for v, r in (results or _results(point)).items()})


@cache
def _names_geo():
    """A Geocoder over world, world-water and every names pack of $E2E_NAMES_PACKS_DIR (or None)."""
    folder = os.environ.get(NAMES_ENV)
    if not folder:
        return None
    from placewise.engine import Geocoder

    d = Path(folder)
    found = [*sorted(d.glob("world-2*")), *sorted(d.glob("world-water-2*"))]
    found += sorted(d.glob("world-names-*")) + sorted(d.glob("world-water-names-*"))
    return Geocoder(packs=found) if len(found) > 2 else None


def _shown(r):
    """The names an answer shows, by field."""
    out = {
        "country": r.country.name if r.country else None,
        "admin1": r.admin1.name if r.admin1 else None,
        "admin2": r.admin2.name if r.admin2 else None,
        "disputed": r.disputed.name if r.disputed else None,
        "water": r.water.place.name if r.water else None,
    }
    return {k: v for k, v in out.items() if v}


def names_of(point, recorded_views):
    """{view: {language: {field: name}}} for de facto and `recorded_views` (names packs)."""
    geo = _names_geo()
    _, langs, _ = _need_data()
    out = {}
    for view in ["de_facto", *recorded_views]:
        wv = None if view == "de_facto" else view
        r = _geo().lookup(*point, worldview=wv)
        per = {}
        for tag in view_languages(view, r, langs):
            per[tag] = _shown(geo.lookup(*point, worldview=wv, languages=[tag]))
        if per:
            out[view] = per
    return out


@cache
def _expected():
    return json.loads(FILE.read_text(encoding="utf-8"))


def _points():
    return _expected()["points"]


def test_every_point_has_expectations():
    variants = {f"{n}{VARIANT}{i})" for n, i in VARIANTS.items()}
    assert set(_points()) - variants == set(POINTS)
    for entry in _points().values():
        assert {"answers", "decisions"} <= set(entry)


@pytest.mark.parametrize("name", list(POINTS))
def test_quicklink_per_view(name):
    assert answers(POINTS[name]) == _points()[key(name)]["answers"]


@pytest.mark.parametrize("name", list(POINTS))
def test_quicklink_decisions(name):
    """Each view's answer is tied to the decisions it rests on, as placewise-data records them."""
    assert all_decisions(POINTS[name]) == _points()[key(name)]["decisions"]


def test_every_decision_cited_is_in_the_register():
    _, _, register = _need_data()
    if register is None:
        pytest.skip("no decision register beside the datasets")
    status = {e["id"]: e["status"] for e in register["decisions"]}
    cited = {i for e in _points().values() for ids in e["decisions"].values() for i in ids}
    assert cited - set(status) == set()
    proposed = sorted(i for i in cited if status[i] == "proposed")
    print(f"{len(cited)} decisions cited, {len(proposed)} proposed: {' '.join(proposed)}")


@pytest.mark.parametrize("name", list(POINTS))
def test_quicklink_names_in_the_views_languages(name):
    if _names_geo() is None:
        pytest.skip(f"no names packs (${NAMES_ENV})")
    if key(name, _names_world()) != key(name):
        pytest.skip("the names packs' world is another kind of world (VARIANTS)")
    entry = _points()[key(name)]
    assert names_of(POINTS[name], [v for v in entry["answers"] if v != "de_facto"]) == entry.get("names", {})


def test_every_contested_answer_names_a_decision():
    for name, entry in _points().items():
        base = entry["answers"]["de_facto"]
        for view, diff in entry["answers"].items():
            a = {**base, **diff}
            if a["disputed"] is not None:
                assert a["disputed"][1], (name, view)
            if view != "de_facto" and {"country", "admin1", "admin2"} & set(diff):
                assert a["decision"], (name, view)
                ids = entry["decisions"].get(view, entry["decisions"]["de_facto"])
                assert a["decision"] in ids, (name, view)


def _order(k):
    """POINTS' order, a point's variants beside it."""
    names = list(POINTS)
    base = k.partition(VARIANT)[0]
    return (names.index(base) if base in names else len(names), k)


def regenerate():
    have = json.loads(FILE.read_text(encoding="utf-8")) if FILE.is_file() else {}
    old = have.get("points", {})
    names_build = have.get("names_packs")
    if _names_geo() is not None:  # the world pack's file, with the names packs' count
        world = _names_world()
        count = len(list(Path(os.environ[NAMES_ENV]).glob("world*-names-*")))
        names_build = f"{world.name} and {count} names packs"
    fresh = {}
    for n, p in POINTS.items():
        k = key(n)
        results = _results(p)
        ans = _diff({v: answer(r) for v, r in results.items()})
        if _names_geo() is not None and key(n, _names_world()) == k:
            names = names_of(p, [v for v in ans if v != "de_facto"])
        else:
            names = old.get(k, {}).get("names", {})
        entry = {"answers": ans, "decisions": all_decisions(p, results)}
        if names:
            entry["names"] = names
        fresh[k] = entry
    other = {k: v for k, v in old.items() if k not in fresh and k.partition(VARIANT)[0] in VARIANTS}
    other.update({n: old[n] for n in VARIANTS if n in old and n not in fresh})
    doc = {
        "_comment": f"Generated by tests/e2e/{Path(__file__).name}, whose docstring says what it holds",
        "names_packs": names_build,
        "points": dict(sorted({**other, **fresh}.items(), key=lambda kv: _order(kv[0]))),
    }
    FILE.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {FILE}")


if __name__ == "__main__":
    import sys

    sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[2])]  # e2e_kit, packbuild
    regenerate()
