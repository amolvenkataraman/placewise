"""The admin 2 and China-family pack builders' pure parts (packbuild.admin2.packs, .units,
packbuild.china, the planner's measured units, the coverage specs); the builds themselves read the
archive and are checked by hand (packbuild/docs/packs.md)."""

import numpy as np
import pytest

from packbuild import china
from packbuild.admin2 import candidates as cand
from packbuild.admin2 import packs, units
from packbuild.coverage import layers as cov_layers
from packbuild.planner import estimate
from placewise.model import Feature, Outline
from placewise.packs import LayerData


def _square(x, y, size=0.1):
    return [np.array([(x, y), (x + size, y), (x + size, y + size), (x, y + size), (x, y)])]


MEMBERSHIP = {
    cand.NATIONAL: {"JPN": "mlit-ksj-n03"},
    cand.CODAB: {"KEN": "ocha-cod-ab", "JPN": "ocha-cod-ab"},
    cand.GEOBOUNDARIES: {"GHA": "geoboundaries"},
    cand.BLOCKED: {"UZB": "ocha-cod-ab"},
    cand.REFUSED: {"CHN": "geoboundaries-chn"},
}


@pytest.mark.parametrize(
    "upstream", ["OpenStreetMap", "OSM", "UNHCR from Open Street Map", "GADM", "UN SALB"]
)
def test_a_refused_upstream_is_refused_however_cod_ab_spells_it(upstream):
    # Hungary's row says "OSM" and Kazakhstan's "UNHCR from Open Street Map": both shipped as CC BY
    assert cand.codab_class(upstream, "HUN") == cand.REFUSED


def test_a_national_upstream_is_not_mistaken_for_a_refused_one():
    assert cand.codab_class("National Cosmic Survey", "KEN") == cand.CODAB


def test_the_attribution_classes_are_always_on_and_the_others_only_when_asked():
    plain = units.Inputs()
    assert units.choose("JPN", MEMBERSHIP, plain) == (cand.NATIONAL, "mlit-ksj-n03")
    assert units.choose("KEN", MEMBERSHIP, plain) == (cand.CODAB, "ocha-cod-ab")
    # FAO's contributions nobody signed off are never chosen
    assert units.choose("UZB", MEMBERSHIP, plain) == (None, None)
    assert units.choose("RUS", MEMBERSHIP, plain, {"RUS": "x"}) == (None, None)
    with_osm = units.Inputs(osm="/somewhere")
    assert units.choose("RUS", MEMBERSHIP, with_osm, {"RUS": "x"}) == (units.OSM, "openstreetmap")
    # a licensable source always wins over OpenStreetMap; a refused one never counts
    assert units.choose("KEN", MEMBERSHIP, with_osm, {"KEN": "x"})[0] == cand.CODAB
    assert units.choose("CHN", MEMBERSHIP, with_osm, {})[0] is None


def test_a_pack_holding_a_signed_off_country_carries_codab_s_caveat():
    caveat = cand.caveats("ocha-cod-ab", ["MAR"])["ocha-cod-ab"]
    assert caveat.startswith("CHN, CUB, MAR and TJK: the upstream national source is not named")
    mar = units.Country("MA", "MAR", cand.CODAB, "ocha-cod-ab", [])
    ken = units.Country("KE", "KEN", cand.CODAB, "ocha-cod-ab", [])
    gha = units.Country("GH", "GHA", cand.GEOBOUNDARIES, "geoboundaries", [])
    assert packs.caveats([ken, mar, gha]) == {"ocha-cod-ab": caveat}
    assert packs.caveats([ken, gha]) == {}
    assert cand.caveats("geoboundaries", ["MAR"]) == {}


def test_codab_language_tags():
    assert units._tag("EN") == "en" and units._tag("es-mx") == "es-MX"


def test_name_columns_carry_the_bcp47_tag():
    assert packs.tag_field("zh-Hant-TW") == "name_zh_Hant_TW"
    assert packs.field_tag("name_zh_Hant_TW") == "zh-Hant-TW"


def _country(alpha2, rows):
    return units.Country(alpha2, alpha2 + "X", cand.CODAB, "ocha-cod-ab",
                         [units.Unit(i, n, [_square(x, 0)], alpha2) for i, n, x in rows])  # fmt: skip


