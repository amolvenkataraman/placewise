"""packbuild.quality: each check finds the kind of fault a release once had, and nothing in a sound one."""

import gzip
import json
from types import SimpleNamespace

import numpy as np
import pytest

from packbuild import quality, quality_ids

HERE = np.array([[45.0, 35.0]])


def _place(ident, name):
    return SimpleNamespace(id=ident, name=name)


def _result(**fields):
    empty = dict.fromkeys(("country", "admin1", "admin2", "city", "locality", "sublocality"))
    rest = dict.fromkeys(("near", "regions", "within"), ()) | {"water": None, "disputed": None}
    rest |= {"label": "", "sources": {}}
    return SimpleNamespace(**(empty | rest | fields))


class _Geo:
    """A Geocoder that answers `result` everywhere, over the given layers."""

    def __init__(self, result=None, **layers):
        self.result = result or _result()
        self.layers = SimpleNamespace(
            layer=layers.get, places=lambda refs, prefs: [self.shown[r[1]] for r in refs]
        )
        self.names = SimpleNamespace(prefs=lambda languages=None: None)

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


def test_a_disputed_area_is_found_by_the_name_a_lookup_in_it_gives(monkeypatch):
    inside = {0: (1.0, 0.0), 1: (2.0, 0.0), 2: (3.0, 0.0)}  # each area: the latitudes about its point
    layer = SimpleNamespace(
        count=4,
        column={"id": ["rockall", "abyei", "belize", "nameless"]}.get,
        contains=lambda lat, lon, row: row in inside and abs(lat - inside[row][0]) < 0.5,
    )
    monkeypatch.setattr(quality, "_inside", lambda layer, row: inside.get(row, (9.0, 0.0)))
    names = {1.0: "Rockall I.", 2.0: "Abyei", 3.0: "Belize"}
    # (point, the latitudes its outline holds): Rockwall, Texas; the town of Abyei second; the
    # country Belize, its point north of the area Guatemala claims
    found = {
        "Rockall I.": [((32.9, -96.5), ())],
        "Abyei": [((5.0, 0.0), ()), ((2.1, 0.0), ())],
        "Belize": [((3.9, 0.0), (3.0, 3.9))],
    }

    def entity(point, holds):
        return SimpleNamespace(
            point=SimpleNamespace(lat=point[0], lon=point[1]),
            place=_place("x", "Rockwall"),
            contains=lambda lat, lon: lat in holds,
        )

    geo = _Geo(**{"world/worldviews": layer})
    geo.lookup = lambda lat, lon: SimpleNamespace(
        disputed=SimpleNamespace(name=names[lat]) if lat in names else None
    )
    geo.find = lambda text, limit, geometry: [entity(*e) for e in found[text]]
    assert _keys(quality.check_search(geo)) == [("search", "rockall")]
    found["Rockall I."].append(((1.2, 0.0), ()))
    assert quality.check_search(geo) == []


RETIRED = {
    "release": "2026.12.1",
    "until": "2027.12",
    "entries": [
        {"id": "lgd:state:29", "to": "iso:IN-KA"},
        {"id": "lgd:ulb:1", "to": None},
    ],
}


def _getter(answers):
    def get(ident):
        if ident not in answers:
            raise KeyError(f"no place with id {ident!r} in the open packs")
        if isinstance(answers[ident], str):
            raise KeyError(answers[ident])
        place, redirected = answers[ident]
        return SimpleNamespace(place=SimpleNamespace(id=place), redirected_from=redirected)

    return SimpleNamespace(get=get)


def test_a_retired_id_answers_its_successor_redirected():
    # data 2026.12.1 as published: no table, so India's lgd: ids found nothing
    published = _getter({})
    assert _keys(quality.check_retired(published, "2026.12.1", [RETIRED])) == [
        ("retired", "lgd:state:29"),
        ("retired", "lgd:ulb:1"),
    ]
    fixed = _getter(
        {"lgd:state:29": ("iso:IN-KA", "lgd:state:29"), "lgd:ulb:1": "retired with no successor: x"}
    )
    assert quality.check_retired(fixed, "2026.12.2", [RETIRED]) == []
    # an answer that doesn't say it was redirected is a finding too
    silent = _getter({"lgd:state:29": ("iso:IN-KA", None), "lgd:ulb:1": "retired with no successor: x"})
    assert _keys(quality.check_retired(silent, "2026.12.2", [RETIRED])) == [("retired", "lgd:state:29")]
    # outside the table's window nothing is asked
    assert quality.check_retired(published, "2028.01", [RETIRED]) == []
    assert quality.check_retired(published, "2026.11.1", [RETIRED]) == []


class _Packed(list):
    """A pack named `name` of `layers` ({layer: its ids}, or {layer: {id: name}}), iterated as
    placewise.packs.Pack is; a row given only its id has a name."""

    def __init__(self, name, **layers):
        def layer(k, rows):
            rows = rows if isinstance(rows, dict) else dict.fromkeys(rows, "a name")
            columns = {"id": list(rows), "name": list(rows.values())}

            def column(field):
                return np.array(columns[field], dtype=object)

            return SimpleNamespace(name=k, fields=dict.fromkeys(columns, "str"), column=column)

        super().__init__(layer(k, rows) for k, rows in layers.items())
        self.name = name


