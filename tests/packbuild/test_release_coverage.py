"""The compact coverage report a release carries (packbuild.release_coverage), from synthetic computed
and names reports: grades, depth, shares, names, gaps, views, languages and source dates."""

import json

import pytest

from packbuild import release_coverage
from packbuild.coverage import grade

SHARES = {"admin0:*": 1.0, "admin1:*": 1.0, "locality:*": 0.97}


def _entry(population, **shares):
    return {"population": population, "land_km2": 10.4, "population_share": {**SHARES, **shares}}


def computed_report(version="2026.12"):
    """A computed report: Canada in full, Germany, Russia, an unmeasured Antarctica, and China's view."""
    canada = {"admin2:*": 0.99, "admin3:*": 0.98, "metro:*": 0.7, "region:*": 0.3}
    counted = {"name": {"CA": [5, 5, 1.0]}}
    return {
        "schema": 1,
        "data_version": version,
        "computed": "2026-12-19",
        "worldviews": {
            "de_facto": {
                "countries": {
                    "-": _entry(3),
                    "AQ": {"population": 0, "land_km2": 12_000_000, "population_share": None},
                    "CA": _entry(38_000_000.4, **canada),
                    "DE": _entry(84_000_000, **{"admin2:*": 0.96}),
                    "RU": _entry(145_000_000),
                }
            },
            "CN": {"countries": {"-": _entry(1), "CN": _entry(9, **{"admin2:*": 0.5}), "TW": None}},
        },
        "features": {n: {"attributes": counted} for n in ("can/provinces", "can/csd", "can/fsa")},
        "english_names": {
            "countries": {
                "CA": {"features": {"english": 9, "source": 0, "romanized": 1, "latin": 2, "missing": 0}}
            }
        },
    }


def add_computed_report(data, version="2026.12"):
    """The report in `data`, a placewise-data checkout: what a release of `version` needs there."""
    path = data / "coverage" / "computed" / f"{version}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = computed_report(version)
    del doc["english_names"]  # the release notes have tests of their own
    path.write_text(json.dumps(doc))


NAMES = {
    "data_version": "2026.11.1",
    "shipped": {
        "feature_coverage": {
            "columns": ["features", "local", "local_non_en", "en", "population"],
            "countries": {"CA": {"city": [200, 190, 20, 180, 5], "poi": [9, 9, 9, 9, 0], "town": [0] * 5}},
        }
    },
}
POLICY = {"countries": {"CA": {"languages": ["en", "fr"]}, "DE": {"languages": ["de"]}}}
PACKS = {
    "world": {"kind": "base", "covers": ["*"], "sources": ["geonames", "placewise-regions"],
              "languages": {"en": 10, "fr": 4, "und": 99}},
    "can": {"kind": "country", "covers": ["CA"], "sources": ["geonames"], "languages": {"fr": 3}},
    "rus-sa": {"kind": "country", "covers": ["RU"], "share_alike": True, "layers": {"admin2": 5},
               "sources": ["openstreetmap"]},
    "world-names-ja": {"kind": "names", "covers": ["CA"], "sources": ["cldr"], "languages": {"ja": 7}},
}  # fmt: skip
LOCK = [
    {"source": "geonames", "retrieved": "2026-12-15"},
    {"source": "geonames", "retrieved": "2026-12-16"},
    {"source": "geonames", "retrieved": None},
]


@pytest.fixture
def doc():
    return release_coverage.build(computed_report(), PACKS, NAMES, POLICY, LOCK)


def test_it_says_what_it_is(doc):
    assert (doc["kind"], doc["schema"], doc["version"]) == ("placewise-coverage", 1, "2026.12")
    assert doc["computed"] == "2026-12-19" and doc["names_version"] == "2026.11.1"
    assert [x["level"] for x in doc["levels"]] == list(grade.LEVELS)


def test_a_country_is_graded_as_the_readme_map_grades_it(doc):
    canada, report = doc["countries"]["CA"], computed_report()
    g = grade.grade(report, "CA")
    assert (canada["level"], canada["why"]) == (g.level, g.why)
    assert [doc["extras"][i] for i in canada["extras"]] == list(g.extras)
    assert canada["depth"] == 3 and doc["countries"]["RU"]["depth"] == 1
    assert canada["population"] == 38_000_000 and canada["name"] == "Canada"


