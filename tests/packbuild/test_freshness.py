"""How fresh each source of a release is (packbuild.freshness): the date its data is of, how often its
upstream publishes, the day it is due for review, and the records that say so."""

import os
import subprocess

import pytest

from packbuild import datasets, freshness
from packbuild.sources import SOURCES


def _record(root, sid, front):
    path = root / "research" / "sources" / f"{sid}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    head = "".join(f"{k}: {v}\n" for k, v in front.items())
    path.write_text(f"---\n{head}---\n\n# {sid}\n" if front else f"# {sid}\n")


def test_months_are_added_to_the_last_day_a_month_has():
    assert freshness.add_months("2026-12-15", 3) == "2027-03-15"
    assert freshness.add_months("2026-11-30", 3) == "2027-02-28"
    assert freshness.add_months("2027-11-30", 3) == "2028-02-29"
    assert freshness.add_months("2026-01-31", 12) == "2027-01-31"


def test_the_review_interval_follows_how_often_the_upstream_publishes():
    assert freshness.REVIEW_MONTHS["daily"] == freshness.REVIEW_MONTHS["quarterly"] == 3
    assert freshness.REVIEW_MONTHS["semiannual"] == 6
    yearly = ("annual", "multiyear", "irregular", "unknown", "curated")
    assert {freshness.REVIEW_MONTHS[k] for k in yearly} == {12}


def test_a_downloaded_source_is_due_its_cadence_after_its_newest_download():
    e = freshness.entry({"updates": "daily"}, retrieved="2026-12-15")
    assert e == {"retrieved": "2026-12-15", "updates": "daily", "review_by": "2027-03-15"}


def test_a_review_that_found_nothing_newer_counts_from_its_day():
    e = freshness.entry({"updates": "annual", "reviewed": "2027-02-01"}, retrieved="2026-12-15")
    assert e["reviewed"] == "2027-02-01" and e["review_by"] == "2028-02-01"
    older = freshness.entry({"updates": "annual", "reviewed": "2026-01-01"}, retrieved="2026-12-15")
    assert older["review_by"] == "2027-12-15"


def test_placewise_data_is_dated_by_its_last_edit_not_a_retrieval():
    e = freshness.entry({"updates": "curated"}, edited="2026-12-20")
    assert e == {"retrieved": None, "edited": "2026-12-20", "updates": "curated", "review_by": "2027-12-20"}


def test_no_date_is_no_review_date_and_no_record_is_an_unknown_cadence():
    assert freshness.entry({}) == {"retrieved": None, "updates": "unknown", "review_by": None}


def test_a_source_past_its_review_date_is_overdue_and_the_day_itself_is_not():
    sources = {
        "geonames": {"retrieved": "2026-12-15", "updates": "daily", "review_by": "2027-03-15"},
        "naturalearth": {"retrieved": "2026-12-15", "updates": "irregular", "review_by": "2027-12-15"},
        "placewise-names": {"retrieved": None, "updates": "curated", "review_by": None},
    }
    assert freshness.overdue(sources, "2027-03-15") == []
    [(sid, text)] = freshness.overdue(sources, "2027-03-16")
    assert sid == "geonames"
    assert "2027-03-15" in text and "daily" in text and "retrieved 2026-12-15" in text and "reviewed:" in text


def _git(folder, *args, day="2026-12-20T23:30:00-05:00"):
    env = {**os.environ, "GIT_AUTHOR_DATE": day, "GIT_COMMITTER_DATE": day}
    env |= {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, env=env)


@pytest.fixture
def data(tmp_path):
    _git(tmp_path, "init", "-q")
    for folder, day in (("regions", "2026-12-20T23:30:00-05:00"), ("names", "2026-12-22T10:00:00+00:00")):
        path = tmp_path / "datasets" / folder / "x.json"
        path.parent.mkdir(parents=True)
        path.write_text("{}")
        _git(tmp_path, "add", ".", day=day)
        _git(tmp_path, "commit", "-q", "-m", folder, day=day)
    return tmp_path


