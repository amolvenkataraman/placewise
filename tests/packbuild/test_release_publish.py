"""Publishing a release: the frozen 2026.11.1 release (packbuild.frozen), build-manifest.json
(packbuild.build_manifest), the `gh release create` command and the CLI. Synthetic packs only;
nothing touches the network or runs gh."""

import json
import subprocess
from pathlib import Path

import pytest
from test_release import CLEAN, _pack, _plan_for, _pw, _release, _sha, exclude_names
from test_release_coverage import add_computed_report

from packbuild import build_manifest, frozen, lockfile, release
from packbuild.planner.units import EXTRA_ASSETS


@pytest.fixture(autouse=True)
def lock(tmp_path, monkeypatch):
    """An empty sources.lock.json as placewise-data's (as test_release's), and beside it its coverage
    report and the names it excludes (none)."""
    path = tmp_path / "sources.lock.json"
    lockfile.dump([], path)
    add_computed_report(tmp_path)
    exclude_names(tmp_path)
    monkeypatch.setenv(lockfile.ENV_LOCKFILE, str(path))
    return path


@pytest.fixture(autouse=True)
def _no_publish_env(monkeypatch):
    monkeypatch.delenv(release.ALLOW_PUBLISH_ENV, raising=False)


@pytest.fixture
def built(tmp_path):
    out = tmp_path / "built"
    return [
        _pack(out, "world", sources=("naturalearth", "geonames")),
        _pack(out, "usa", sources=("uscensus",)),
    ]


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
    ok = ["index-v3.json", "index.json", "SHA256SUMS", "world-2026.12.pw"]
    assert frozen.asset_problems("2026.12", ok) == []


