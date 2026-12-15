"""packbuild.languages: the language policy dataset's checks, its lookup and the CLDR seed.

Synthetic documents over a few made-up countries (XA, XB, XC), plus the real dataset when a
placewise-data checkout is beside this one (its world-pack checks are in tests/e2e).
"""

import copy
import json
import re

import pytest
from datasets_kit import needs_datasets

from packbuild import datasets, languages

REQUIRED = {"XA", "XB", "XC"}


def world(**changes):
    doc = {
        "schema": 1,
        "sources": {
            "cldr": {"title": "CLDR territoryInfo", "archived": "cldr/2026-12-15/territory_info/x.json"},
            "law": {"title": "A language law", "url": "https://example.org/law"},
        },
        "tags": {
            "aa": "Afar",
            "en": "English",
            "fr": "French",
            "zh-Hans": "Chinese (Simplified)",
            "zh-Hant-HK": "Chinese (Traditional, Hong Kong)",
            "sr-Cyrl": "Serbian (Cyrillic)",
            "sr-Latn": "Serbian (Latin)",
        },
        "countries": {
            "XA": {"languages": ["fr", "en"], "sources": ["cldr"]},
            "XB": {
                "languages": ["zh-Hant-HK", "en"],
                "sources": ["cldr", "law"],
                "alternates": {"zh-Hant-HK": ["zh-Hans"]},
                "decision": "0046",
            },
            "XC": {"languages": ["sr-Cyrl", "sr-Latn"], "sources": ["cldr"]},
        },
        "areas": {
            "area:Somewhere": {
                "holder": "XA",
                "languages": ["fr"],
                "sources": ["cldr"],
                "views": {"XB": ["en", "fr"]},
            },
            "ne:XNE": {"holder": None, "languages": ["aa"], "sources": ["law"]},
        },
    }
    doc.update(changes)
    return doc


def country_doc(**changes):
    doc = {
        "schema": 1,
        "country": "XA",
        "sources": {"census": {"title": "A census", "url": "https://example.org/census"}},
        "subdivisions": {"iso:XA-N": {"languages": ["en", "fr"], "sources": ["cldr", "census"]}},
        "_file": "xa.json",
    }
    doc.update(changes)
    return doc


def check(w, countries=None, **kw):
    return languages.check(w, countries, required=REQUIRED, **kw)


def test_a_valid_dataset_has_no_problems():
    assert check(world(), {"XA": country_doc()}) == []


@pytest.mark.parametrize(
    ("tag", "fine"),
    [
        ("en", True),
        ("zh-Hant-HK", True),
        ("fa-AF", True),
        ("es-419", True),
        ("ca-ES-valencia", True),
        ("sr-Cyrl", True),
        ("EN", False),
        ("zh-hant", False),
        ("zh", False),  # Chinese always says its script
        ("und", False),
        ("local", False),
        ("en_US", False),
        ("", False),
    ],
)
def test_tags_must_be_canonical_bcp47(tag, fine):
    assert (languages.tag_problems(tag) == []) is fine


def test_every_country_needs_an_entry_and_no_other_code_has_one():
    w = world()
    del w["countries"]["XC"]
    w["countries"]["QQ"] = {"languages": ["en"], "sources": ["cldr"]}
    problems = check(w)
    assert "world.json: no entry for country XC" in problems
    assert "world.json countries QQ: not an ISO 3166-1 alpha-2 code" in problems


def test_the_real_required_set_is_iso_3166_plus_kosovo():
    required = languages.countries_required()
    assert {"HK", "MO", "TW", "CN", "XK", "AQ"} <= required
    assert len(required) == 250


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({"languages": [], "sources": ["cldr"]}, "languages must be a non-empty list"),
        ({"languages": ["en", "en"], "sources": ["cldr"]}, "a language listed twice"),
        ({"languages": ["de"], "sources": ["cldr"]}, "de is not in world.json's tags"),
        ({"languages": ["en"], "sources": []}, "needs at least one source"),
        ({"languages": ["en"], "sources": ["nowhere"]}, "unknown source 'nowhere'"),
        ({"languages": ["en"], "sources": ["cldr"], "decision": "46"}, "four-digit register id"),
        ({"languages": ["en"], "sources": ["cldr"], "colour": "red"}, "unknown keys colour"),
        (
            {"languages": ["en"], "sources": ["cldr"], "alternates": {"fr": ["en"]}},
            "alternates for 'fr', which is not in languages",
        ),
        (
            {"languages": ["zh-Hans", "en"], "sources": ["cldr"], "alternates": {"zh-Hans": ["fr"]}},
            "alternate fr is not a form of zh-Hans",
        ),
        (
            {"languages": ["sr-Cyrl", "en"], "sources": ["cldr"], "alternates": {"sr-Cyrl": ["sr-Cyrl"]}},
            "alternate sr-Cyrl is already in languages",
        ),
    ],
)
def test_entry_problems(entry, expected):
    w = world()
    w["tags"]["sr"] = "Serbian"
    w["countries"]["XA"] = entry
    problems = check(w)
    assert any(expected in p for p in problems), problems


