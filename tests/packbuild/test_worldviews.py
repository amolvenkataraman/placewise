"""packbuild.worldviews: the worldview dataset's checks (placewise-data#8).

Synthetic documents over made-up places, a register of two views and a few records, and made-up
pack ids; plus the real dataset when a placewise-data checkout is beside this one (its pack checks
are in tests/e2e/test_e2e_worldviews_dataset.py).
"""

import copy
import json

import pytest
from datasets_kit import needs_datasets

from packbuild import datasets, worldviews
from packbuild.worldviews import PackIds, Register, check

SRC = {"ne": {"title": "Natural Earth", "url": "https://example.org/ne"}}
ALL_FILES = frozenset(worldviews.repo_path(k) for k in worldviews.FILES)


def register(**pins):
    """Records 0001-0003 pinning every file, unless `pins` says otherwise (id -> paths)."""
    ids = {"0001", "0002", "0003"}
    return Register(
        ids=frozenset(ids),
        views=frozenset({"AA", "BB"}),
        pins={i: frozenset(pins.get(i, ALL_FILES)) for i in ids},
    )


def head(**body):
    return {"schema": 1, "sources": copy.deepcopy(SRC), **body}


def docs():
    return {
        "areas": head(
            areas={
                "ne:1": {
                    "ne_name": "Contested Hill",
                    "holder": "XA",
                    "views": {"AA": {"country": "XB", "admin1": "iso:XB-N"}},
                    "claimants": ["XA", "XB"],
                    "decision": "0001",
                    "sources": ["ne"],
                },
            }
        ),
        "units": head(
            units={
                "iso:XC": {
                    "ne_name": "Xc",
                    "holder": "XC",
                    "views": {"BB": {"country": "XA", "admin1": "iso:XA-C", "demote": True}},
                    "decision": "0002",
                    "sources": ["ne"],
                }
            }
        ),
        "subdivisions": head(
            subdivisions={
                "iso:XA-H": {
                    "ne_country": "XA",
                    "holder": "XA",
                    "area": "ne:1",
                    "views": {"AA": {"country": "XB", "admin1": None}},
                    "decision": "0001",
                    "sources": ["ne"],
                }
            },
            view_only={
                "iso:XA-C": {"name": "Xc province", "country": "XA", "decision": "0002", "sources": ["ne"]}
            },
        ),
        "names": head(
            names={
                "ne:1": {
                    "kind": "area",
                    "default": "Contested Hill",
                    "views": {"AA": "Hill of B"},
                    "decision": "0001",
                    "sources": ["ne"],
                },
                "wikidata:Q1": {
                    "kind": "water",
                    "default": "Sea of X (Sea of Y)",
                    "views": {"BB": "Sea of Y"},
                    "decision": "0003",
                    "sources": ["ne"],
                },
            }
        ),
        "maritime": head(
            disputes={
                "hill-waters": {
                    "name": "Contested Hill",
                    "areas": ["ne:1"],
                    "holder": "XA",
                    "claimants": ["XA", "XB"],
                    "views": {"AA": "XB"},
                    "eez": [
                        {
                            "mrgid": 1,
                            "name": "Overlapping claim Hill",
                            "pol_type": "Overlapping claim",
                            "sovereigns": ["XA", "XB"],
                            "decision": "0003",
                        }
                    ],
                    "decision": "0003",
                    "sources": ["ne"],
                }
            }
        ),
        "overrides": head(
            overrides=[
                {
                    "id": "wikidata:Q1",
                    "lang": "en",
                    "name": "Sea of X (Sea of Y)",
                    "replaces": "Sea of X",
                    "source": "ne",
                    "rule": "2c",
                    "decision": "0003",
                    "rationale": "dual name",
                },
            ],
            excluded_aliases=[
                {
                    "id": "iso:XC",
                    "lang": "en",
                    "name": "Occupied Xc",
                    "source": "ne",
                    "action": "exclude",
                    "decision": "0002",
                    "reason": "characterising",
                },
            ],
        ),
    }


def packs(**changes):
    """Pack ids agreeing with docs(): NE gives the hill to XA (own code) and to XB under AA."""
    p = {
        "countries": {
            "iso:XA": {"id": "iso:XA", "adm0_a3": "XAA", "adm0_a3_aa": "XAA", "adm0_a3_bb": "XAA"},
            "iso:XB": {"id": "iso:XB", "adm0_a3": "XBB", "adm0_a3_aa": "XBB", "adm0_a3_bb": "XBB"},
            "iso:XC": {"id": "iso:XC", "adm0_a3": "XCC", "adm0_a3_aa": "XCC", "adm0_a3_bb": "XAA"},
        },
        "admin1": {"iso:XA-H": "XA", "iso:XB-N": "XB"},
        "areas": {
            "ne:1": {
                "id": "ne:1",
                "name": "Contested Hill",
                "adm0_a3": "XAA",
                "adm0_a3_aa": "XBB",
                "adm0_a3_bb": "-99",
            }
        },
        "views": frozenset({"AA", "BB"}),
        "water": frozenset({"wikidata:Q1"}),
    }
    p.update(changes)
    return PackIds(**p)


