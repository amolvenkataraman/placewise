"""Release tooling: `.pw` packs, index-v3.json, ATTRIBUTION.md, build-manifest.json and SHA256SUMS
from built packs, and the `gh release create` command. index.json is frozen at data 2026.11.1
(packbuild.frozen): no release writes one or a schema-2 archive. Synthetic packs only; nothing
touches the network or runs gh."""

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from packbuild import build_manifest, frozen, lockfile, release
from placewise.packs import LayerData, PackIntegrityError, open_pack, write_pack
from placewise.store import Store

CREATED = "2026-11-17T00:00:00Z"
CLEAN = {
    "code": {"repo": build_manifest.CODE_REPO, "commit": "c0" * 20, "dirty": False},
    "data": {
        "repo": build_manifest.DATA_REPO,
        "commit": "da" * 20,
        "dirty": False,
        "lockfile": {"path": "sources.lock.json", "sha256": "00" * 32, "size": 1},
        "datasets": "datasets",
    },
}


def _pack(out, name, version="2026.12", sources=("naturalearth",), inputs=()):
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


def _pw(packs):
    """The `.pw` conversion of each pack directory, beside it in `pw/` (made once)."""
    from packbuild.pack3.convert import convert

    files = []
    for path in map(Path, packs):
        target = path.parent / "pw" / f"{path.name}.pw"
        if not target.exists():
            target.parent.mkdir(exist_ok=True)
            convert(path, target)
        files.append(target)
    return files


def _release(packs, out, **kw):
    """prepare_release with every pack's `.pw` (what a release publishes)."""
    kw.setdefault("provenance", CLEAN)
    return release.prepare_release(packs, out, pw=kw.pop("pw", None) or _pw(packs), **kw)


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


def test_prepare_writes_pw_index_v3_attribution_manifest_and_sums(tmp_path, built):
    out = tmp_path / "release"
    plan = _release(built, out)
    names = {p.name for p in out.iterdir()}
    assert names == {
        "index-v3.json",
        "ATTRIBUTION.md",
        "DISCLAIMER.md",
        "SHA256SUMS",
        "build-manifest.json",
        "release-notes.md",
        "world-2026.12.pw",
        "usa-2026.12.pw",
    }
    assert plan.packs == ("world", "usa") and plan.version == "2026.12"
    assert [p.name for p in plan.pw] == ["world-2026.12.pw", "usa-2026.12.pw"]
    assert plan.assets == (
        plan.index_v3,
        plan.attribution,
        plan.disclaimer,
        plan.manifest,
        plan.sums,
        *plan.pw,
    )
    assert plan.notes.is_file() and plan.notes not in plan.assets


def test_no_release_writes_index_json_or_a_schema_2_archive(tmp_path, built):
    plan = _release(built, tmp_path / "release")
    assert not (plan.out_dir / "index.json").exists()
    assert not list(plan.out_dir.glob("*.tar.xz")) and not list(built[0].parent.glob("*.tar.xz"))
    assert all(p.name != "index.json" and not p.name.endswith(".tar.xz") for p in plan.assets)


def test_index_v3_lists_each_pw_with_a_relative_url_and_its_hash(tmp_path, built):
    plan = _release(built, tmp_path / "release")
    doc = json.loads(plan.index_v3.read_text())
    assert doc["schema"] == 3 and doc["version"] == "2026.12" and set(doc["packs"]) == {"world", "usa"}
    world = doc["packs"]["world"]
    assert world["url"] == "world-2026.12.pw"  # relative: a mirror is a copy of the directory
    assert world["sha256"] == _sha(plan.out_dir / "world-2026.12.pw")
    assert world["sources"] == ["naturalearth", "geonames"]
    assert doc["assets"] == {"count": len(plan.assets), "budget": release.ASSET_BUDGET}


def test_sha256sums_covers_every_asset_in_sha256sum_format(tmp_path, built):
    plan = _release(built, tmp_path / "release")
    lines = plan.sums.read_text().splitlines()
    listed = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in lines}
    assert set(listed) == {p.name for p in plan.assets if p != plan.sums}
    for name, digest in listed.items():
        assert digest == _sha(tmp_path / "release" / name)
    assert lines == sorted(lines, key=lambda line: line.split("  ", 1)[1])


def test_attribution_covers_only_the_sources_the_packs_use(tmp_path):
    out = tmp_path / "built"
    packs = [_pack(out, "world", sources=("naturalearth",)), _pack(out, "usa", sources=("uscensus",))]
    plan = _release(packs, tmp_path / "release")
    text = plan.attribution.read_text()
    assert "## US Census Bureau" in text
    assert "## Natural Earth" in text
    assert "## GeoNames" not in text and "## Statistics Canada" not in text


