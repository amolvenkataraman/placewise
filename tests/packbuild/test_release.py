"""Release tooling: archives, index.json, ATTRIBUTION.md and SHA256SUMS from built packs, and the
`gh release create` command. Synthetic packs only; nothing touches the network or runs gh."""

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from packbuild import lockfile, release
from placewise.packs import LayerData, PackIntegrityError, open_pack, write_pack
from placewise.store import Store

CREATED = "2026-11-17T00:00:00Z"


def _pack(out, name, version="2026.11", sources=("naturalearth",), inputs=()):
    layer = LayerData(
        name="spots",
        kind="point",
        columns={"id": [f"synthetic:{name}:0", f"synthetic:{name}:1"], "name": ["Spot A", "Spot B"]},
        sources=tuple(sources),
        lat=np.array([10.0, -20.5]),
        lon=np.array([30.25, -40.0]),
    )
    path = write_pack(out, name, version, [layer], created=CREATED)
    lockfile.write_inputs(path, inputs)  # what packbuild's write_pack records
    return path


@pytest.fixture(autouse=True)
def lock(tmp_path, monkeypatch):
    """An empty sources.lock.json as placewise-data's; tests add entries with lockfile.dump."""
    path = tmp_path / "sources.lock.json"
    lockfile.dump([], path)
    monkeypatch.setenv(lockfile.ENV_LOCKFILE, str(path))
    return path


@pytest.fixture
def built(tmp_path):
    out = tmp_path / "built"
    world = _pack(out, "world", sources=("naturalearth", "geonames"))
    return [world, _pack(out, "usa", sources=("uscensus",))]


@pytest.fixture(autouse=True)
def _no_publish_env(monkeypatch):
    monkeypatch.delenv(release.ALLOW_PUBLISH_ENV, raising=False)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --- prepare_release ---------------------------------------------------------------------------


def test_prepare_writes_archives_index_attribution_and_sums(tmp_path, built):
    out = tmp_path / "release"
    plan = release.prepare_release(built, out)
    names = {p.name for p in out.iterdir()}
    assets = {"index.json", "ATTRIBUTION.md", "DISCLAIMER.md", "SHA256SUMS"}
    assets |= {"world-2026.11.tar.xz", "usa-2026.11.tar.xz"}
    assert assets <= names
    assert [p.name for p in plan.packs] == ["world", "usa"]
    assert plan.version == "2026.11"
    assert [a.name for a in plan.archives] == ["world-2026.11.tar.xz", "usa-2026.11.tar.xz"]
    assert all(a.parent == out for a in plan.archives)
    assert plan.assets == (plan.index, plan.attribution, plan.disclaimer, plan.sums, *plan.archives)
    assert plan.notes.is_file() and plan.notes not in plan.assets


def test_index_lists_each_pack_with_a_relative_url_and_the_archive_hash(tmp_path, built):
    plan = release.prepare_release(built, tmp_path / "release")
    doc = json.loads(plan.index.read_text())
    assert doc["schema"] == 1 and set(doc["packs"]) == {"world", "usa"}
    world = doc["packs"]["world"]
    assert world["url"] == "world-2026.11.tar.xz"  # relative: a mirror is a copy of the directory
    assert world["sha256"] == _sha(tmp_path / "release" / "world-2026.11.tar.xz")
    assert world["size_bytes"] == (tmp_path / "release" / "world-2026.11.tar.xz").stat().st_size
    assert world["sources"] == ["naturalearth", "geonames"] and world["version"] == "2026.11"


def test_sha256sums_covers_every_asset_in_sha256sum_format(tmp_path, built):
    plan = release.prepare_release(built, tmp_path / "release")
    lines = plan.sums.read_text().splitlines()
    listed = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in lines}
    expected = {p.name for p in plan.assets if p != plan.sums}
    assert set(listed) == expected
    for name, digest in listed.items():
        assert digest == _sha(tmp_path / "release" / name)
    assert lines == sorted(lines, key=lambda line: line.split("  ", 1)[1])


