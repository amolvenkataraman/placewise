"""packbuild.quality: each check finds the kind of fault a release once had, and nothing in a sound one."""

import gzip
import json
from types import SimpleNamespace

import numpy as np
import pytest

from packbuild import quality

HERE = np.array([[45.0, 35.0]])


def _place(ident, name):
    return SimpleNamespace(id=ident, name=name)


def _result(**fields):
    empty = dict.fromkeys(("country", "admin1", "admin2", "city", "locality", "sublocality"))
    rest = {"near": (), "regions": (), "within": (), "water": None, "disputed": None, "label": ""}
    return SimpleNamespace(**(empty | rest | fields))


class _Geo:
    """A Geocoder that answers `result` everywhere, over the given layers."""

    def __init__(self, result=None, **layers):
        self.result = result or _result()
        self.layers = SimpleNamespace(
            layer=layers.get, places=lambda refs, prefs: [self.shown[r[1]] for r in refs]
        )
        self.names = SimpleNamespace(prefs=lambda: None)

    def lookup_many(self, lat, lon, languages=None):
        return [self.result] * len(lat)


def _keys(found):
    return [(f.check, f.key) for f in found]


def test_a_water_named_in_english_whatever_the_language():
    geo = _Geo(_result(water=SimpleNamespace(place=_place("wikidata:Q1062", "Lake Ontario"))))
    names = {"wikidata:Q1062": {"fr": {"lac Ontario"}}}
    assert _keys(quality.check_names(geo, HERE, names, ("fr", "ko"))) == [("names", "wikidata:Q1062")]
    geo.result.water.place.name = "lac Ontario"
    assert quality.check_names(geo, HERE, names, ("fr", "ko")) == []


def test_names_for_search_alone_are_not_asked_for(tmp_path):
    path = tmp_path / "names.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("id\ttag\ttext\tkind\na\tfr\tVille\tlocal\na\tfr\tBourg\talias\nb\tfr\tAncien\tformer\n")
        f.write("a\tde\tStadt\tlocal\n")
    assert quality.read_names(path, {"fr"}) == {"a": {"fr": {"Ville"}}}


def test_an_answer_with_names_and_no_label():
    shoal = _result(disputed=SimpleNamespace(name="Scarborough Shoal"))
    assert _keys(quality.check_labels(_Geo(shoal), HERE)) == [("label", "Scarborough Shoal")]
    shoal.label = "Scarborough Shoal"
    assert quality.check_labels(_Geo(shoal), HERE) == []
    assert quality.check_labels(_Geo(), HERE) == []  # nothing is named there
    sliver = _result(admin1=_place("ne:VEN+99?", "ne:VEN+99?"), label="ne:VEN+99?, Venezuela")
    assert _keys(quality.check_labels(_Geo(sliver), HERE)) == [("label", "ne:VEN+99?")]


def test_a_large_city_with_no_name_in_its_own_script():
    columns = {
        "id": ["victoria", "central", "village", "adama", "capital"],
        "country": ["HK", "HK", "HK", "ET", "MV"],
        "feature_code": ["PPL", "PPL", "PPL", "PPL", "PPLC"],
        "population": [956_800, 200_000, 900, 456_900, 10],
    }
    cities = SimpleNamespace(count=5, lat=np.zeros(5), lon=np.zeros(5), column=columns.get)
    geo = _Geo(_result(admin1=_place("iso:ET-OR", "Oromia")), **{"world/cities": cities})
    geo.shown = [_place("", n) for n in ("Victoria", "中環", "Village", "Adaamaa", "Malé")]

    def spoken(country, admin1):
        return {"HK": ["zh-Hant", "en"], "ET": ["om", "am"], "MV": ["dv"]}[country]

    found = quality.check_local_names(geo, spoken)
    assert _keys(found) == [("local-name", "victoria"), ("local-name", "capital")]


def test_languages_of_a_subdivision_come_before_its_countrys(tmp_path):
    world = {"countries": {"ET": {"languages": ["am"]}}}
    (tmp_path / "world.json").write_text(json.dumps(world), encoding="utf-8")
    eth = {"country": "ET", "subdivisions": {"iso:ET-OR": {"languages": ["om", "am"]}}}
    (tmp_path / "eth.json").write_text(json.dumps(eth), encoding="utf-8")
    spoken = quality.languages_in(tmp_path)
    assert spoken("ET", "iso:ET-OR") == ["om", "am"]
    assert (spoken("ET", "iso:ET-AA"), spoken("ET", None), spoken("XX", None)) == (["am"], ["am"], [])