def test_every_feature_id_answers_get():
    # data 2026.12.1: India's PIN-area pieces flagged india_view_only had no search entry, so
    # get() of the postal id a lookup in Gilgit gives in India's view found nothing; an India
    # Post office id ending in a no-break space can't be asked for, since get() strips its input
    indexed = {"pin:400001", "iso:IN-KA"}
    geo = _getter({i: (i, None) for i in indexed})
    geo.packs = [
        _Packed("ind", states=["iso:IN-KA"], pincodes=["pin:400001", "pin:194401#india-view"]),
        _Packed("ind-po", post_offices=["indiapost:826011:NDC DHANBAD\xa0"]),
    ]
    asked = []
    found = quality_ids.check_ids(geo, holds=lambda i: asked.append(i) or i in indexed)
    assert _keys(found) == [("ids", "pin:194401#india-view"), ("ids", "indiapost:826011:NDC DHANBAD\xa0")]
    assert found[0].text == "ind/pincodes: get() finds nothing"
    assert "indiapost:826011:NDC DHANBAD\xa0" not in asked  # get() would ask for another id
    # an id get() answers with another place is a finding too
    geo = _getter({"pin:1": ("pin:2", None)})
    geo.packs = [_Packed("ind", pincodes=["pin:1"])]
    assert quality_ids.check_ids(geo, holds=lambda _: False)[0].text == "ind/pincodes: get() answers pin:2"


def test_what_is_no_place_is_not_asked_for():
    # get() answers no fact about an area (a time zone, a country's facts) and no row without a
    # name (Natural Earth's unassigned admin 1 slivers, which no lookup answers either; #61)
    geo = _getter({"iso:XA-N": ("iso:XA-N", None)})
    geo.packs = [
        _Packed(
            "world",
            admin1={"iso:XA-N": "North", "ne:VEN+99?": ""},
            timezones=["tz:navajo-nation"],
            country_facts=["iso:GP"],
        )
    ]
    asked = []
    assert quality_ids.check_ids(geo, holds=lambda i: asked.append(i) or i == "iso:XA-N") == []
    assert asked == ["iso:XA-N"]


def test_what_the_last_release_had():
    before = {
        "eur-parks": {"layers": {"parks": 100}},
        "can": {"layers": {"fsa": 1000}, "languages": {"fr": 100, "iu": 5}},
    }
    now = {"canada": {"layers": {"fsa": 900}, "languages": {"fr": 99}}}  # renamed: its layer is there
    found = quality.check_against({"packs": now}, {"packs": before})
    assert _keys(found) == [("missing", "eur-parks"), ("fewer", "fsa"), ("missing", "names:iu")]
    assert quality.check_against({"packs": before}, {"packs": before}) == []


def test_a_country_that_lost_its_layer():
    """Italy's districts all left, and other packs still have an admin2 layer."""
    south, north = {"layers": {"admin2": 100}, "covers": ["IT"]}, {"layers": {"admin2": 9900}}
    before = {"south": south, "north": {**north, "covers": ["GB", "NO"]}}
    found = quality.check_against(
        {"packs": {"north": {"layers": {"admin2": 9850}, "covers": ["GB"]}}}, {"packs": before}
    )
    assert _keys(found) == [("missing", "admin2:IT"), ("missing", "admin2:NO")]
    assert found[0].text == "no pack has admin2 of Italy; south did"
    asia = {"layers": {"admin2": 2, "provinces": 1}, "covers": ["CN", "KZ"]}  # China's provinces
    now = {"asia": {"layers": {"admin2": 1, "provinces": 1}, "covers": ["CN"]}}
    assert ("missing", "admin2:KZ") in _keys(quality.check_against({"packs": now}, {"packs": {"asia": asia}}))
    assert "provinces" not in str(quality.check_against({"packs": now}, {"packs": {"asia": asia}}))
    world = {"packs": {"all": {"layers": {"admin2": 10000}, "covers": ["*"]}}}
    assert quality.check_against(world, {"packs": before}) == []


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

    plan = SimpleNamespace(assets=(), notes=tmp_path, pw=())
    monkeypatch.setattr(release, "prepare_release", lambda *_, **__: plan)
    monkeypatch.setattr(release, "publish", lambda *_, **__: pytest.fail("published"))
    monkeypatch.setattr(quality, "problems", lambda *_: ["label: Scarborough Shoal: no label"])
    (previous := tmp_path / "index-v3.json").write_text('{"schema": 3, "version": "2026.12", "packs": {}}')
    files = [a for flag in ("--packs", "--pw", "--plan", "--out", "--names") for a in (flag, "x")]
    files += ["--previous", str(previous)]
    assert release.main([*files, "--tag", "2026.12.1"]) == 1
    assert "Scarborough Shoal" in capsys.readouterr().err