def test_a_release_is_reproducible(tmp_path, built):
    a = _release(built, tmp_path / "a")
    b = _release(built, tmp_path / "b")
    for x, y in zip((*a.assets, a.notes), (*b.assets, b.notes), strict=True):
        assert x.name == y.name and x.read_bytes() == y.read_bytes()


def test_the_built_packs_are_left_in_place(tmp_path, built):
    before = {p: _sha(p / "pack.json") for p in built}
    files = _pw(built)
    pw_before = {p: _sha(p) for p in files}
    _release(built, tmp_path / "release", pw=files)
    assert {p: _sha(p / "pack.json") for p in built} == before
    assert {p: _sha(p) for p in files} == pw_before
    for p in built:
        open_pack(p, verify=True)


def test_a_new_client_installs_the_pw_from_the_prepared_directory(tmp_path, built):
    plan = _release(built, tmp_path / "release")
    store = Store(data_dir=tmp_path / "data", index_url=(plan.out_dir / "index.json").as_uri())
    assert store.install("usa").name == "usa-2026.12.pw"
    assert open_pack(store.install("world"), verify=True)["spots"].value("name", 1) in ("Spot A", "Spot B")


def test_refuses_two_packs_with_one_name(tmp_path):
    a = _pack(tmp_path / "a", "world", "2026.10")
    b = _pack(tmp_path / "b", "world", "2026.12")
    with pytest.raises(ValueError, match="more than once: world"):
        _release([a, b], tmp_path / "release")


def test_refuses_packs_of_two_versions(tmp_path):
    out = tmp_path / "built"
    packs = [_pack(out, "world", "2026.12"), _pack(out, "usa", "2026.12.1")]
    with pytest.raises(ValueError, match="lockstep"):
        _release(packs, tmp_path / "release")


def test_refuses_a_pack_of_another_schema(tmp_path, built):
    files = _pw(built)
    manifest = built[1] / "pack.json"
    doc = json.loads(manifest.read_text())
    manifest.write_text(json.dumps({**doc, "schema": 1}))  # an old pack: releases take only schema 2 dirs
    with pytest.raises(ValueError, match=r"us.*schema 1"):
        _release(built, tmp_path / "release", pw=files)
    assert not (tmp_path / "release").exists()


def test_refuses_a_pack_with_no_pw(tmp_path, built):
    with pytest.raises(ValueError, match=r"no schema-3 pack given for usa-2026\.12\.pw"):
        _release(built, tmp_path / "release", pw=_pw(built[:1]))
    assert not (tmp_path / "release").exists()


def test_refuses_a_pw_with_no_schema_2_pack_beside_it(tmp_path, built):
    with pytest.raises(ValueError, match="no schema-2 pack"):
        _release(built[:1], tmp_path / "release", pw=_pw(built))


def test_refuses_sources_missing_from_the_registry(tmp_path):
    odd = _pack(tmp_path / "built", "odd", sources=("naturalearth", "not-a-registered-source"))
    with pytest.raises(ValueError, match="not-a-registered-source"):
        _release([odd], tmp_path / "release")


def test_refuses_a_damaged_pack(tmp_path, built):
    files = _pw(built)
    column = built[0] / "spots" / "col" / "name.npy"
    data = column.read_bytes()
    column.write_bytes(data[:-1] + bytes([data[-1] ^ 0xFF]))
    with pytest.raises(PackIntegrityError):
        _release(built, tmp_path / "release", pw=files)


def test_refuses_a_directory_not_named_after_its_pack(tmp_path, built):
    files = _pw(built[:1])
    moved = built[0].rename(built[0].with_name("world-latest"))
    with pytest.raises(ValueError, match=r"world-2026\.12"):
        _release([moved], tmp_path / "release", pw=files)


def test_refuses_a_release_over_the_asset_budget(tmp_path, built):
    # two packs and five other files: seven assets
    with pytest.raises(ValueError, match="7 release assets over the budget of 6"):
        _release(built, tmp_path / "release", budget=6)
    assert not (tmp_path / "release").exists()
    assert release.ASSET_BUDGET == 800


def test_refuses_nothing_to_release(tmp_path):
    with pytest.raises(ValueError, match="no packs"):
        release.prepare_release([], tmp_path / "release", pw=[])


# --- the frozen 2026.11.1 release ----------------------------------------------------------------


