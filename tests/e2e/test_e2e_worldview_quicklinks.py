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

A point whose answer depends on the world pack has one entry per kind of world: the world's since
data 2026.12 under its name, an older one's under `"<name> (world without ...)"`. Matsu answers
Taiwan / Lienchiang only where the world pack carries Lienchiang's admin-1 (VARIANTS, `iso:TW-LIE`,
packbuild.offshore_islands). Elsewhere the difference is names: a world with names tables answers
in the sources' English, an older one ("without names tables") in the one name it stores.

Regenerate after a reviewed change to the worldview tables or the register (then read the diff);
entries of the other kind of world are kept, so run it over a release since 2026.12 and then over
an older one, and `names` only when $E2E_NAMES_PACKS_DIR is set:
    uv run python tests/e2e/test_e2e_worldview_quicklinks.py
"""

import json
import os
from functools import cache
from pathlib import Path

import pytest
from quicklink_points import POINTS

FILE = Path(__file__).with_name("worldview_quicklinks.json")
NAMES_ENV = "E2E_NAMES_PACKS_DIR"

# point -> the world pack's admin-1 id its answer depends on
VARIANTS = {"Matsu (Nangan)": "iso:TW-LIE"}
VARIANT = " (world without "
NO_NAMES = f"{VARIANT}names tables)"


@cache
def _admin1_ids(world=None):
    from e2e_kit import require_packs

    from placewise.packs import open_pack

    return frozenset(open_pack(world or require_packs("world")[0])["admin1"].column("id"))


@cache
def _has_names(world=None):
    from e2e_kit import require_packs

    from placewise.packs import open_pack

    return bool(open_pack(world or require_packs("world")[0]).manifest.get("names"))


def key(name, world=None):
    """The expectation's key for point `name` over the world pack in use (or `world`)."""
    needs = VARIANTS.get(name)
    if needs is not None:
        return name if needs in _admin1_ids(world) else f"{name}{VARIANT}{needs})"
    older = f"{name}{NO_NAMES}"
    return older if older in _points() and not _has_names(world) else name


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
    variants = {f"{n}{VARIANT}{i})" for n, i in VARIANTS.items()} | {f"{n}{NO_NAMES}" for n in POINTS}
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
        k = key(n) if n in VARIANTS or _has_names() else f"{n}{NO_NAMES}"
        results = _results(p)
        ans = _diff({v: answer(r) for v, r in results.items()})
        if _names_geo() is not None and key(n, _names_world()) == k:
            names = names_of(p, [v for v in ans if v != "de_facto"])
        else:
            names = old.get(key(n), {}).get("names", {})
        entry = {"answers": ans, "decisions": all_decisions(p, results)}
        if names:
            entry["names"] = names
        if k.endswith(NO_NAMES):
            main = old.get(n, entry)
            if all(entry[f] == main[f] for f in ("answers", "decisions")):
                fresh[n] = main  # both kinds of world answer alike: one entry
                continue
            entry.pop("names", None)  # of the names packs, which go with the world that has them
        fresh[k] = entry
    other = {k: v for k, v in old.items() if k not in fresh and k.partition(VARIANT)[0] in POINTS}
    other = {k: v for k, v in other.items() if not (k.endswith(NO_NAMES) and not _has_names())}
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