def test_one_language_in_two_forms_must_say_which_is_which():
    w = world()
    w["tags"]["sr"] = "Serbian"
    w["countries"]["XC"]["languages"] = ["sr", "sr-Latn"]
    assert any("sr appears in several forms" in p for p in check(w))


def test_declared_tags_must_be_used_and_named():
    w = world()
    w["tags"]["de"] = "German"
    w["tags"]["fr"] = " "
    problems = check(w)
    assert "world.json tags: de is declared but no entry uses it" in problems
    assert "world.json tags: fr needs its English name" in problems


def test_sources_need_a_title_and_a_url_or_archived_path():
    w = world()
    w["sources"]["bare"] = {"title": "Nothing to find it by"}
    w["sources"]["untitled"] = {"url": "https://example.org"}
    problems = check(w)
    assert "world.json sources bare: needs a url or an archived path" in problems
    assert "world.json sources untitled: needs a title" in problems


def test_areas_need_a_holder_a_known_view_and_a_valid_id():
    w = world()
    w["areas"]["area:Somewhere"]["holder"] = "QQ"
    w["areas"]["area:Somewhere"]["views"] = {"ZZ": ["fr"]}
    w["areas"]["Somewhere else"] = {"holder": None, "languages": ["fr"], "sources": ["cldr"]}
    w["areas"]["ne:XNE"].pop("holder")
    problems = check(w, views={"XB"})
    assert any("holder 'QQ' is neither a country code" in p for p in problems)
    assert any("view 'ZZ' is not a view of the world pack" in p for p in problems)
    assert any("Somewhere else: area ids are" in p for p in problems)
    assert "world.json areas ne:XNE: needs a holder (null for no country)" in problems


def test_an_area_may_be_held_by_a_natural_earth_unit_with_an_entry():
    w = world()
    w["areas"]["area:Breakaway"] = {"holder": "ne:XNE", "languages": ["aa"], "sources": ["law"]}
    assert check(w) == []


def test_every_area_of_the_world_pack_needs_an_entry_and_none_is_stale():
    problems = check(world(), areas={"area:Somewhere", "area:Elsewhere"})
    assert "world.json: no entry for area area:Elsewhere" in problems
    assert "world.json areas ne:XNE: not in the world pack" in problems


def test_subdivisions_are_admin1_units_of_their_own_country():
    doc = country_doc()
    doc["subdivisions"]["iso:XB-S"] = {"languages": ["fr"], "sources": ["census"]}
    doc["subdivisions"]["iso:XA-OLD"] = {"languages": ["fr"], "sources": ["census"]}
    doc["subdivisions"]["XA-E"] = {"languages": ["fr"], "sources": ["census"]}
    admin1 = {"iso:XA-N": "XA", "iso:XB-S": "XB"}
    problems = check(world(), {"XA": doc}, admin1=admin1)
    assert "xa.json iso:XB-S: the world pack puts it in XB, not XA" in problems
    assert "xa.json iso:XA-OLD: not an admin-1 id of the world pack" in problems
    assert any(p.startswith("xa.json XA-E: not a world pack admin-1 id") for p in problems)
    # without the pack, the prefix still has to be the country's
    assert "xa.json iso:XB-S: not a subdivision of XA" in check(world(), {"XA": doc})


def test_a_country_file_resolves_world_sources_and_may_not_shadow_them():
    doc = country_doc(sources={"cldr": {"title": "shadow", "url": "https://example.org"}})
    problems = check(world(), {"XA": doc})
    assert "xa.json: sources cldr are already world.json's" in problems


def test_a_country_file_needs_a_world_entry_and_subdivisions():
    problems = check(world(), {"QQ": country_doc(country="QQ", subdivisions={}, _file="qq.json")})
    assert "qq.json: country 'QQ' has no world.json entry" in problems
    assert "qq.json: no subdivisions" in problems


def test_a_real_country_file_is_named_by_its_alpha3(tmp_path):
    w = world()
    w["countries"]["IN"] = {"languages": ["en"], "sources": ["cldr"]}
    doc = country_doc(country="IN", _file="india.json")
    doc["subdivisions"] = {"iso:IN-TN": {"languages": ["en"], "sources": ["cldr"]}}
    problems = languages.check(w, {"IN": doc}, required=REQUIRED | {"IN"})
    assert "india.json: the file of IN is ind.json" in problems


def test_policy_lookup_prefers_area_then_admin1_then_country():
    sub = country_doc()
    policy = languages.Policy(world(), {"XA": sub})
    assert policy.languages("XA") == ("fr", "en")
    assert policy.languages("XA", "iso:XA-N") == ("en", "fr")
    assert policy.languages("XA", "iso:XA-S") == ("fr", "en")  # no entry: the country's
    assert policy.languages("XA", "iso:XA-N", area="area:Somewhere") == ("fr",)
    assert policy.languages("XA", "iso:XA-N", area="area:Somewhere", view="XB") == ("en", "fr")
    assert policy.languages("XA", area="area:Somewhere", view="XC") == ("fr",)
    assert policy.languages("QQ") == ()
    assert policy.all_languages("XA") == ("fr", "en")
    assert policy.alternates["XB"] == {"zh-Hant-HK": ["zh-Hans"]}