def test_a_valid_dataset_has_no_problems():
    assert check(docs(), register()) == []
    assert check(docs(), register(), packs()) == []


def test_an_unknown_view_code_fails():
    d = docs()
    d["areas"]["areas"]["ne:1"]["views"]["ZZ"] = {"country": "XB"}
    d["names"]["names"]["ne:1"]["views"]["de_facto"] = "Hill"
    problems = check(d, register())
    assert "areas.json ne:1 views ZZ: unknown view code 'ZZ' (not in the register's view codes)" in problems
    assert any("names.json ne:1 views de_facto: de_facto is the entry itself" in p for p in problems)


def test_an_unknown_decision_id_fails():
    d = docs()
    d["units"]["units"]["iso:XC"]["decision"] = "0999"
    d["maritime"]["disputes"]["hill-waters"]["eez"][0]["decision"] = "3"
    problems = check(d, register())
    assert "units.json iso:XC: decision 0999 is not in the decision register" in problems
    assert "maritime.json hill-waters eez 1: decision must be a four-digit register id" in problems


def test_a_decision_must_pin_the_file_citing_it():
    problems = check(docs(), register(**{"0002": {worldviews.repo_path("subdivisions")}}))
    assert problems == [
        "units.json iso:XC: decision 0002 does not pin datasets/worldviews/units.json "
        "(add it to the record's datasets)",
        "overrides.json excluded_aliases[0]: decision 0002 does not pin datasets/names/overrides.json "
        "(add it to the record's datasets)",
    ]


def test_ids_missing_from_the_packs_fail():
    d = docs()
    d["areas"]["areas"]["ne:2"] = copy.deepcopy(d["areas"]["areas"]["ne:1"])
    d["areas"]["areas"]["ne:1"]["views"]["AA"]["admin1"] = "iso:XB-Q"
    d["names"]["names"]["wikidata:Q2"] = d["names"]["names"].pop("wikidata:Q1")
    problems = check(d, register(), packs())
    assert "areas.json ne:2: not an area of the world pack's worldviews layer" in problems
    assert (
        "areas.json ne:1 views AA: admin-1 iso:XB-Q is neither in the world pack nor a view_only unit"
        in problems
    )
    assert "names.json wikidata:Q2: not an id of the packs" in problems


def test_every_pack_area_needs_an_entry():
    p = packs()
    p.areas["ne:3"] = {
        "id": "ne:3",
        "name": "Far Shoal",
        "adm0_a3": "XBB",
        "adm0_a3_aa": "XBB",
        "adm0_a3_bb": "XBB",
    }
    assert "areas.json: no entry for the world pack's area ne:3 (Far Shoal)" in check(docs(), register(), p)


def test_a_departure_from_natural_earth_must_record_its_code():
    d = docs()
    d["areas"]["areas"]["ne:1"]["views"]["BB"] = {"country": "XB"}
    assert check(d, register(), packs()) == [
        "areas.json ne:1 views BB: gives XB but Natural Earth's column says -99 (XA); record it in ne",
        "subdivisions.json iso:XA-H views BB: gives XA, its area ne:1 gives XB",
        "maritime.json hill-waters views BB: gives XA, its area ne:1 gives XB",
    ]
    d["areas"]["areas"]["ne:1"]["views"]["BB"]["ne"] = "-99"
    d["subdivisions"]["subdivisions"]["iso:XA-H"]["views"]["BB"] = {"country": "XB"}
    d["maritime"]["disputes"]["hill-waters"]["views"]["BB"] = "XB"
    assert check(d, register(), packs()) == []
    d["areas"]["areas"]["ne:1"]["views"]["BB"]["ne"] = "XAA"
    assert check(d, register(), packs()) == [
        "areas.json ne:1 views BB: ne XAA but Natural Earth's column says -99"
    ]


def test_a_view_only_unit_is_one_the_pack_lacks():
    d = docs()
    d["subdivisions"]["view_only"]["iso:XA-H"] = d["subdivisions"]["view_only"].pop("iso:XA-C")
    d["units"]["units"]["iso:XC"]["views"]["BB"]["admin1"] = "iso:XA-H"
    problems = check(d, register(), packs())
    assert (
        "subdivisions.json view_only iso:XA-H: the world pack has this admin-1: it is no view-only unit"
        in problems
    )