def test_attribution_covers_only_the_sources_the_packs_use(tmp_path, built):
    plan = release.prepare_release(built[1:], tmp_path / "release")  # the usa pack alone
    text = plan.attribution.read_text()
    assert "## US Census Bureau" in text
    assert "Natural Earth" not in text and "GeoNames" not in text and "Statistics Canada" not in text
    assert "| boundaries | usa |" in text and "| boundaries | world |" not in text


def test_a_release_is_reproducible(tmp_path, built):
    a = release.prepare_release(built, tmp_path / "a")
    b = release.prepare_release(built, tmp_path / "b")
    for x, y in zip((*a.assets, a.notes), (*b.assets, b.notes), strict=True):
        assert x.name == y.name and x.read_bytes() == y.read_bytes()


def test_the_built_packs_are_left_in_place(tmp_path, built):
    before = {p: _sha(p / "pack.json") for p in built}
    release.prepare_release(built, tmp_path / "release")
    assert {p: _sha(p / "pack.json") for p in built} == before
    for p in built:
        open_pack(p, verify=True)


def test_the_store_installs_from_the_prepared_directory(tmp_path, built):
    plan = release.prepare_release(built, tmp_path / "release")
    store = Store(data_dir=tmp_path / "data", index_url=plan.index.as_uri())
    for name in ("world", "usa"):
        pack = open_pack(store.install(name), verify=True)
        assert pack.name == name and pack["spots"].value("name", 1) == "Spot B"
    assert store.verify() == []


def test_refuses_two_packs_with_one_name(tmp_path):
    a = _pack(tmp_path / "a", "world", "2026.10")
    b = _pack(tmp_path / "b", "world", "2026.11")
    with pytest.raises(ValueError, match="more than once: world"):
        release.prepare_release([a, b], tmp_path / "release")


def test_refuses_a_pack_of_another_schema(tmp_path, built):
    manifest = built[1] / "pack.json"
    doc = json.loads(manifest.read_text())
    manifest.write_text(json.dumps({**doc, "schema": 1}))  # an old pack: releases take only schema 2
    with pytest.raises(ValueError, match=r"us.*schema 1"):
        release.prepare_release(built, tmp_path / "release")
    assert not (tmp_path / "release" / "index.json").exists()


def test_refuses_sources_missing_from_the_registry(tmp_path):
    odd = _pack(tmp_path / "built", "odd", sources=("naturalearth", "not-a-registered-source"))
    with pytest.raises(ValueError, match="not-a-registered-source"):
        release.prepare_release([odd], tmp_path / "release")


def test_refuses_a_damaged_pack(tmp_path, built):
    column = built[0] / "spots" / "col" / "name.npy"
    data = column.read_bytes()
    column.write_bytes(data[:-1] + bytes([data[-1] ^ 0xFF]))
    with pytest.raises(PackIntegrityError):
        release.prepare_release(built, tmp_path / "release")


def test_refuses_a_directory_not_named_after_its_pack(tmp_path, built):
    moved = built[0].rename(built[0].with_name("world-latest"))
    with pytest.raises(ValueError, match=r"world-2026\.11"):
        release.prepare_release([moved], tmp_path / "release")


def test_refuses_a_release_over_the_asset_budget(tmp_path, built):
    # two packs and four other files: six assets
    with pytest.raises(ValueError, match="6 release assets over the budget of 5"):
        release.prepare_release(built, tmp_path / "release", budget=5)
    assert not (tmp_path / "release").exists()
    assert release.ASSET_BUDGET == 800


def test_refuses_nothing_to_release(tmp_path):
    with pytest.raises(ValueError, match="no packs"):
        release.prepare_release([], tmp_path / "release")


def test_the_default_tag_is_the_newest_pack_version(tmp_path):
    out = tmp_path / "built"
    packs = [_pack(out, "world", "2026.11"), _pack(out, "usa", "2026.11.1")]
    plan = release.prepare_release(packs, tmp_path / "r")
    assert plan.version == "2026.11.1"


