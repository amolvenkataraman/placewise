"""packbuild.release with its plan: plan.json is released, and the release must be the plan's packs
with the plan's asset count (which counts the attestation bundle made at publish)."""

import hashlib
import json

import pytest
from test_release import _pack, _release, lock  # noqa: F401  (the autouse sources.lock.json)
from test_release_coverage import add_computed_report

from packbuild.planner.units import EXTRA_ASSETS
from placewise.store import Store


@pytest.fixture
def built(tmp_path):
    add_computed_report(tmp_path)
    out = tmp_path / "out"
    return [_pack(out, "world"), _pack(out, "usa", about={"kind": "country", "covers": ["US"]})]


def _plan(tmp_path, packs=("world", "usa"), count=None, version="2026.12"):
    path = tmp_path / "plan-2026.12.json"
    doc = {
        "schema": 1,
        "version": version,
        "assets": {"count": count if count is not None else len(packs) + len(EXTRA_ASSETS), "budget": 800},
        "packs": {n: {"units": [n]} for n in packs},
    }
    path.write_text(json.dumps(doc))
    return path


def test_the_plan_is_released_as_plan_json_and_listed(tmp_path, built):
    plan_path = _plan(tmp_path)
    rel = _release(built, tmp_path / "release", plan=plan_path)
    assert rel.plan == tmp_path / "release" / "plan.json"
    assert rel.plan.read_bytes() == plan_path.read_bytes() and rel.plan in rel.assets
    sums = (tmp_path / "release" / "SHA256SUMS").read_text()
    manifest = json.loads(rel.manifest.read_text())
    assert " plan.json\n" in sums and "plan.json" in {o["name"] for o in manifest["outputs"]}


def test_what_the_release_writes_is_the_plans_other_assets(tmp_path, built):
    rel = _release(built, tmp_path / "release", plan=_plan(tmp_path))
    written = {p.name for p in rel.assets} - {p.name for p in rel.pw}
    assert written == {a.replace("<version>", "2026.12") for a in EXTRA_ASSETS}
    assert not any("sigstore" in a for a in written)
    index = json.loads(rel.index_v3.read_text())
    assert index["assets"]["count"] == len(rel.assets)


@pytest.mark.parametrize(
    ("kw", "message"),
    [
        ({"packs": ("world", "usa", "jpn-postal")}, "planned but not given: jpn-postal-2026.12.pw"),
        ({"packs": ("world",)}, "given but not planned: usa-2026.12.pw"),
        ({"count": 8}, "the plan counts 8 release assets, the release 10"),
        ({"version": "2026.11"}, "the plan is for 2026.11"),
    ],
)
def test_a_release_that_is_not_its_plan_is_refused(tmp_path, built, kw, message):
    with pytest.raises(ValueError, match="not its plan") as e:
        _release(built, tmp_path / "release", plan=_plan(tmp_path, **kw))
    assert message in str(e.value) and not (tmp_path / "release").exists()


def test_the_coverage_report_is_released_and_listed_where_old_readers_do_not_look(tmp_path, built):
    rel = _release(built, tmp_path / "release", plan=_plan(tmp_path))
    body = rel.coverage.read_bytes()
    index = json.loads(rel.index_v3.read_text())
    assert index["files"] == {
        "coverage-2026.12.json": {
            "url": "coverage-2026.12.json",
            "sha256": hashlib.sha256(body).hexdigest(),
            "size_bytes": len(body),
        }
    }
    assert json.loads(body)["countries"]["CA"]["depth"] == 3
    assert " coverage-2026.12.json\n" in rel.sums.read_text()
    assert set(Store(tmp_path / "d", index_url=rel.index_v3.as_uri()).available()) == {"world", "usa"}


def test_a_planned_release_without_a_coverage_report_is_refused(tmp_path, built):
    (tmp_path / "coverage" / "computed" / "2026.12.json").unlink()
    with pytest.raises(ValueError, match=r"no coverage report at .*packbuild\.coverage first"):
        _release(built, tmp_path / "release", plan=_plan(tmp_path))
    rel = _release(built, tmp_path / "release")  # without a plan it can't be published anyway
    assert rel.coverage is None and "files" not in json.loads(rel.index_v3.read_text())
