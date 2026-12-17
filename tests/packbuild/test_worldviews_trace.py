"""Traceability of contested strings (packbuild.worldviews.trace, the v0.3.0 plan's G3): every
string the engine can emit about a contested place cites a decision of the register."""

import json

import pytest
from datasets_kit import needs_datasets
from test_worldviews import docs

from packbuild import datasets, worldviews
from packbuild.worldviews import __main__ as cli
from packbuild.worldviews import trace as T  # noqa: N812

IDS = {"0001", "0002", "0003"}


def found_of(d=None, **kw):
    return T.trace(d or docs(), IDS, **kw)


def keyed(found):
    return {(t.key, t.what, t.text): t.decision for t in found}


def test_the_contested_places_are_the_datasets_keys():
    places = T.contested_places(docs())
    assert places == {"ne:1", "iso:XC", "iso:XA-H", "iso:XA-C", "wikidata:Q1"}
    assert "iso:XA" not in places  # a holder is not contested by holding


def test_every_kind_of_contested_string_is_listed_with_its_decision():
    k = keyed(found_of())
    assert k[("ne:1", "area-name", "Contested Hill")] == "0001"
    assert k[("ne:1", "assign:AA", "country=XB admin1=iso:XB-N")] == "0001"
    assert k[("iso:XC", "assign:BB", "country=XA admin1=iso:XA-C demote")] == "0002"
    assert k[("iso:XA-C", "unit-name", "Xc province")] == "0002"
    assert k[("ne:1", "name:AA", "Hill of B")] == "0001"
    assert k[("wikidata:Q1", "name", "Sea of X (Sea of Y)")] == "0003"  # a dual water name
    assert k[("wikidata:Q1", "name:BB", "Sea of Y")] == "0003"
    assert k[("hill-waters", "eez", "1 Overlapping claim Hill")] == "0003"
    assert k[("wikidata:Q1", "replaced:en", "Sea of X")] == "0003"
    assert k[("iso:XC", "excluded:en", "Occupied Xc")] == "0002"
    assert T.untraced(found_of(), IDS) == []


def test_a_view_answer_may_cite_its_own_decision():
    d = docs()
    d["areas"]["areas"]["ne:1"]["views"]["AA"]["decision"] = "0003"
    assert keyed(found_of(d))[("ne:1", "assign:AA", "country=XB admin1=iso:XB-N")] == "0003"


def test_a_string_citing_no_decision_or_an_unknown_one_is_untraced():
    d = docs()
    del d["subdivisions"]["view_only"]["iso:XA-C"]["decision"]
    d["names"]["names"]["ne:1"]["decision"] = "0999"
    missing = {(t.key, t.what) for t in T.untraced(found_of(d), IDS)}
    assert ("iso:XA-C", "unit-name") in missing
    assert {("ne:1", "name"), ("ne:1", "name:AA")} <= missing
    # untraced strings sort first, so the CLI's list starts with them
    found = found_of(d)
    assert found[: len(T.untraced(found, IDS))] == T.untraced(found, IDS)


def test_the_other_name_files_count_only_for_contested_places():
    extra = {
        "admin1.json": {
            "names": [
                {"id": "iso:XA-H", "name": "Hill province"},
                {"id": "iso:ZZ-01", "name": "Elsewhere"},
            ]
        },
        "aliases.json": {
            "aliases": [
                {"text": "Old Xc", "kind": "former", "country": "XC", "decision": "0002"},
                {"text": "Old Za", "kind": "former", "country": "ZA"},
                {"text": "Xc town", "kind": "short", "country": "XC", "city": "Xc"},
            ]
        },
    }
    found = found_of(extra=extra)
    k = keyed(found)
    assert k[("iso:XA-H", "admin1-name", "Hill province")] is None
    assert k[("iso:XC", "alias:former", "Old Xc")] == "0002"
    texts = {t.text for t in found}
    assert not {"Elsewhere", "Old Za", "Xc town"} & texts
    assert [t.text for t in T.untraced(found, IDS)] == ["Hill province"]