def test_refuses_to_release_packs_at_the_frozen_version(tmp_path):
    out = tmp_path / "built"
    packs = [_pack(out, "world", "2026.11.1"), _pack(out, "usa", "2026.11.1")]
    with pytest.raises(ValueError, match=r"(?s)refusing to release.*tag 2026\.11\.1 is the frozen"):
        _release(packs, tmp_path / "release")
    assert not (tmp_path / "release").exists()


def test_the_frozen_pins_are_every_asset_of_2026_11_1():
    assert frozen.FROZEN_TAG == "2026.11.1" and len(frozen.FROZEN_ASSETS) == 18
    assert frozen.FROZEN_ASSETS["index.json"] == (
        8977,
        "f644618441d35e487d6ce1ccf28fce63742984f09576d2fa16f55cbcfbb0b321",
    )
    assert sum(n.endswith(".tar.xz") for n in frozen.FROZEN_ASSETS) == 14
    assert frozen.asset_problems("2026.12", ["index-v3.json", "SHA256SUMS", "world-2026.12.pw"]) == []


@pytest.mark.parametrize(
    ("tag", "name", "message"),
    [
        ("2026.11.1", "world-2026.11.1.pw", "frozen schema-2 release"),
        ("2026.12", "index.json", "index.json is frozen"),
        ("2026.12", "world-2026.11.1.tar.xz", "an asset of the frozen"),
        ("2026.12", "world-2026.12.tar.xz", "no schema-2 archive"),
        ("2026.12", "notes-2026.11.1.txt", "names the frozen"),
    ],
)
def test_asset_problems_refuse_anything_touching_the_frozen_release(tag, name, message):
    assert any(message in p for p in frozen.asset_problems(tag, [name]))


def _view(changes=None):
    """A `gh release view` document of the frozen release, with `changes` ({name: asset or None})."""
    assets = [
        {"name": n, "size": size, "digest": f"sha256:{sha}"}
        for n, (size, sha) in frozen.FROZEN_ASSETS.items()
    ]
    for name, change in (changes or {}).items():
        assets = [a for a in assets if a["name"] != name]
        if change is not None:
            assets.append({"name": name, **change})
    return {"tagName": frozen.FROZEN_TAG, "assets": assets}


def test_view_problems_find_a_changed_missing_or_added_asset():
    assert frozen.view_problems(_view()) == []
    [changed] = frozen.view_problems(_view({"index.json": {"size": 9000, "digest": "sha256:" + "0" * 64}}))
    assert "index.json is 9000 bytes" in changed
    assert frozen.view_problems(_view({"world-2026.11.1.tar.xz": None})) == [
        "2026.11.1: world-2026.11.1.tar.xz is missing"
    ]
    assert frozen.view_problems(_view({"index-v3.json": {"size": 1, "digest": None}})) == [
        "2026.11.1: index-v3.json was added"
    ]
    assert frozen.view_problems({"tagName": "2026.12"}) == ["expected release 2026.11.1, got '2026.12'"]


# --- build-manifest.json -----------------------------------------------------------------------


def _entry(source, file, sha):
    return {
        "source": source, "download": file.split("/")[0], "file": file, "kind": "file",
        "url": f"https://example.org/{file}", "sha256": sha, "size": 7, "retrieved": "2026-12-15",
        "licence": "CC-BY-4.0", "archived": True,
    }  # fmt: skip


def test_the_manifest_names_commits_inputs_and_outputs(tmp_path, lock):
    lockfile.dump(
        [_entry("naturalearth", "a/ne.zip", "aa" * 32), _entry("geonames", "b/g.zip", "bb" * 32)], lock
    )
    ne = {"source": "naturalearth", "file": "a/ne.zip", "sha256": "aa" * 32}
    gn = {"source": "geonames", "file": "b/g.zip", "sha256": "bb" * 32}
    out = tmp_path / "built"
    packs = [_pack(out, "world", inputs=[ne, gn]), _pack(out, "usa", sources=("uscensus",), inputs=[ne])]
    plan = _release(packs, tmp_path / "release")
    doc = json.loads(plan.manifest.read_text())
    assert list(doc) == ["schema", "release", "code", "data", "inputs", "outputs"]
    assert doc["schema"] == 1 and doc["release"] == "2026.12"
    assert doc["code"] == CLEAN["code"] and doc["data"] == CLEAN["data"]
    assert doc["inputs"] == [
        {
            **{k: _entry("geonames", "b/g.zip", "bb" * 32)[k] for k in build_manifest._INPUT_KEYS},
            "packs": ["world"],
        },
        {
            **{k: _entry("naturalearth", "a/ne.zip", "aa" * 32)[k] for k in build_manifest._INPUT_KEYS},
            "packs": ["usa", "world"],
        },
    ]
    assert [o["name"] for o in doc["outputs"]] == [
        "ATTRIBUTION.md",
        "DISCLAIMER.md",
        "index-v3.json",
        "usa-2026.12.pw",
        "world-2026.12.pw",
    ]
    for o in doc["outputs"]:
        path = plan.out_dir / o["name"]
        assert o == {"name": path.name, "sha256": _sha(path), "size": path.stat().st_size}
    assert build_manifest.check_files(doc, plan.out_dir) == []
    assert f"{_sha(plan.manifest)}  build-manifest.json" in plan.sums.read_text().splitlines()