def test_edited_is_the_day_in_utc_of_the_last_commit_that_changed_the_folders(data):
    assert freshness.edited(data, ("regions",)) == "2026-12-21"  # 23:30 at UTC-5
    assert freshness.edited(data, ("regions", "names")) == "2026-12-22"
    assert freshness.edited(data, ("timezones",)) is None  # never committed


def test_uncommitted_changes_or_no_checkout_leave_the_day_unknown(data, tmp_path_factory):
    (data / "datasets" / "regions" / "x.json").write_text('{"a": 1}')
    assert freshness.edited(data, ("regions",)) is None
    assert freshness.edited(data, ("names",)) == "2026-12-22"
    assert freshness.edited(tmp_path_factory.mktemp("plain"), ("regions",)) is None


def test_records_come_from_the_research_front_matter(tmp_path):
    _record(tmp_path, "geonames", {"updates": "daily", "reviewed": "2027-01-02"})
    _record(tmp_path, "bare", {})
    assert freshness.record(tmp_path, "geonames") == {"updates": "daily", "reviewed": "2027-01-02"}
    assert freshness.record(tmp_path, "bare") == {}
    assert freshness.record(tmp_path, "missing") == {}


def test_dates_reads_every_source_from_a_checkout(data):
    _record(data, "placewise-regions", {"updates": "curated"})
    _record(data, "geonames", {"updates": "daily"})
    lock = [{"source": "geonames", "retrieved": "2026-12-15"}, {"source": "geonames", "retrieved": None}]
    got = freshness.dates(data, ["geonames", "placewise-regions", "cldr"], lock)
    assert got["geonames"] == {"retrieved": "2026-12-15", "updates": "daily", "review_by": "2027-03-15"}
    assert got["placewise-regions"]["edited"] == "2026-12-21"
    assert got["placewise-regions"]["review_by"] == "2027-12-21"
    assert got["cldr"] == {"retrieved": None, "updates": "unknown", "review_by": None}


def test_the_records_front_matter_is_checked(tmp_path):
    _record(tmp_path, "geonames", {"updates": "often", "reviewed": "soon"})
    _record(tmp_path, "naturalearth", {})
    _record(tmp_path, "placewise-names", {"updates": "annual"})
    _record(tmp_path, "uscensus", {"updates": "curated"})
    _record(tmp_path, "cldr", {"updates": "irregular", "reviewed": "2027-01-02"})
    ids = ["geonames", "naturalearth", "placewise-names", "uscensus", "cldr"]
    text = "\n".join(freshness.record_problems(tmp_path, ids))
    assert "research/sources/geonames.md: updates 'often' is not one of" in text
    assert "research/sources/geonames.md: reviewed 'soon' is not a YYYY-MM-DD date" in text
    assert "research/sources/naturalearth.md: no `updates:`" in text
    assert "research/sources/placewise-names.md: placewise's own data says `updates: curated`" in text
    assert "research/sources/uscensus.md: only placewise's own data is curated" in text
    assert "cldr" not in text


def test_every_placewise_source_says_which_dataset_folders_it_is():
    own = {sid for sid in SOURCES if sid.startswith("placewise-")}
    assert set(datasets.OWN) == own
    assert all(folders for folders in datasets.OWN.values())


def test_the_quality_gate_finds_each_source_of_a_release_past_review(tmp_path):
    import json

    from packbuild import quality

    sources = {
        "geonames": {"retrieved": "2026-12-15", "updates": "daily", "review_by": "2027-03-15"},
        "cldr": {"retrieved": "2026-12-15", "updates": "irregular", "review_by": "2027-12-15"},
    }
    (tmp_path / "coverage-2027.04.json").write_text(json.dumps({"sources": sources}))
    index = {"version": "2027.04", "files": {"coverage-2027.04.json": {"url": "coverage-2027.04.json"}}}
    found = quality.check_review(tmp_path, index, today="2027-04-02")
    assert [(f.check, f.key) for f in found] == [("review", "geonames")]
    assert quality.check_review(tmp_path, {"version": "2027.04"}, today="2027-04-02") == []  # no report