# --- publish -----------------------------------------------------------------------------------


@pytest.fixture
def plan(tmp_path, built):
    return release.prepare_release(built, tmp_path / "release")


@pytest.fixture
def runs(monkeypatch):
    calls = []
    monkeypatch.setattr(release.subprocess, "run", lambda *a, **kw: calls.append((a, kw)))
    return calls


def test_publish_builds_the_gh_command_and_by_default_runs_nothing(plan, runs, capsys):
    cmd = release.publish(plan)
    assert cmd == [
        "gh",
        "release",
        "create",
        "2026.11",
        "--repo",
        "amolvenkataraman/placewise-data",
        "--title",
        "placewise data 2026.11",
        "--notes-file",
        str(plan.notes),
        "--latest",
        *[str(p) for p in plan.assets],
    ]
    assert runs == []
    assert "gh release create 2026.11" in capsys.readouterr().out


def test_publish_takes_the_repo_and_tag_as_arguments(plan, runs):
    cmd = release.publish(plan, repo="someone/mirror", tag="2026.11.2")
    assert cmd[3:6] == ["2026.11.2", "--repo", "someone/mirror"]
    assert runs == []


def test_publish_rejects_odd_tags_and_repos(plan, runs):
    with pytest.raises(ValueError, match="tag"):
        release.publish(plan, tag="latest")
    with pytest.raises(ValueError, match="repo"):
        release.publish(plan, repo="https://example.org/x")


def test_publish_for_real_needs_the_environment_switch(plan, runs, monkeypatch):
    with pytest.raises(PermissionError, match=release.ALLOW_PUBLISH_ENV):
        release.publish(plan, dry_run=False)
    assert runs == []
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    cmd = release.publish(plan, dry_run=False)
    assert runs == [((cmd,), {"check": True})]


def test_publish_refuses_a_plan_whose_files_are_gone(plan, runs, monkeypatch):
    plan.archives[0].unlink()
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    with pytest.raises(FileNotFoundError, match=r"world-2026\.11\.tar\.xz"):
        release.publish(plan, dry_run=False)
    assert runs == []


def test_no_real_subprocess_is_reachable_in_these_tests():
    # guard for the guard: the module calls subprocess.run through its own reference
    assert release.subprocess is subprocess


# --- CLI ---------------------------------------------------------------------------------------


def test_cli_prepares_only_by_default(tmp_path, built, runs, capsys):
    out = tmp_path / "release"
    assert release.main(["--packs", *map(str, built), "--out", str(out)]) == 0
    assert (out / "index.json").is_file() and runs == []
    printed = capsys.readouterr().out
    assert "world-2026.11.tar.xz" in printed and "gh release create" in printed


def test_cli_publish_refuses_without_the_environment_switch(tmp_path, built, runs, capsys):
    out = tmp_path / "release"
    assert release.main(["--packs", *map(str, built), "--out", str(out), "--publish"]) == 2
    assert release.ALLOW_PUBLISH_ENV in capsys.readouterr().err
    assert runs == [] and not out.exists()  # refused before doing any work


def test_cli_publish_with_the_switch_runs_gh_once(tmp_path, built, runs, monkeypatch):
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    out = tmp_path / "release"
    argv = ["--packs", *map(str, built), "--out", str(out), "--publish", "--tag", "2026.11.1"]
    assert release.main(argv) == 0
    [((cmd,), kw)] = runs
    assert cmd[:4] == ["gh", "release", "create", "2026.11.1"] and kw == {"check": True}


# --- disclaimer and share-alike ------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[2]