def test_check_files_finds_a_changed_or_missing_output(tmp_path, built):
    plan = _release(built, tmp_path / "release")
    doc = json.loads(plan.manifest.read_text())
    plan.pw[0].write_bytes(plan.pw[0].read_bytes() + b"\0")
    plan.attribution.unlink()
    assert build_manifest.check_files(doc, plan.out_dir) == [
        "ATTRIBUTION.md: missing",
        "world-2026.12.pw: not the bytes the manifest names",
    ]
    assert build_manifest.main(["check", str(plan.manifest)]) == 1


def test_provenance_reads_the_commits_from_git(tmp_path, monkeypatch):
    repo = tmp_path / "data"
    (repo / "datasets").mkdir(parents=True)
    monkeypatch.setenv("PACKBUILD_DATASETS", str(repo / "datasets"))
    lock = repo / "sources.lock.json"
    lockfile.dump([], lock)
    outside = build_manifest.provenance(lock)
    assert outside["data"]["commit"] is None and outside["data"]["dirty"] is None
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "sources.lock.json"], check=True)
    subprocess.run([*git, "commit", "-qm", "lock"], check=True)
    head = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    prov = build_manifest.provenance(lock)
    assert prov["data"]["commit"] == head and prov["data"]["dirty"] is False
    assert prov["data"]["lockfile"] == {
        "path": "sources.lock.json",
        "sha256": _sha(lock),
        "size": lock.stat().st_size,
    }
    assert prov["code"]["repo"] == "amolvenkataraman/placewise"
    assert prov["data"]["datasets"] == "datasets"
    lock.write_text(lock.read_text() + " ")
    assert build_manifest.provenance(lock)["data"]["dirty"] is True
    monkeypatch.setenv("PACKBUILD_DATASETS", str(tmp_path / "elsewhere"))
    assert build_manifest.provenance(lock)["data"]["datasets"] is None


def test_publish_problems_need_clean_commits():
    assert build_manifest.publish_problems(CLEAN) == []
    dirty = {**CLEAN, "code": {**CLEAN["code"], "dirty": True}}
    assert build_manifest.publish_problems(dirty) == [
        "build-manifest.json: the code checkout (amolvenkataraman/placewise) has uncommitted changes"
    ]
    nogit = {**CLEAN, "data": {**CLEAN["data"], "commit": None}}
    assert "not a git checkout" in build_manifest.publish_problems(nogit)[0]
    elsewhere = {**CLEAN, "data": {**CLEAN["data"], "datasets": None}}
    assert "datasets folder" in build_manifest.publish_problems(elsewhere)[0]


# --- publish -----------------------------------------------------------------------------------


@pytest.fixture
def plan(tmp_path, built):
    return _release(built, tmp_path / "release")


@pytest.fixture
def runs(monkeypatch):
    calls = []
    monkeypatch.setattr(release.subprocess, "run", lambda *a, **kw: calls.append((a, kw)))
    return calls


@pytest.fixture
def views(monkeypatch):
    """frozen.view without gh: the pinned release, unless a test says otherwise."""
    seen = []

    def view(repo):
        seen.append(repo)
        return _view()

    monkeypatch.setattr(release.frozen, "view", view)
    return seen


def test_publish_builds_the_gh_command_and_by_default_runs_nothing(plan, runs, views, capsys):
    cmd = release.publish(plan)
    assert cmd == [
        "gh",
        "release",
        "create",
        "2026.12",
        "--repo",
        "amolvenkataraman/placewise-data",
        "--title",
        "placewise data 2026.12",
        "--notes-file",
        str(plan.notes),
        "--latest",
        *[str(p) for p in plan.assets],
    ]
    assert runs == [] and views == []
    assert "gh release create 2026.12" in capsys.readouterr().out


def test_publish_takes_the_repo_and_tag_as_arguments(plan, runs):
    cmd = release.publish(plan, repo="someone/mirror", tag="2026.12.2")
    assert cmd[3:6] == ["2026.12.2", "--repo", "someone/mirror"]
    assert runs == []


