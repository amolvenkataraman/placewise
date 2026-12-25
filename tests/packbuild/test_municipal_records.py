"""The records of packbuild.municipal_borders: every committed one is sound, and what a bad one says."""

import json

import pytest
from municipal_country_kit import record

from packbuild.municipal_borders import record as rec
from packbuild.municipal_borders.survey import draft

COMMITTED = sorted(p.stem for p in rec.FOLDER.glob("*.json"))


@pytest.mark.parametrize("iso3", COMMITTED)
def test_committed_record_is_sound(iso3):
    doc = rec.load(iso3)
    assert draft.left_to_do(doc) == []


def test_the_kit_record_is_sound():
    assert rec.problems(record(), "IDN") == []


REFUSED = (
    "OSM",
    "UNHCR from Open Street Map",
    "OpenStreetMap contributors",
    "GADM 3.6",
    "UN SALB",
    "Second Administrative Level Boundaries",
)


@pytest.mark.parametrize("upstream", REFUSED)
def test_a_refused_upstream_refuses_the_record_whatever_its_label(upstream):
    # Hungary's and Kazakhstan's COD-AB files are OpenStreetMap's under a CC BY-IGO label
    doc = record()
    doc["source"]["upstream"] = upstream
    assert any("refuse the file" in p for p in rec.problems(doc))
    assert rec.problems(doc | {"status": "refused"}) == []


def test_a_cod_ab_record_is_refused_by_what_hdx_says_of_the_country():
    # Malaysia's upstream reads "UNHCR"; the methodology on HDX says it took the file from GADM
    doc = record(iso3="MYS")
    doc["source"] |= {"id": rec.COD_AB, "upstream": "UNHCR"}
    assert any("GADM" in p for p in rec.problems(doc))
    assert not any("GADM" in p for p in rec.problems(doc | {"status": "refused"}))


def test_a_cod_ab_country_held_for_the_maintainer_is_not_built():
    doc = record(iso3="CHE")
    doc["source"] |= {"id": rec.COD_AB, "upstream": "swisstopo"}
    assert any("held" in p for p in rec.problems(doc))
    assert not any("held" in p for p in rec.problems(doc | {"status": "needs-decision"}))


def test_a_layer_of_another_source_passes_the_same_gate():
    doc = record()
    osm = {"id": "geoboundaries", "licence": "CC-BY-4.0", "upstream": "OpenStreetMap", "date": "2020"}
    doc["layers"]["admin3"]["source"] = osm
    assert any(p.startswith("layers.admin3.source.upstream") for p in rec.problems(doc))


@pytest.mark.parametrize("licence", ["ODbL-1.0", "CC-BY-SA-4.0", "nothing"])
def test_a_licence_default_packs_do_not_take(licence):
    doc = record()
    doc["source"]["licence"] = licence
    assert any("source.licence" in p for p in rec.problems(doc))


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"extra": 1}, "unknown extra"),
        ({"schema": 2}, "schema is 2"),
        ({"iso3": "XXX"}, "not an ISO"),
        ({"status": "fine"}, "status"),
        ({"reasons": []}, "reasons"),
        ({"town": "admin2"}, "not one of the record's layers"),
        ({"links": {"codab:X001": "1650357"}}, "geonames:<id>"),
        ({"rollups": [{"city": "geonames:1", "by": "prov"}]}, "either city and where, or by"),
        ({"filter": {"drop": [{"column": "a", "why": "b"}]}}, "exactly one of"),
        ({"filter": {"drop": [{"column": "a", "equals": "b"}]}}, "missing why"),
        ({"clean": {"replace": [["(", ""]]}}, "bad pattern"),
    ],
)
def test_what_a_bad_record_says(change, said):
    assert any(said in p for p in rec.problems(record(**change)))


def test_a_file_needs_its_digest():
    doc = record()
    doc["layers"]["admin3"]["sha256"] = "abc"
    assert any("sha256" in p for p in rec.problems(doc))


def test_load_refuses_a_bad_record(tmp_path):
    (tmp_path / "IDN.json").write_text(json.dumps(record(status="fine")), encoding="utf-8")
    with pytest.raises(rec.RecordError, match="status"):
        rec.load("IDN", tmp_path)


def test_rules():
    assert rec.matches({"equals": "a"}, " a ")
    assert rec.matches({"in": ["a", "b"]}, "b")
    assert rec.matches({"matches": "(888|999)$"}, "ID1106888")
    assert not rec.matches({"matches": "^x"}, None)
