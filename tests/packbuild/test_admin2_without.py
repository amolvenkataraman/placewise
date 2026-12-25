"""packbuild.admin2.without: a published pack without some countries' units is the pack that
assembling without them gives, and its inputs record no longer claims them."""

import json

import pytest

from packbuild import lockfile
from packbuild.admin2 import candidates as cand
from packbuild.admin2 import packs, units, without
from packbuild.names import LayerNames
from packbuild.pack3.convert import convert
from placewise.model import Feature, Outline
from placewise.packs import LayerData, open_pack

COD, GB = "ocha-cod-ab", "geoboundaries"
SHA = "0" * 64


def _ring(x, y, d):
    return tuple((la, lo) for la, lo in ((y, x), (y, x + d), (y + d, x + d), (y + d, x), (y, x)))


def _country(alpha2, alpha3, source, rows):
    """(Country, its features) of [(id, names, lon, lat)]: squares, each with a hole."""
    got = units.Country(
        alpha2, alpha3, cand.CODAB, source, [units.Unit(i, n, None, alpha2) for i, n, _, _ in rows]
    )
    feats = [
        Feature((Outline((_ring(x, y, 0.7123457), _ring(x + 0.2, y + 0.2, 0.1))),), {}, i)
        for i, _, x, y in rows
    ]
    return got, feats


HUNGARY = _country("HU", "HUN", COD, [("codab:HU1", {"hu": "Vár", "en": "Var"}, 19, 47),
                                      ("codab:HU2", {"hu": "Erdő"}, 20.1, 46.3)])  # fmt: skip
CZECHIA = _country("CZ", "CZE", COD, [("codab:CZ1", {"cs": "Var", "en": "Var"}, 14, 50),
                                      ("codab:CZ2", {"cs": "Žďár"}, 15.3, 49.2)])  # fmt: skip
GHANA = _country("GH", "GHA", GB, [("gb:GH1", {"und": "Accra"}, -0.3, 5.5)])
OTHER = LayerData(
    "districts",
    "polygon",
    {"id": ["d1"], "name": ["Mitte"], "country": ["HU"]},
    ("naturalearth",),
    features=[Feature((Outline((_ring(19, 47, 0.5),)),), {}, "d1")],
)
INPUTS = [
    {"source": COD, "file": "global_admin2/x.gdb.zip", "sha256": SHA, "size": 1, "packs": ["trio", "else"]},
    {"source": GB, "file": "gha_adm2/x.zip", "sha256": SHA, "size": 1, "packs": ["trio"]},
    {"source": "naturalearth", "file": "admin1/x.zip", "sha256": SHA, "size": 1, "packs": ["else"]},
]


def _pack(out, members, others=(), version="2026.12"):
    layer = packs.layer_data([c for c, _ in members], prepared=members)
    specs = [LayerNames("districts", "locality")] * bool(others) + [packs.name_spec(layer)]
    about = {"kind": "country", "covers": sorted(c.alpha2 for c, _ in members), "fallback": ["world"]}
    folder = packs.write(out, "trio", version, [layer, *others], [], about, specs)
    target = out / f"trio-{version}.pw"
    convert(folder, target)
    return target


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    return _pack(tmp_path_factory.mktemp("published"), [HUNGARY, CZECHIA, GHANA])


@pytest.mark.parametrize(
    ("countries", "left"),
    [(["HUN"], [CZECHIA, GHANA]), (["GHA", "MLI"], [HUNGARY, CZECHIA]), (["HUN", "CZE"], [GHANA])],
)
def test_it_is_the_pack_that_assembling_without_them_gives(published, tmp_path, countries, left):
    got, removed, still = without.without(published, countries, tmp_path / "out", INPUTS)
    assert got.read_bytes() == _pack(tmp_path, left).read_bytes()
    assert removed == 5 - sum(len(c.units) for c, _ in left) and still == []


def test_the_inputs_record_names_what_is_left_and_the_pack_it_came_from(published, tmp_path):
    without.without(published, ["HUN"], tmp_path, INPUTS, version="2026.12.2")
    record = json.loads(lockfile.inputs_path(tmp_path / "trio-2026.12.2").read_text())
    assert record["inputs"] == [
        {"source": COD, "file": "global_admin2/x.gdb.zip", "sha256": SHA, "parts": ["CZE"]},
        {"source": GB, "file": "gha_adm2/x.zip", "sha256": SHA, "parts": ["GHA"]},
    ]
    assert record["rebuilt_from"]["file"] == published.name and record["rebuilt_from"]["without"] == ["HUN"]
    blocked = {"status": "blocked", "reason": "r", "decision": "d", "parts": ["HUN"]}
    entries = [{**i, "archived": True} for i in INPUTS]
    entries[0]["publish"] = blocked  # what the release refuses the old pack for
    assert lockfile.release_problems(tmp_path / "trio-2026.12.2", entries) == []
    without.without(published, ["GHA"], tmp_path / "b", INPUTS)
    assert "blocked (HUN)" in lockfile.release_problems(tmp_path / "b" / "trio-2026.12", entries)[0]


def test_a_layer_of_another_kind_keeps_its_rows_and_is_reported(tmp_path):
    source = _pack(tmp_path, [HUNGARY, CZECHIA], [OTHER])
    got, _, still = without.without(source, ["HUN"], tmp_path / "out", INPUTS)
    pack = open_pack(got)
    assert still == ["districts"] and pack["districts"].column("id").tolist() == ["d1"]
    assert pack.manifest["covers"] == ["CZ", "HU"]  # it still holds a Hungarian district
    assert [h.id for h in _hits(pack, "Mitte")] == ["d1"] and _hits(pack, "Vár")[0].id == "codab:CZ1"


def _hits(pack, text):
    found = pack.names.exact(text)
    return [pack.names.resolve(la, r) for la, r in zip(found.layer.tolist(), found.row.tolist(), strict=True)]


def test_what_it_refuses(published, tmp_path):
    for countries, said in ((["HUX"], "no such country"), (["MLI"], "holds no admin 2 unit"),
                            (["HUN", "CZE", "GHA"], "would be empty")):  # fmt: skip
        with pytest.raises(ValueError, match=said):
            without.without(published, countries, tmp_path, INPUTS)
    with pytest.raises(ValueError, match="names no input"):
        without.without(published, ["HUN"], tmp_path, INPUTS[2:])
