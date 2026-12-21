"""A release's build-manifest.json (packbuild.build_manifest): the commits, inputs and outputs it
names, and what publishing needs of it. Synthetic packs only; nothing touches the network."""

import json
import subprocess

from test_release import CLEAN, _pack, _release, _sha
from test_release_publish import built, lock  # noqa: F401 (fixtures)

from packbuild import build_manifest, lockfile


def _entry(source, file, sha):
    return {
        "source": source, "download": file.split("/")[0], "file": file, "kind": "file",
        "url": f"https://example.org/{file}", "sha256": sha, "size": 7, "retrieved": "2026-12-15",
        "licence": "CC-BY-4.0", "archived": True,
    }  # fmt: skip


def test_the_manifest_names_commits_inputs_and_outputs(tmp_path, lock):  # noqa: F811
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


def test_check_files_finds_a_changed_or_missing_output(tmp_path, built):  # noqa: F811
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
    path = repo / "sources.lock.json"
    lockfile.dump([], path)
    outside = build_manifest.provenance(path)
    assert outside["data"]["commit"] is None and outside["data"]["dirty"] is None
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "sources.lock.json"], check=True)
    subprocess.run([*git, "commit", "-qm", "lock"], check=True)
    head = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    prov = build_manifest.provenance(path)
    assert prov["data"]["commit"] == head and prov["data"]["dirty"] is False
    assert prov["data"]["lockfile"] == {
        "path": "sources.lock.json",
        "sha256": _sha(path),
        "size": path.stat().st_size,
    }
    assert prov["code"]["repo"] == "amolvenkataraman/placewise"
    assert prov["data"]["datasets"] == "datasets"
    path.write_text(path.read_text() + " ")
    assert build_manifest.provenance(path)["data"]["dirty"] is True
    monkeypatch.setenv("PACKBUILD_DATASETS", str(tmp_path / "elsewhere"))
    assert build_manifest.provenance(path)["data"]["datasets"] is None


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