def test_publish_rejects_odd_tags_and_repos(plan, runs):
    with pytest.raises(ValueError, match="tag"):
        release.publish(plan, tag="latest")
    with pytest.raises(ValueError, match="repo"):
        release.publish(plan, repo="https://example.org/x")


def test_publish_never_touches_the_frozen_release_even_in_a_dry_run(plan, runs):
    with pytest.raises(ValueError, match=r"tag 2026\.11\.1 is the frozen"):
        release.publish(plan, tag="2026.11.1")
    stale = release.ReleasePlan(**{**plan.__dict__, "index_v3": plan.out_dir / "index.json"})
    with pytest.raises(ValueError, match=r"index\.json is frozen"):
        release.publish(stale)
    assert runs == []


def test_publish_for_real_needs_the_environment_switch(plan, runs, views, monkeypatch):
    with pytest.raises(PermissionError, match=release.ALLOW_PUBLISH_ENV):
        release.publish(plan, dry_run=False)
    assert runs == []
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    cmd = release.publish(plan, dry_run=False)
    assert runs == [((cmd,), {"check": True})] and views == [release.DATA_REPO]


def test_publish_for_real_refuses_when_the_frozen_release_changed(plan, runs, monkeypatch):
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    monkeypatch.setattr(release.frozen, "view", lambda repo: _view({"index.json": None}))
    with pytest.raises(ValueError, match=r"2026\.11\.1: index\.json is missing"):
        release.publish(plan, dry_run=False)
    assert runs == []
    release.publish(plan, repo="someone/mirror", dry_run=False)  # a mirror has no frozen release
    assert len(runs) == 1


def test_publish_for_real_refuses_a_manifest_with_no_clean_commit(tmp_path, built, runs, views, monkeypatch):
    dirty = {**CLEAN, "data": {**CLEAN["data"], "dirty": True}}
    plan = _release(built, tmp_path / "dirty", provenance=dirty)
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    with pytest.raises(ValueError, match=r"placewise-data.*uncommitted changes"):
        release.publish(plan, dry_run=False)
    assert runs == []


def test_publish_refuses_a_plan_whose_files_are_gone(plan, runs, views, monkeypatch):
    plan.pw[0].unlink()
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    with pytest.raises(FileNotFoundError, match=r"world-2026\.12\.pw"):
        release.publish(plan, dry_run=False)
    assert runs == []


def test_no_real_subprocess_is_reachable_in_these_tests():
    # guard for the guard: the module calls subprocess.run through its own reference
    assert release.subprocess is subprocess


# --- CLI ---------------------------------------------------------------------------------------


def _argv(built, out, *extra):
    return ["--packs", *map(str, built), "--pw", *map(str, _pw(built)), "--out", str(out), *extra]


@pytest.fixture
def clean(monkeypatch):
    """The CLI reads the commits from git; `runs` stubs subprocess, so give it a clean checkout."""
    monkeypatch.setattr(release.build_manifest, "provenance", lambda lock: CLEAN)


def test_cli_prepares_only_by_default(tmp_path, built, clean, runs, capsys):
    out = tmp_path / "release"
    assert release.main(_argv(built, out)) == 0
    assert (out / "index-v3.json").is_file() and (out / "build-manifest.json").is_file() and runs == []
    printed = capsys.readouterr().out
    assert "world-2026.12.pw" in printed and "gh release create" in printed


def test_cli_publish_refuses_without_the_environment_switch(tmp_path, built, runs, capsys):
    out = tmp_path / "release"
    assert release.main(_argv(built, out, "--publish")) == 2
    assert release.ALLOW_PUBLISH_ENV in capsys.readouterr().err
    assert runs == [] and not out.exists()  # refused before doing any work


def test_cli_publish_with_the_switch_runs_gh_once(tmp_path, built, clean, runs, views, monkeypatch):
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    out = tmp_path / "release"
    assert release.main(_argv(built, out, "--publish", "--tag", "2026.12.1")) == 0
    [((cmd,), kw)] = runs
    assert cmd[:4] == ["gh", "release", "create", "2026.12.1"] and kw == {"check": True}


# --- disclaimer and share-alike ------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[2]


def test_the_disclaimer_ships_with_every_release(tmp_path, built):
    plan = _release(built, tmp_path / "release")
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
        _release([pack], tmp_path / "release")
    assert not (tmp_path / "release").exists()


def test_a_share_alike_pack_may_carry_share_alike_sources(tmp_path, with_share_alike_source):
    pack = _pack(tmp_path / "built", "world-sa", sources=(with_share_alike_source,))
    plan = _release([pack], tmp_path / "release")
    assert plan.packs == ("world-sa",)