@pytest.mark.parametrize(
    ("tag", "name", "message"),
    [
        ("2026.11.1", "world-2026.11.1.pw", "frozen schema-2 release"),
        ("2026.12", "index-v3.json", "no index.json: every release carries the frozen pointer"),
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
        "coverage-2026.12.json",
        "index-v3.json",
        "index.json",
        "releases.json",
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
    return _release(built, tmp_path / "release", plan=_plan_for(built, tmp_path / "plan-2026.12.json"))


@pytest.fixture
def github(tmp_path, monkeypatch):
    """GitHub without a network: `<root>/<owner>/<repo>/<tag>/<file>` is what a release serves at
    releases/download/<tag>/<file>, read by release_checks.fetch_url. Returns the root."""
    root = tmp_path / "github"

    def fetch(url):
        owner, repo, *rest = url.removeprefix("https://github.com/").split("/")
        assert rest[:2] == ["releases", "download"], url
        return root.joinpath(owner, repo, *rest[2:]).open("rb")  # FileNotFoundError is an OSError

    monkeypatch.setattr(release.release_checks, "fetch_url", fetch)
    return root


@pytest.fixture
def runs(monkeypatch, github):
    """subprocess.run recorded, and a `gh release create` uploading its assets to `github`."""
    calls = []

    def run(cmd, **kw):
        calls.append(((cmd,), kw))
        repo, tag = cmd[cmd.index("--repo") + 1], cmd[3]
        (folder := github / repo / tag).mkdir(parents=True, exist_ok=True)
        for asset in cmd[cmd.index("--notes-file") + 3 :]:
            (folder / Path(asset).name).write_bytes(Path(asset).read_bytes())

    monkeypatch.setattr(release.subprocess, "run", run)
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


def test_a_prerelease_isnt_the_latest_release(plan, runs):
    cmd = release.publish(plan, prerelease=True)
    assert "--prerelease" in cmd and "--latest" not in cmd


def test_the_mirrors_are_the_releases_own_page_then_the_extra_ones():
    github = "https://github.com/amolvenkataraman/placewise-data/releases/download/2026.12/"
    assert release.release_mirrors("2026.12") == (github,)
    assert release.release_mirrors("2026.12", ["https://cdn.example.org/pw/{version}"]) == (
        github, "https://cdn.example.org/pw/2026.12/",
    )  # fmt: skip
    with pytest.raises(ValueError, match="http"):
        release.release_mirrors("2026.12", ["/srv/pw"])


def test_publish_takes_the_repo_and_tag_as_arguments(plan, runs):
    cmd = release.publish(plan, repo="someone/mirror", tag="2026.12")
    assert cmd[3:6] == ["2026.12", "--repo", "someone/mirror"]
    # the index finds the packs in their version's directory: the tag is that version
    with pytest.raises(ValueError, match=r"tag 2026\.12\.2 isn't the packs' version 2026\.12"):
        release.publish(plan, tag="2026.12.2")
    assert runs == []


def test_publish_checks_the_files_before_and_once_published(
    tmp_path, built, runs, views, github, monkeypatch
):
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    plan = _release(built, tmp_path / "release", plan=_plan_for(built, tmp_path / "plan-2026.12.json"))
    served = github / release.DATA_REPO
    # an upload that lost a file: published, and refused when read back
    real = release.subprocess.run

    def lossy(cmd, **kw):
        real(cmd, **kw)
        (served / "2026.12" / "usa-2026.12.pw").unlink()

    monkeypatch.setattr(release.subprocess, "run", lossy)
    with pytest.raises(RuntimeError, match=r"usa: .*/2026\.12/usa-2026\.12\.pw is not reachable"):
        release.publish(plan, dry_run=False)
    monkeypatch.setattr(release.subprocess, "run", real)
    release.publish(plan, dry_run=False)
    # the next release lists world from 2026.12: it must be there, whole, before anything is uploaded
    add_computed_report(tmp_path, "2026.12.1")
    usa = _pack(tmp_path / "next", "usa", "2026.12.1", sources=("uscensus",))
    plan_doc = {"schema": 1, "version": "2026.12.1", "packs": {"world": {}, "usa": {}}}
    plan_doc["assets"] = {"count": 1 + len(EXTRA_ASSETS), "budget": 800}
    (plan_path := tmp_path / "plan-2026.12.1.json").write_text(json.dumps(plan_doc))
    second = _release(
        [usa], tmp_path / "next-release", pw=[plan.pw[0], *_pw([usa])], plan=plan_path,
        previous=json.loads(plan.index_v3.read_text()), releases=json.loads(plan.releases.read_text()),
    )  # fmt: skip
    assert second.carried == ("world",)
    world = served / "2026.12" / "world-2026.12.pw"
    world.write_bytes(world.read_bytes()[:-1])
    calls = len(runs)
    with pytest.raises(ValueError, match=r"world: .* not the index's"):
        release.publish(second, dry_run=False)
    assert len(runs) == calls
    world.write_bytes(plan.pw[0].read_bytes())
    release.publish(second, dry_run=False)
    assert len(runs) == calls + 1
    assert not (served / "2026.12.1" / "world-2026.12.pw").exists()  # uploaded once, in 2026.12


def test_publish_rejects_odd_tags_and_repos(plan, runs):
    with pytest.raises(ValueError, match="tag"):
        release.publish(plan, tag="latest")
    with pytest.raises(ValueError, match="repo"):
        release.publish(plan, repo="https://example.org/x")


def test_publish_never_touches_the_frozen_release_even_in_a_dry_run(plan, runs):
    with pytest.raises(ValueError, match=r"tag 2026\.11\.1 is the frozen"):
        release.publish(plan, tag="2026.11.1")
    plan.index.write_bytes(plan.index_v3.read_bytes())  # an index.json that isn't the pointer
    with pytest.raises(ValueError, match=r"index\.json: sha256 [0-9a-f]{64}, not the frozen pointer's"):
        release.publish(plan)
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
    plan = _release(
        built, tmp_path / "dirty", provenance=dirty, plan=_plan_for(built, tmp_path / "plan.json")
    )
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    with pytest.raises(ValueError, match=r"placewise-data.*uncommitted changes"):
        release.publish(plan, dry_run=False)
    assert runs == []


def test_publish_for_real_needs_the_release_plan(tmp_path, built, runs, views, monkeypatch):
    rel = _release(built, tmp_path / "unplanned")  # prepared without --plan: no plan.json
    assert rel.plan is None
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    with pytest.raises(ValueError, match=r"no plan\.json"):
        release.publish(rel, dry_run=False)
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
    plan = _plan_for(built, out.parent / "plan-2026.12.json")
    previous = out.parent / "previous-index-v3.json"  # the last release's, sharing no pack with this one
    previous.write_text(json.dumps({"schema": 3, "version": "2026.11.2", "packs": {}}))
    return [
        "--packs", *map(str, built), "--pw", *map(str, _pw(built)), "--plan", str(plan), "--out", str(out),
        "--names", "names.tsv.gz", "--previous", str(previous), *extra,
    ]  # fmt: skip


@pytest.fixture
def clean(monkeypatch):
    """The CLI reads the commits from git; `runs` stubs subprocess, so give it a clean checkout."""
    monkeypatch.setattr(release.build_manifest, "provenance", lambda lock: CLEAN)
    monkeypatch.setattr(release.quality, "problems", lambda *_: [])  # tests/packbuild/test_quality.py


def test_cli_prepares_only_by_default(tmp_path, built, clean, runs, capsys):
    out = tmp_path / "release"
    assert release.main(_argv(built, out)) == 0
    assert (out / "index-v3.json").is_file() and (out / "build-manifest.json").is_file() and runs == []
    printed = capsys.readouterr().out
    assert "world-2026.12.pw" in printed and "gh release create" in printed
    index = json.loads((out / "index-v3.json").read_text())
    assert index["mirrors"] == list(release.release_mirrors("2026.12"))


def test_cli_prerelease_says_how_to_promote_it(tmp_path, built, clean, runs, capsys):
    out = tmp_path / "release"
    argv = _argv(built, out, "--prerelease", "--mirror", "https://cdn.example.org/{version}/")
    assert release.main(argv) == 0
    printed = capsys.readouterr().out
    assert "--prerelease " in printed
    assert "gh release edit 2026.12 -R amolvenkataraman/placewise-data --prerelease=false" in printed
    assert json.loads((out / "index-v3.json").read_text())["mirrors"][1] == "https://cdn.example.org/2026.12/"


def test_cli_publish_refuses_without_the_environment_switch(tmp_path, built, runs, capsys):
    out = tmp_path / "release"
    assert release.main(_argv(built, out, "--publish")) == 2
    assert release.ALLOW_PUBLISH_ENV in capsys.readouterr().err
    assert runs == [] and not out.exists()  # refused before doing any work


def test_cli_publish_with_the_switch_runs_gh_once(tmp_path, built, clean, runs, views, monkeypatch):
    monkeypatch.setenv(release.ALLOW_PUBLISH_ENV, "1")
    out = tmp_path / "release"
    assert release.main(_argv(built, out, "--publish", "--tag", "2026.12")) == 0
    [((cmd,), kw)] = runs
    assert cmd[:4] == ["gh", "release", "create", "2026.12"] and kw == {"check": True}