def test_load_reads_world_and_every_country_file(tmp_path):
    (tmp_path / "world.json").write_text(json.dumps(world()), encoding="utf-8")
    (tmp_path / "schema.json").write_text("{}", encoding="utf-8")
    doc = country_doc()
    doc.pop("_file")
    (tmp_path / "xa.json").write_text(json.dumps(doc), encoding="utf-8")
    loaded = languages.load_countries(tmp_path)
    assert list(loaded) == ["XA"] and loaded["XA"]["_file"] == "xa.json"
    assert check(languages.load("world", tmp_path), loaded) == []


# --- the CLDR seed ------------------------------------------------------------------------------

TERRITORY_INFO = {
    "XA": {
        "languagePopulation": {
            "fr": {"_populationPercent": "40", "_officialStatus": "official"},
            "en": {"_populationPercent": "60", "_officialStatus": "official"},
            "aa": {"_populationPercent": "90"},
        }
    },
    "HK": {
        "languagePopulation": {
            "zh_Hant": {"_populationPercent": "95", "_officialStatus": "official"},
            "en": {"_populationPercent": "51", "_officialStatus": "official"},
            "yue": {"_populationPercent": "90"},
        }
    },
    "CN": {"languagePopulation": {"zh": {"_populationPercent": "90", "_officialStatus": "official"}}},
    "RS": {
        "languagePopulation": {
            "sr": {"_populationPercent": "99", "_officialStatus": "official"},
            "sr_Latn": {"_populationPercent": "99", "_officialStatus": "official"},
        }
    },
    "PK": {"languagePopulation": {"pa": {"_populationPercent": "70", "_officialStatus": "official"}}},
    "XZ": {"languagePopulation": {"aa": {"_populationPercent": "30"}, "fr": {"_populationPercent": "20"}}},
    "001": {"languagePopulation": {"en": {"_populationPercent": "20"}}},
}
LIKELY = {
    "zh": "zh-Hans-CN",
    "zh-HK": "zh-Hant-HK",
    "sr": "sr-Cyrl-RS",
    "pa": "pa-Guru-IN",
    "pa-PK": "pa-Arab-PK",
    "en": "en-Latn-US",
    "fr": "fr-Latn-FR",
}


def test_seed_takes_official_languages_by_speakers_and_the_spelling_subtags():
    seeded = languages.seed(TERRITORY_INFO, LIKELY)
    assert seeded["XA"] == ["en", "fr"]  # official only, most spoken first
    assert seeded["HK"] == ["zh-Hant-HK", "en"]
    assert seeded["CN"] == ["zh-Hans"]
    assert seeded["RS"] == ["sr-Cyrl", "sr-Latn"]
    assert seeded["PK"] == ["pa-Arab"]  # written in another script than the language's default
    assert seeded["XZ"] == ["aa"]  # no official language: the most spoken
    assert "001" not in seeded


def test_cldr_tag_check_reports_unknown_languages_and_scripts():
    problems = languages.cldr_tag_problems(["zh-Hans", "pa-Arab", "qqq", "sr-Zzzz"], LIKELY)
    assert problems == [
        "qqq: language 'qqq' is not in CLDR's likelySubtags",
        "sr-Zzzz: script 'Zzzz' is not in CLDR's likelySubtags",
    ]


# --- the real dataset ---------------------------------------------------------------------------


@needs_datasets
def test_the_real_dataset_is_valid_without_the_world_pack():
    folder = datasets.path(languages.FOLDER)
    if not folder.is_dir():
        pytest.skip("placewise-data has no datasets/languages yet")
    assert languages.check(languages.load("world"), languages.load_countries()) == []


@needs_datasets
def test_the_schema_matches_the_checks():
    """schema.json (for other tools) and the checks here accept the same keys and tag syntax."""
    path = datasets.path(languages.FOLDER, "schema.json")
    if not path.is_file():
        pytest.skip("placewise-data has no datasets/languages/schema.json yet")
    defs = json.loads(path.read_text(encoding="utf-8"))["$defs"]
    assert set(defs["world"]["properties"]) == languages.WORLD_KEYS
    assert set(defs["country"]["properties"]) == languages.COUNTRY_KEYS
    assert set(defs["entry"]["properties"]) == languages.ENTRY_KEYS
    assert set(defs["area"]["properties"]) == languages.AREA_KEYS
    assert set(defs["source"]["properties"]) == languages.SOURCE_KEYS
    pattern = re.compile(defs["tag"]["pattern"])
    for tag in ("en", "zh-Hant-HK", "es-419", "ca-ES-valencia", "EN", "zh-hant", "en_US"):
        assert bool(pattern.match(tag)) == bool(languages._TAG.match(tag)), tag


def test_check_does_not_change_its_input():
    w, doc = world(), country_doc()
    before = copy.deepcopy((w, doc))
    check(w, {"XA": doc}, admin1={"iso:XA-N": "XA"}, areas={"area:Somewhere", "ne:XNE"})
    assert (w, doc) == before