def test_the_files_must_agree_with_each_other():
    d = docs()
    d["subdivisions"]["subdivisions"]["iso:XA-H"]["views"]["AA"]["country"] = "XA"
    d["maritime"]["disputes"]["hill-waters"]["holder"] = "XB"
    d["names"]["names"]["wikidata:Q1"]["default"] = "Sea of X"
    d["areas"]["areas"]["ne:1"]["claimants"] = ["XA"]
    problems = check(d, register())
    assert "subdivisions.json iso:XA-H views AA: gives XA, its area ne:1 gives XB" in problems
    assert "maritime.json hill-waters views de_facto: gives XB, its area ne:1 gives XA" in problems
    assert (
        "names.json wikidata:Q1: default 'Sea of X' but overrides.json gives 'Sea of X (Sea of Y)'"
        in problems
    )
    assert "areas.json ne:1: claimants lack XB, which an answer gives" in problems


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda d: d["areas"].update(colour="red"), "datasets/worldviews/areas.json: unknown keys colour"),
        (lambda d: d["units"].update(schema=2), "datasets/worldviews/units.json: schema must be 1"),
        (
            lambda d: d["areas"]["sources"]["ne"].pop("url"),
            "datasets/worldviews/areas.json sources ne: needs a url",
        ),
        (
            lambda d: d["areas"]["areas"]["ne:1"].update(sources=["nowhere"]),
            "areas.json ne:1: unknown source 'nowhere'",
        ),
        (
            lambda d: d["areas"]["areas"]["ne:1"].update(holder="Xa"),
            "areas.json ne:1: 'Xa' is not a country code",
        ),
        (
            lambda d: d["units"]["units"]["iso:XC"]["views"]["BB"].update(demote="yes"),
            "demote must be true or false",
        ),
        (
            lambda d: d["names"]["names"]["ne:1"]["views"].update(AA="Contested Hill"),
            "the same as the default",
        ),
        (lambda d: d["names"]["names"]["ne:1"].update(kind="hill"), "names.json ne:1: kind must be one of"),
        (
            lambda d: d["maritime"]["disputes"]["hill-waters"]["eez"][0].update(pol_type="Zone"),
            "pol_type must be",
        ),
        (
            lambda d: d["overrides"]["overrides"].append(copy.deepcopy(d["overrides"]["overrides"][0])),
            "overridden twice",
        ),
        (
            lambda d: d["overrides"]["overrides"][0].update(rule="seven"),
            "rule must name a rule of decision 0001",
        ),
        (
            lambda d: d["overrides"]["excluded_aliases"][0].update(action="replace"),
            "a replacement is given exactly",
        ),
        (
            lambda d: d["subdivisions"]["view_only"]["iso:XA-C"].update(country="XB"),
            "not a subdivision code of XB",
        ),
    ],
)
def test_structure_problems(change, expected):
    d = docs()
    change(d)
    assert any(expected in p for p in check(d, register())), check(d, register())


def test_a_claimant_need_not_be_a_pack_unit_but_an_answer_must():
    p = packs()
    d = docs()
    d["areas"]["areas"]["ne:1"]["claimants"].append("TK")  # an ISO country the world pack folds into NZ
    assert check(d, register(), p) == []
    d["areas"]["areas"]["ne:1"]["views"]["AA"]["country"] = "TK"
    assert any("country TK is not in the world pack" in x for x in check(d, register(), p))


# --- the real dataset ------------------------------------------------------------------------


def _real():
    if not worldviews.path("areas").is_file():
        pytest.skip(f"no worldview dataset at {worldviews.path('areas').parent}")
    index = datasets.root().parent / "decisions" / worldviews.register_index.NAME
    if not index.is_file():
        pytest.skip(f"no decision register at {index}")
    return worldviews.load(), Register.beside()


@needs_datasets
def test_the_real_dataset_is_valid_without_the_packs():
    docs_, reg = _real()
    assert check(docs_, reg) == []


@needs_datasets
def test_the_real_dataset_covers_the_contested_calls():
    docs_, _ = _real()
    assert len(docs_["areas"]["areas"]) == 99
    units = docs_["units"]["units"]
    assert units["iso:TW"]["views"]["CN"] == {"country": "CN", "admin1": "iso:CN-TW"}
    assert units["iso:HK"]["views"]["CN"]["country"] == "CN"
    crimea = docs_["subdivisions"]["subdivisions"]["iso:UA-43"]
    assert crimea["holder"] == "RU" and crimea["views"]["US"] == {"country": "UA"}
    assert docs_["names"]["names"]["wikidata:Q12630"]["views"] == {"US": "Gulf of America"}
    assert "spratly-islands" in docs_["maritime"]["disputes"]