def test_repo_override_rules_touching_a_contested_place_or_string_are_listed():
    rules = [
        ("aliases.json", "aliases", {"text": "The Hill", "means": "ne:1"}),
        ("aliases.json", "aliases", {"text": "Sea of Y", "means": "wikidata:Q9", "decision": "0003"}),
        ("aliases.json", "aliases", {"text": "Bay", "means": "geonames:1", "country": "XA"}),
    ]
    k = keyed(found_of(rules=rules))
    assert k[("ne:1", "override:aliases", "The Hill")] is None
    assert k[("wikidata:Q9", "override:aliases", "Sea of Y")] == "0003"  # says a contested name
    assert not any(t[2] == "Bay" for t in k)


def test_country_table_strings_trace_to_the_dataset_the_register_or_the_tables_citation():
    table = [
        ("iso:XC", "Xc", ("Occupied Xc", "Xc Republic", "Xc Land", "Province Xc"), {"Province Xc": "0002"}),
        ("iso:ZZ", "Zz", ("Zz Land",), {}),
    ]
    by_register = {"iso:XC": {"Xc Republic": {"0003"}}}
    found = found_of(countries=table, by_register=by_register)
    k = keyed(found)
    assert k[("iso:XC", "country-alias", "Occupied Xc")] == "0002"  # excluded_aliases says it
    assert k[("iso:XC", "country-alias", "Xc Republic")] == "0003"  # a record's answer says it
    assert k[("iso:XC", "country-alias", "Province Xc")] == "0002"  # the table cites it
    assert k[("iso:XC", "country-alias", "Xc Land")] is None
    assert ("iso:ZZ", "country-name", "Zz") not in k


def test_register_strings_reads_labels_and_answers():
    index = {
        "decisions": [
            {
                "id": "0001",
                "label": "Xc / Hill",
                "answers": {"de_facto": {"label": "Xc", "name": "Hill"}},
                "places": [{"id": "iso:XC"}],
            }
        ]
    }
    assert T.register_strings(index) == {"iso:XC": {"Xc / Hill": {"0001"}, "Xc": {"0001"}, "Hill": {"0001"}}}


def test_the_listing_is_deterministic():
    assert found_of() == found_of()
    line = found_of()[0].line({"0001": "proposed", "0002": "proposed", "0003": "approved"})
    assert line.split()[0] in IDS


def _real_index():
    index = datasets.root().parent / "decisions" / "index.json"
    if not index.is_file():
        pytest.skip(f"no decision register at {index}")
    return index


@needs_datasets
def test_every_contested_string_of_the_real_datasets_cites_a_decision():
    index = _real_index()
    statuses = T.statuses(index)
    found = T.trace(
        worldviews.load(),
        set(statuses),
        T.load_extra(datasets.root()),
        T.repo_rules(),
        T.country_table(),
        T.register_strings(json.loads(index.read_text(encoding="utf-8"))),
    )
    missing = T.untraced(found, set(statuses))
    assert missing == [], "\n".join(t.line(statuses) for t in missing)
    whats = {t.what.split(":")[0] for t in found}
    # view-specific names, dual water names, contested assignments and the TW/CN renames
    assert {"name", "assign", "unit-name", "label", "country-name"} <= whats
    k = keyed(found)
    assert k[("wikidata:Q12630", "name:US", "Gulf of America")]
    assert k[("iso:CN", "name:TW", "People's Republic of China")]
    assert k[("iso:CN-TW", "unit-name", "Taiwan")]
    # a view's names in its own languages cite the decision of its English name
    assert k[("ne:1159320857", "name:CN:zh-Hans", "藏南")] == "0012"
    assert k[("wikidata:Q27092", "name:KO:ko", "동해")] == "0033"
    assert k[("wikidata:Q34675", "name:SA:ar", "الخليج العربي")] == "0034"


@needs_datasets
def test_the_cli_exits_zero_on_the_real_datasets(capsys):
    _real_index()
    assert cli.main(["trace"]) == 0
    assert ", 0 untraced;" in capsys.readouterr().out