def test_the_disclaimer_ships_with_every_release(tmp_path, built):
    plan = release.prepare_release(built, tmp_path / "release")
    assert plan.disclaimer == tmp_path / "release" / "DISCLAIMER.md"
    assert plan.disclaimer.read_bytes() == (REPO / "DISCLAIMER.md").read_bytes()
    assert plan.disclaimer in plan.assets
    assert f"{_sha(plan.disclaimer)}  DISCLAIMER.md" in plan.sums.read_text().splitlines()
    first = plan.attribution.read_text().split("\n\n")[1]
    assert first.startswith("**Disclaimer.**") and "(DISCLAIMER.md)" in first


@pytest.fixture
def with_share_alike_source(monkeypatch):
    from placewise import attribution
    from placewise.model import Source

    osm = Source(
        id="synthetic-osm",
        name="Synthetic share-alike source",
        url="https://example.org",
        licence="ODbL-1.0",
        credit="Synthetic, ODbL",
        derived_database="https://example.org/derived",
    )
    sources = {**attribution.load_sources(), osm.id: osm}
    monkeypatch.setattr(attribution, "load_sources", lambda folder=None: sources)
    return osm.id


def test_refuses_a_share_alike_source_in_a_pack_that_is_not_share_alike(tmp_path, with_share_alike_source):
    pack = _pack(tmp_path / "built", "world", sources=("naturalearth", with_share_alike_source))
    with pytest.raises(ValueError, match=r"world.*share-alike.*synthetic-osm.*-sa"):
        release.prepare_release([pack], tmp_path / "release")
    assert not (tmp_path / "release").exists()


def test_a_share_alike_pack_may_carry_share_alike_sources(tmp_path, with_share_alike_source):
    pack = _pack(tmp_path / "built", "world-sa", sources=(with_share_alike_source,))
    plan = release.prepare_release([pack], tmp_path / "release")
    assert [p.name for p in plan.packs] == ["world-sa"]


# --- coverage in the index -----------------------------------------------------------------------


def _installed_bytes(pack_dir):
    return sum(p.stat().st_size for p in Path(pack_dir).rglob("*") if p.is_file())


def test_index_says_what_each_pack_covers_and_its_installed_size(tmp_path, built):
    out = tmp_path / "built"
    built = [*built, _pack(out, "usa-zip"), _pack(out, "world-water")]
    plan = release.prepare_release(built, tmp_path / "release")
    packs = json.loads(plan.index.read_text())["packs"]
    assert {k: packs["world"][k] for k in ("kind", "covers", "requires")} == {
        "kind": "base",
        "covers": ["*"],
        "requires": [],
    }
    assert (packs["usa"]["kind"], packs["usa"]["covers"]) == ("country", ["US"])
    assert (packs["usa-zip"]["kind"], packs["usa-zip"]["requires"]) == ("postal", ["usa"])
    assert (packs["world-water"]["kind"], packs["world-water"]["covers"]) == ("water", ["*"])
    for path in built:
        entry = packs[json.loads((path / "pack.json").read_text())["name"]]
        assert entry["installed_bytes"] == _installed_bytes(path)
        assert entry["archive_bytes"] == entry["size_bytes"]


def test_coverage_fields_in_pack_json_win_over_the_name(tmp_path):
    pack = _pack(tmp_path / "built", "usa-parks-local")
    manifest = json.loads((pack / "pack.json").read_text())
    manifest.update(kind="parks", covers=["US", "PR"], requires=["usa-parks"])
    (pack / "pack.json").write_text(json.dumps(manifest))
    plan = release.prepare_release([pack], tmp_path / "release")
    entry = json.loads(plan.index.read_text())["packs"]["usa-parks-local"]
    assert (entry["kind"], entry["covers"], entry["requires"]) == ("parks", ["PR", "US"], ["usa-parks"])


def test_the_store_reads_the_coverage_the_release_wrote(tmp_path, built):
    plan = release.prepare_release(built, tmp_path / "release")
    cov = Store(data_dir=tmp_path / "data", index_url=plan.index.as_uri()).coverage()
    assert cov["usa"].covers == ("US",) and cov["usa"].installed_bytes == _installed_bytes(built[1])