def test_an_area_without_a_city_needs_its_own_record():
    layer = SimpleNamespace(
        column={"id": ["rock", "town", "settled"]}.get, query=lambda lat, lon: np.array([1, -1])
    )
    geo = _Geo(
        **{"world/worldviews": layer, "world/cities": SimpleNamespace(lat=np.zeros(2), lon=np.zeros(2))}
    )
    areas = {
        "rock": {"ne_name": "Rockall", "decision": "0049"},
        "town": {"ne_name": "Ceuta", "decision": "0049"},
        "settled": {"ne_name": "Scarborough Reef", "decision": "0032"},
    }
    assert _keys(quality.check_uninhabited(geo, areas)) == [("uninhabited", "rock")]


def test_each_view_of_a_disputed_area_answers_the_country_recorded(monkeypatch):
    layer = SimpleNamespace(count=2, column={"id": ["bassas", "somaliland"]}.get)
    answers = {None: "TF", "FR": "TF"}

    def lookup(lat, lon, worldview=None):
        if lat == 2:
            return SimpleNamespace(cc=None, country=SimpleNamespace(id="ne:SOL"))
        return SimpleNamespace(cc=answers[worldview], country=None)

    geo = _Geo(**{"world/worldviews": layer})
    geo.lookup = lookup
    monkeypatch.setattr(quality, "_inside", lambda layer, row: (row + 1, 0.0))
    areas = {
        "bassas": {"ne_name": "Bassas da India", "holder": None, "views": {"FR": {"country": "TF"}}},
        "somaliland": {"ne_name": "Somaliland", "holder": "ne:SOL", "views": {}},
    }
    assert _keys(quality.check_areas(geo, areas)) == [("areas", "bassas")]  # TF de facto, not none
    answers[None] = None
    assert quality.check_areas(geo, areas) == []


def test_what_the_last_release_had():
    before = {
        "eur-parks": {"layers": {"parks": 100}},
        "can": {"layers": {"fsa": 1000}, "languages": {"fr": 100, "iu": 5}},
    }
    now = {"canada": {"layers": {"fsa": 900}, "languages": {"fr": 99}}}  # renamed: its layer is there
    found = quality.check_against({"packs": now}, {"packs": before})
    assert _keys(found) == [("missing", "eur-parks"), ("fewer", "fsa"), ("missing", "names:iu")]
    assert quality.check_against({"packs": before}, {"packs": before}) == []


def test_a_listed_finding_passes_and_a_stale_listing_does_not(tmp_path, monkeypatch):
    gaps = [{"id": "g", "excuses": {"local-name": ["geonames:*"], "missing": ["eur-parks"]}}]
    (tmp_path / "known-gaps.json").write_text(json.dumps({"gaps": gaps}), encoding="utf-8")
    findings = [quality.Finding("local-name", "geonames:1", "a"), quality.Finding("label", "x", "b")]
    monkeypatch.setattr(quality, "run", lambda *_: findings)
    assert quality.problems(None, None, tmp_path, None) == [
        "label: x: b",
        "known-gaps.json excuses missing 'eur-parks', which this release doesn't have",
    ]


def test_the_release_command_stops_before_publishing(tmp_path, monkeypatch, capsys):
    from packbuild import release

    plan = SimpleNamespace(assets=(), notes=tmp_path)
    monkeypatch.setattr(release, "prepare_release", lambda *_, **__: plan)
    monkeypatch.setattr(release, "publish", lambda *_, **__: pytest.fail("published"))
    monkeypatch.setattr(quality, "problems", lambda *_: ["label: Scarborough Shoal: no label"])
    files = [
        a for flag in ("--packs", "--pw", "--plan", "--out", "--names", "--previous") for a in (flag, "x")
    ]
    assert release.main([*files, "--tag", "2026.12.1"]) == 1
    assert "Scarborough Shoal" in capsys.readouterr().err