class _Lookups:
    """A Geocoder answering each point (lat) with its own result, over a world pack's layers."""

    def __init__(self, results, cities, countries=()):
        cities = {"lat": np.arange(len(results), dtype=float), "columns": cities}
        layers = {
            "world/cities": SimpleNamespace(
                lat=cities["lat"], lon=cities["lat"], column=cities["columns"].get
            ),
            "world/countries": SimpleNamespace(column={"iso2": list(countries)}.get),
        }
        self.results, self.layers = results, SimpleNamespace(layer=layers.get)
        self.packs = ()

    def lookup_many(self, lat, lon, languages=None):
        return [self.results[int(x)] for x in lat]


def _in(code, **fields):
    return _result(country=SimpleNamespace(id=f"iso:{code}", codes={"iso2": code}), **fields)


def test_a_city_across_the_border_from_itself():
    columns = {
        "id": ["saeckingen", "stein", "crimea", "reunion", "sea"],
        "name": ["Bad Säckingen", "Stein", "Sevastopol", "Saint-Denis", "Offshore"],
        "country": ["DE", "CH", "UA", "RE", "DE"],
    }
    results = [_in("CH"), _in("CH"), _in("RU", disputed=object()), _in("FR"), _result()]
    geo = _Lookups(results, columns, ("DE", "CH", "UA", "RU", "FR"))
    assert _keys(quality.check_borders(geo)) == [("border", "saeckingen")]
    geo.results[0] = _in("DE")
    assert quality.check_borders(geo) == []


def _unit(ident, name):
    return SimpleNamespace(id=ident, name=name, name_en=None, names=())


OUTLINE, UNIT = {"city": "world-towns/towns:polygon"}, {"city": "jpn/admin2:polygon"}


def _seats():
    """Osaka and, 111 km north per row, Takasago (an outline's Osaka) and a part of Osaka."""
    columns = {
        "id": ["osaka", "takasago", "suburb"],
        "name": ["Osaka", "Takasago", "Nishi"],
        "population": [2_700_000, 88_000, 5_000],
        "feature_code": ["PPLA", "PPL", "PPL"],
    }
    osaka, takasago = _unit("n03:27100", "大阪市"), _unit("n03:28216", "高砂市")  # another script
    found = {"city": _place("osaka", "Osaka"), "sources": OUTLINE}
    results = [
        _result(admin2=osaka, **found),
        _result(admin2=takasago, **found),
        _result(admin2=osaka, **found),
    ]
    geo, local = _Lookups(results, columns), {"takasago": "高砂"}
    geo.get = lambda i: SimpleNamespace(place=_unit(i, local.get(i, i)))
    return geo, takasago, found, local


def test_the_seat_of_a_unit_an_outline_gives_to_another_units_city():
    geo, takasago, found, local = _seats()
    assert _keys(quality.check_outlines(geo)) == [("outline", "n03:28216")]
    local["suburb"] = "都島区"
    geo.results[2] = _result(admin2=_unit("n03:27102", "都島区"), **found)  # a ward is its city's part
    assert _keys(quality.check_outlines(geo)) == [("outline", "n03:28216")]
    geo.results[1] = _result(admin2=takasago, **found | {"sources": UNIT})  # its borders say so
    assert quality.check_outlines(geo) == []


def test_a_suburb_in_its_citys_metro_area_or_beside_it_is_no_finding():
    geo, *_ = _seats()
    kansai, metro = SimpleNamespace(id="r:kansai", type="curated"), SimpleNamespace(id="f:1", type="metro")
    for shared, keys in ((kansai, [("outline", "n03:28216")]), (metro, [])):
        geo.results[0].regions = geo.results[1].regions = (shared,)
        assert _keys(quality.check_outlines(geo)) == keys
    geo.results[0].regions = geo.results[1].regions = ()
    geo.layers.layer("world/cities").lat[:] = [0, 0.05, 2]  # 6 km
    geo.lookup_many = lambda lat, lon: [geo.results[[0, 0.05, 2].index(x)] for x in lat]
    assert quality.check_outlines(geo) == []


def test_no_outline_names_a_town_inside_an_official_municipality():
    geo, *_ = _seats()
    geo.results[0].regions = geo.results[1].regions = (SimpleNamespace(id="f:1", type="metro"),)
    columns = {"id": ["n03:28216"], "municipal": ["1"], "method": [""], "own_towns": [""]}
    layer = SimpleNamespace(column=columns.get, fields=columns)
    geo.packs = [{"admin2": layer}]
    assert _keys(quality.check_outlines(geo)) == [("outline", "takasago")]
    columns["own_towns"] = ["geonames:1|takasago"]  # a town of its own in the unit
    assert quality.check_outlines(geo) == []
    columns |= {"own_towns": [""], "method": ["derived"]}
    assert quality.check_outlines(geo) == []