def test_shares_names_and_languages(doc):
    canada = doc["countries"]["CA"]
    assert canada["shares"]["admin2"] == 0.99 and "postal" not in canada["shares"]
    assert canada["languages"] == ["en", "fr"]
    assert canada["names"] == {"city": [200, 0.95, 0.9]}  # none of no towns; landmarks aren't shown
    assert canada["english"] == [9, 0, 1, 2, 0]
    assert doc["languages"] == {"en": 10, "fr": 7, "ja": 7}


def test_known_gaps(doc):
    def gaps(code):
        return {g["kind"]: g for g in doc["countries"][code]["gaps"]}

    assert gaps("CA") == {}
    assert gaps("RU")["share_alike"]["packs"] == ["rus-sa"]
    assert "counties or districts" in gaps("RU")["share_alike"]["text"]
    assert doc["countries"]["RU"]["opt_in"] == ["admin2"] and "opt_in" not in doc["countries"]["CA"]
    assert "depth" not in gaps("RU")  # the pack that has more says it better
    assert "European Environment Agency" in gaps("DE")["parks"]["text"]
    assert (
        gaps("DE")["accuracy"]["text"] == "The city is the nearest GeoNames point, not a municipal boundary."
    )
    assert list(gaps("AQ")) == ["unmeasured"]


def test_the_parks_gap_goes_when_the_pack_is_back():
    packs = {**PACKS, "eur-parks": {"kind": "parks", "covers": ["DE"], "sources": []}}
    doc = release_coverage.build(computed_report(), packs)
    assert "parks" not in {g["kind"] for g in doc["countries"]["DE"]["gaps"]}


def test_views_hold_only_what_differs_and_null_for_no_such_country(doc):
    assert doc["views"]["CN"]["CN"]["shares"]["admin2"] == 0.5
    assert doc["views"]["CN"]["TW"] is None
    assert "-" not in doc["countries"] and "-" not in doc["views"]["CN"]


def test_sources_have_their_newest_date_and_the_day_they_are_due_for_review(doc):
    assert doc["sources"]["geonames"] == {
        "retrieved": "2026-12-16",
        "updates": "unknown",
        "review_by": "2027-12-16",
        "packs": ["can", "world"],
    }
    assert doc["sources"]["placewise-regions"]["retrieved"] is None
    assert doc["sources"]["placewise-regions"]["review_by"] is None  # no checkout: no edit date
    assert "cldr" not in doc["sources"]  # names packs' sources aren't listed pack by pack


@pytest.fixture
def data(tmp_path):
    for path, body in {
        "coverage/computed/2026.12.json": computed_report(),
        "coverage/names/2026.11.1.json": NAMES,
        "coverage/names/2026.9.1.json": {},
        "coverage/names/2027.01.json": {},
        "datasets/languages/world.json": POLICY,
        "sources.lock.json": {"inputs": LOCK},
    }.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(json.dumps(body))
    return tmp_path


def test_from_a_checkout_with_the_newest_names_report_before_it(data, doc):
    assert release_coverage.from_data(data, "2026.12", PACKS) == doc
    assert release_coverage.from_data(data, "2026.11", PACKS) is None


def test_a_checkout_gives_each_source_its_cadence_from_its_research_record(data):
    record = data / "research" / "sources" / "geonames.md"
    record.parent.mkdir(parents=True)
    record.write_text("---\nupdates: daily\n---\n\n# geonames\n")
    got = release_coverage.from_data(data, "2026.12", PACKS)["sources"]["geonames"]
    assert (got["updates"], got["review_by"]) == ("daily", "2027-03-16")


def test_the_command_writes_it_beside_the_index(data, tmp_path, capsys):
    index = tmp_path / "release" / "index-v3.json"
    index.parent.mkdir()
    index.write_text(json.dumps({"schema": 3, "version": "2026.12", "packs": PACKS}))
    assert release_coverage.main([str(index), "--data", str(data)]) == 0
    made = index.parent / "coverage-2026.12.json"
    assert str(made) in capsys.readouterr().out
    assert json.loads(made.read_bytes())["countries"]["CA"]["level"] == 6