@needs_datasets
def test_the_schema_matches_the_checks():
    """schema.json (for other tools) and the checks here accept the same keys."""
    path = datasets.path(worldviews.FOLDER, "schema.json")
    if not path.is_file():
        pytest.skip("placewise-data has no datasets/worldviews/schema.json yet")
    from packbuild.worldviews import rules as c

    defs = json.loads(path.read_text(encoding="utf-8"))["$defs"]
    assert set(defs["area"]["properties"]) == c.AREA_KEYS
    assert set(defs["unit"]["properties"]) == c.UNIT_KEYS
    assert set(defs["subdivision"]["properties"]) == c.SUB_KEYS
    assert set(defs["viewOnly"]["properties"]) == c.VIEW_ONLY_KEYS
    assert set(defs["viewAnswer"]["properties"]) == c.VIEW_KEYS
    assert set(defs["source"]["properties"]) == c.SOURCE_KEYS
    assert set(defs["name"]["properties"]) == c.NAME_KEYS
    assert set(defs["dispute"]["properties"]) == c.DISPUTE_KEYS
    assert set(defs["override"]["properties"]) == c.OVERRIDE_KEYS
    assert set(defs["excludedAlias"]["properties"]) == c.EXCLUDED_KEYS
    for key, top in c.TOP.items():
        assert set(defs[f"{key}File"]["properties"]) == top


# --- ne_name against Natural Earth's own name fields ------------------------------------------


def _ne(**unit_changes):
    from packbuild.worldviews.ne_names import NaturalEarth

    unit = {"NAME": "Xc", "NAME_LONG": "Xc Republic", "ADMIN": "Xc", "NAME_EN": "Xc"}
    unit.update(unit_changes)
    return NaturalEarth(units={"iso:XC": unit}, areas={"ne:1": {"BRK_NAME": "﻿Contested Hill"}})


def test_ne_names_that_match_a_name_field_pass():
    assert check(docs(), register(), ne=_ne()) == []
    d = docs()
    d["units"]["units"]["iso:XC"]["ne_name"] = "xc republic"  # case and spacing aside
    assert check(d, register(), ne=_ne()) == []


def test_a_name_en_naming_another_place_fails():
    """units.json's ne:PGA said "Wake Island", Natural Earth's NAME_EN for the Spratly Islands."""
    d = docs()
    d["units"]["units"]["iso:XC"]["ne_name"] = "Wake Island"
    ne = _ne(NAME="Spratly Is.", NAME_LONG="Spratly Islands", ADMIN="Spratly Islands", NAME_EN="Wake Island")
    problems = check(d, register(), ne=ne)
    assert problems == [
        "units.json iso:XC: ne_name 'Wake Island' is not Natural Earth's (NAME 'Spratly Is.', "
        "NAME_LONG 'Spratly Islands', ADMIN 'Spratly Islands', NAME_EN 'Wake Island')"
    ]
    d["units"]["units"]["iso:XC"]["ne_name"] = "Spratly Islands"
    assert check(d, register(), ne=ne) == []


def test_a_name_en_sharing_a_word_with_the_row_passes():
    d = docs()
    d["units"]["units"]["iso:XC"]["ne_name"] = "Scarborough Shoal"
    reef = "Scarborough Reef"
    ne = _ne(NAME=reef, NAME_LONG=reef, ADMIN=reef, NAME_EN="Scarborough Shoal")
    assert check(d, register(), ne=ne) == []


def test_area_labels_are_the_brk_name_with_the_builds_corrections():
    from packbuild.worldviews.ne_names import NaturalEarth

    d = docs()
    assert check(d, register(), ne=_ne()) == []  # the byte-order mark aside
    d["areas"]["areas"]["ne:1"]["ne_name"] = "Shaksgam Valley"
    ne = NaturalEarth(units=_ne().units, areas={"ne:1": {"BRK_NAME": "Shaksam Valley"}})
    assert check(d, register(), ne=ne) == []  # AREA_NAMES corrects Natural Earth's typo
    d["areas"]["areas"]["ne:1"]["ne_name"] = "Siachen Glacier"
    assert any("ne:1: ne_name 'Siachen Glacier'" in p for p in check(d, register(), ne=ne))


def test_an_id_natural_earth_lacks_fails():
    from packbuild.worldviews.ne_names import NaturalEarth

    problems = check(docs(), register(), ne=NaturalEarth(units={}, areas={}))
    assert any("iso:XC: no unit of Natural Earth's countries file" in p for p in problems)
    assert any("ne:1: no area of Natural Earth's disputed areas" in p for p in problems)


@needs_datasets
def test_the_real_dataset_labels_are_natural_earths():
    from packbuild.worldviews.ne_names import NaturalEarth

    docs_, reg = _real()
    ne = NaturalEarth.from_archive()
    if ne is None:
        pytest.skip("no Natural Earth files in the raw archive ($PACKBUILD_ARCHIVE)")
    assert check(docs_, reg, ne=ne) == []
    assert docs_["units"]["units"]["ne:PGA"]["ne_name"] == "Spratly Islands"
