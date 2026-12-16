"""Releases with schema-3 packs (placewise-data#3): `.pw` files listed in index-v3.json only, while
index.json keeps listing the schema-2 archives that released clients install."""

import json

import pytest
from test_release import _pack, _sha, lock  # noqa: F401 - lock: an autouse fixture

from packbuild import release
from placewise import _core
from placewise.packs import open_pack
from placewise.store import Store


@pytest.fixture
def with_pw(tmp_path):
    """Two schema-2 packs and their `.pw` conversions."""
    from packbuild.pack3.convert import convert

    out = tmp_path / "built"
    packs = [
        _pack(out, "world", sources=("naturalearth", "geonames")),
        _pack(out, "usa", sources=("uscensus",)),
    ]
    files = []
    for path in packs:
        target = tmp_path / f"{path.name}.pw"
        convert(path, target)
        files.append(target)
    return packs, files


def test_schema_3_packs_go_in_index_v3_only(tmp_path, with_pw):
    packs, files = with_pw
    plan = release.prepare_release(packs, tmp_path / "release", pw=files)
    index = json.loads(plan.index.read_text())
    v3 = json.loads(plan.index_v3.read_text())
    assert {e["url"] for e in index["packs"].values()} == {"world-2026.11.tar.xz", "usa-2026.11.tar.xz"}
    assert {e["schema"] for e in index["packs"].values()} == {2}
    assert v3["schema"] == 3 and v3["version"] == "2026.11"
    assert {n: e["url"] for n, e in v3["packs"].items()} == {
        "usa": "usa-2026.11.pw",
        "world": "world-2026.11.pw",
    }
    assert v3["packs"]["usa"]["requires"] == [] and v3["packs"]["usa"]["fallback"] == ["world"]
    assert v3["assets"] == {"count": len(plan.assets), "budget": release.ASSET_BUDGET}
    for name, e in v3["packs"].items():
        assert e["sha256"] == _sha(plan.out_dir / e["url"]), name
    sums = plan.sums.read_text()
    assert "index-v3.json" in sums and "world-2026.11.pw" in sums
    assert plan.index_v3 in plan.assets and set(plan.pw) <= set(plan.assets)


def test_a_new_client_installs_the_pw_and_an_old_one_the_archive(tmp_path, with_pw):
    packs, files = with_pw
    plan = release.prepare_release(packs, tmp_path / "release", pw=files)
    new = Store(data_dir=tmp_path / "new", index_url=plan.index.as_uri())
    assert new.install("usa").name == "usa-2026.11.pw"
    assert open_pack(new.install("world"), verify=True)["spots"].value("name", 1) in ("Spot A", "Spot B")
    # what a 0.2.x client reads: index.json alone
    old = _core.StoreIndex.parse(plan.index.read_bytes(), plan.index.as_uri())
    assert {e[2] for e in old.entries()} == {2}


def test_refuses_a_pw_with_no_schema_2_pack_beside_it(tmp_path, with_pw):
    packs, files = with_pw
    with pytest.raises(ValueError, match="no schema-2 pack"):
        release.prepare_release(packs[:1], tmp_path / "release", pw=files)