def test_the_layer_orders_countries_names_in_english_where_given_and_ids_unique():
    a = _country("KE", [("codab:1", {"en": "One", "sw": "Moja"}, 0), ("codab:1", {"sw": "Mbili"}, 1)])
    b = _country("GH", [("gb:x", {"und": "Accra"}, 5)])
    layer = packs.layer_data([a, b], tolerance_m=0)
    assert layer.name == "admin2" and layer.columns["country"] == ["GH", "KE", "KE"]
    assert layer.columns["id"] == ["gb:x", "codab:1", "codab:1#2"]
    assert layer.columns["name"] == ["Accra", "One", "Mbili"]
    assert layer.columns["name_sw"] == ["", "Moja", "Mbili"] and layer.columns["name_und"] == [
        "Accra",
        "",
        "",
    ]
    assert layer.sources == ("ocha-cod-ab",) and "source" not in layer.columns  # one source
    ghana = units.Country("GH", "GHA", cand.GEOBOUNDARIES, "geoboundaries", b.units)
    mixed = packs.layer_data([a, ghana], tolerance_m=0)
    assert mixed.columns["source"] == ["geoboundaries", "ocha-cod-ab", "ocha-cod-ab"]
    spec = packs.name_spec(layer)
    assert spec.kind == "admin2" and set(spec.aliases) == {"name_en", "name_sw", "name_und"}


def test_layers_of_one_name_merge_with_the_union_of_their_columns():
    f = Feature((Outline((((0, 0), (0, 1), (1, 1)),)),))
    one = LayerData(
        "admin2", "polygon", {"id": ["a"], "name": ["A"], "country": ["KE"]}, ("x",), features=[f]
    )
    two = LayerData("admin2", "polygon", {"id": ["b"], "name": ["B"], "county": ["c"]}, ("y",), features=[f])
    other = LayerData("villages", "polygon", {"id": ["v"], "name": ["V"]}, ("y",), features=[f])
    merged = packs.merge_layers([one, other, two])
    assert [m.name for m in merged] == ["admin2", "villages"]
    assert merged[0].columns == {
        "id": ["a", "b"],
        "name": ["A", "B"],
        "country": ["KE", ""],
        "county": ["", "c"],
    }
    assert merged[0].sources == ("x", "y") and len(merged[0].features) == 2


def test_an_exclave_file_joins_its_unit_or_adds_one():
    main = {"TOWNCODE": ["1", "2"], "TOWNNAME": ["a", "b"]}
    square = [[(0, 0), (0, 1), (1, 1), (0, 0)]]
    polys = [[square], [[[(5, 5), (5, 6), (6, 6), (5, 5)]]]]
    extra = {"TOWNCODE": ["2", "3"], "TOWNNAME": ["b", "c"]}
    exclave = [[(9, 9), (9, 8), (8, 8), (9, 9)]]
    # the exclave file repeats unit 2's main piece (NLSC's Town_Majia_Sanhe does, from another edition)
    again = [[(5, 5.00001), (5, 6), (6, 6), (5, 5.00001)]]  # digitised a little apart
    v, p = china._merge_exclave(main, polys, extra, [[again, exclave], [square]], "TOWNCODE")
    # the units it touches come first: where the main file overlaps an exclave, it answers
    assert v == {"TOWNCODE": ["2", "3", "1"], "TOWNNAME": ["b", "c", "a"]}
    assert p == [[polys[1][0], exclave], [square], [square]]


def test_measured_units_replace_the_placeholders():
    placeholder = {"provenance": estimate.PLACEHOLDER}
    old = [
        {"id": "admin2/KE", **placeholder},
        {"id": "admin2/RU", **placeholder},
        {"id": "mac", **placeholder},
        {"id": "twn", **placeholder},
        {"id": "usa", "provenance": "measured"},
    ]
    built = [{"id": "admin2/KE", "provenance": "measured"}, {"id": "twn", "provenance": "measured"}]
    out = estimate.replace_placeholders(old, built, drop=["mac"])
    assert [(u["id"], u["provenance"]) for u in out] == [
        ("usa", "measured"),
        ("admin2/KE", "measured"),
        ("twn", "measured"),
    ]


@pytest.mark.parametrize(
    ("name", "fields", "level", "names"),
    [
        ("admin2", {"id": "str", "name": "str", "name_en": "str", "name_zh_Hant_TW": "str"}, 2,
         {"name_en": "en", "name_zh_Hant_TW": "zh-Hant-TW"}),
        ("villages", {"id": "str", "name": "str"}, 3, {"name": "en"}),
    ],
)  # fmt: skip
def test_admin_layers_count_by_name_in_any_pack(name, fields, level, names):
    class Layer:
        kind = "polygon"

    layer = Layer()
    layer.name, layer.fields = name, fields
    spec = cov_layers.spec("western-europe", layer)
    assert (spec.layer, spec.level, spec.names) == (cov_layers.ADMIN, level, names)


def test_assembled_packs_take_the_plans_version(tmp_path, monkeypatch):
    import json

    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"version": "2026.12.1", "packs": {"twn": {"units": ["twn"]}}}))
    written = []
    monkeypatch.setattr(packs, "_china", lambda uid, cache: ([], [], {"covers": ["TW"]}))
    monkeypatch.setattr(packs, "write", lambda out, name, version, *_: written.append(f"{name}-{version}"))
    monkeypatch.setattr(packs, "convert", lambda src, out: (src, 0))
    packs.step_assemble(tmp_path, plan, tmp_path / "out", tmp_path / "cache")
    assert written == ["twn-2026.12.1"]
