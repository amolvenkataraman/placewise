"""What auto mode plans from an index-v3.json release (#38; placewise-store's ondemand.rs over the
pack resolver): regional packs by kind, country and language, one release at a time. Only the
index is real here (resolve_kit's, plus a planner's regions); downloading is tested through the
Geocoder (tests/engine/test_geocoder_regional_packs.py)."""

import json

import pytest

from placewise.model import DataSettings
from placewise.store import Store
from tests.store.resolve.resolve_kit import VERSION, index, pack

REGIONS = {
    "jpn-postal": pack("postal", ["JP"], 6_000, fallback=["world"]),
    "asia-postal": pack("postal", ["KR", "TH"], 4_800, fallback=["world"]),
    "world-postal": pack("postal", ["AU", "BR", "NR"], 2_600, fallback=["world"]),
    "asia": pack("country", ["CN", "KR"], 4_600, fallback=["world"]),
    "chn-sa": {**pack("country", ["CN"], 10_000, requires=["world"]), "share_alike": True},
    "ind-names-misc": pack("names", ["IN"], 78, languages=["kn", "te"], requires=["ind"]),
}


def _write(root, doc):
    for name, entry in doc["packs"].items():
        entry.update(url=f"{name}.pw", sha256="0" * 64, sources=["synthetic"])
    root.mkdir(exist_ok=True)
    (root / "index-v3.json").write_text(json.dumps(doc))
    (root / "index.json").write_text(json.dumps({"schema": 1, "packs": {}}))
    return (root / "index.json").as_uri()


@pytest.fixture
def store(tmp_path, data_dir):
    url = _write(tmp_path / "v3", index(**REGIONS))

    def make(installed=("world",), version=VERSION, **settings):
        for name in installed:  # an installed pack is its file's name here: planning opens none
            path = data_dir / "packs" / f"{name}-{version}.pw"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        return Store(data_dir, DataSettings(**{"mode": "auto", **settings}), index_url=url)

    return make


def test_regional_packs_are_planned_by_kind_and_country(store):
    s = store(auto_packs=("postal",))
    assert s.plan(countries={"JP"}) == ["jpn-postal"]
    assert s.plan(countries={"JP", "TH", "NR"}) == ["asia-postal", "jpn-postal", "world-postal"]
    assert s.plan(countries={"TV"}) == []  # no pack covers it: nothing, and no error
    assert store().plan(countries={"KR"}) == ["asia"]  # country packs are the default
    assert store().plan(countries={"JP"}, extra_kinds={"postal"}) == ["jpn-postal"]  # a search's kind


def test_names_known_to_the_caller_dont_limit_a_schema_3_release(store):
    assert store(auto_packs=("postal",)).plan(countries={"JP"}, usable={"world-postal"}) == ["jpn-postal"]


def test_required_packs_come_first(store):
    assert store(auto_packs=("postal",)).plan(countries={"US"}) == ["usa", "usa-zip"]
    assert store(installed=("world", "usa"), auto_packs=("postal",)).plan(countries={"US"}) == ["usa-zip"]


def test_share_alike_packs_need_the_opt_in(store):
    assert store().plan(countries={"CN"}) == ["asia", "chn"]
    assert store(share_alike=True).plan(countries={"CN"}) == ["asia", "chn", "chn-sa"]


def test_names_packs_follow_languages(store):
    s = store()
    assert s.plan(countries={"IN"}, languages=("local",)) == ["ind"]
    assert s.plan(countries={"IN"}, languages=("local", "ta")) == ["ind", "world-names-ta", "ind-names-ta"]
    assert s.plan(countries={"IN"}, region_languages=[("IN-KA", ["kn"])]) == ["ind", "ind-names-misc"]
    assert s.plan(countries={"US"}, region_languages=[("IN-KA", ["kn"])]) == ["usa"]
    # names are of packs that are wanted: without country packs, only the world's
    assert store(auto_packs=()).plan(countries={"IN"}, languages=("ta",)) == ["world-names-ta"]


def test_a_partly_installed_region_gets_the_rest(store):
    s = store(installed=("world", "jpn-postal"), auto_packs=("postal",))
    assert s.plan(countries={"JP", "KR"}) == ["asia-postal"]
    assert s.pending() == {"KR", "TH", "AU", "BR", "NR", "US"}


def test_a_pack_left_at_an_older_release_is_fetched_at_the_one_in_use(store, data_dir):
    store(installed=("jpn-postal",), version="2026.12")
    s = store(auto_packs=("postal",))
    assert s.installed() == {"jpn-postal": ["2026.12"], "world": [VERSION]}
    assert s.plan(countries={"JP"}) == ["jpn-postal"]


@pytest.mark.parametrize(
    ("settings", "wish"),
    [({}, {}), ({"pin": "2026.12"}, {}), ({}, {"release": "2026.12"})],
    ids=["installed", "pinned", "open"],
)
def test_another_release_in_use_holds_every_fetch(store, caplog, settings, wish):
    store(version="2026.12")
    s = store(installed=() if not (settings or wish) else ("world",), auto_packs=("postal",), **settings)
    assert s.plan(countries={"JP"}, **wish) == []
    assert "JP" in s.pending(**wish)  # worth saying once
    assert s.fetch_for(countries={"JP"}, **wish) == [] and s.fetch_for(countries={"JP"}, **wish) == []
    held = [r.getMessage() for r in caplog.records if "placewise data update" in r.getMessage()]
    assert len(held) == 1 and "2026.12" in held[0] and ("data.pin" in held[0]) == bool(settings)
    assert s.pending(**wish) == set() and not s.wants(**wish)


def test_one_failed_request_never_mixes_two_releases(store, tmp_path):
    s = store(auto_packs=("postal",))
    s.fetch_index()
    (tmp_path / "v3" / "index-v3.json").unlink()  # index.json still answers, with an older release
    s.fetch_for(countries={"JP"})
    assert s._index.core.version == VERSION
    assert Store(s.data_dir, DataSettings(mode="locked")).plan(countries={"KR"}) == ["asia"]


def test_an_index_that_cant_be_resolved_stops_nothing(tmp_path, data_dir, caplog):
    doc = index(odd=pack("postal", ["JP"], 1, requires=["nowhere"]))
    s = Store(data_dir, DataSettings(mode="auto"), index_url=_write(tmp_path / "v3", doc))
    assert s.plan(countries={"JP"}) == [] and s.fetch_for(countries={"US"}) == []
    assert len([r for r in caplog.records if "nowhere" in r.getMessage()]) == 1


def test_status_lists_the_names_packs_of_the_languages_set(store, capsys, data_dir, monkeypatch):
    from placewise.cli import main

    monkeypatch.setenv("PLACEWISE_NAMES_LANGUAGES", "local,ta")
    s = store()
    assert main(["--data-dir", str(data_dir), "--index-url", s.index_url, "data", "status"]) == 0
    out = capsys.readouterr().out
    assert "world-names-ta" in out[out.index("auto mode fetches on") : out.index("opt-in")]


def test_status_lists_the_regional_packs(store, capsys, data_dir):
    from placewise.cli import main

    s = store()
    assert main(["--data-dir", str(data_dir), "--index-url", s.index_url, "data", "status"]) == 0
    out = capsys.readouterr().out
    fetch, opt_in = out[out.index("auto mode fetches on") : out.index("opt-in")], out[out.index("opt-in") :]
    assert "asia " in fetch and "jpn-postal" not in fetch
    assert "jpn-postal" in opt_in and "world-admin" not in opt_in and "world-names-ta" not in out


def test_a_cached_index_of_another_release_isnt_planned_from(store, tmp_path, data_dir):
    """Pointing index_url elsewhere (a local mirror, a prerelease) takes effect at once."""
    store().fetch_index()  # cached
    other = _write(tmp_path / "other", index(**{"asia": REGIONS["asia"], "kor": pack("country", ["KR"], 9)}))
    moved = Store(data_dir, DataSettings(mode="auto"), index_url=other)
    assert moved._plan_index().core.source.startswith(other.rsplit("/", 1)[0])
    assert Store(data_dir, DataSettings(mode="manual"), index_url="file:///elsewhere/").plan({"KR"}) == []
