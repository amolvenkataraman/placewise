"""The placewise-world-admin crate (packbuild.world_admin_crate): what is committed agrees with
itself, and only the pack it names is ever fetched into it. Synthetic packs; no network."""

import hashlib
import json
import re
import shutil

import numpy as np
import pytest

from packbuild import world_admin_crate as crate
from packbuild.pack3.convert import convert
from placewise.constants.licences import LICENCES
from placewise.packs import LayerData, write_pack

DATA = crate.CRATE / "data"


def write_world_admin(out, name="world-admin", sources=("geonames",)):
    """A `.pw` with one point, citing `sources`."""
    layer = LayerData(
        "spots", "point", {"id": ["x:1"], "name": ["Somewhere"]}, sources,
        lat=np.array([1.0]), lon=np.array([2.0]), types={"id": "str", "name": "str"},
    )  # fmt: skip
    src = write_pack(out / "s2", name, "2026.11", [layer], created="2026-11-17T00:00:00Z")
    convert(src, out / f"{name}-2026.11.pw", level=3)
    return out / f"{name}-2026.11.pw"


def _toml(root, key):
    return re.search(rf'^{key} = "(.*)"$', (root / "Cargo.toml").read_text(encoding="utf-8"), re.M)[1]


def test_the_committed_crate_agrees_with_itself():
    records = json.loads((DATA / "sources.json").read_text(encoding="utf-8"))
    version = (DATA / "VERSION").read_text(encoding="utf-8")
    assert re.fullmatch(r"[0-9a-f]{64}", (DATA / "SHA256").read_text(encoding="utf-8"))
    assert _toml(crate.CRATE, "version").partition("-")[0] == crate.crate_version(version)
    assert _toml(crate.CRATE, "license") == crate.licence_expression(records)
    attribution = (DATA / "ATTRIBUTION.md").read_text(encoding="utf-8")
    assert list(records) == sorted(records)
    for r in records.values():
        assert r["credit"] in attribution
        assert r.get("notice") == LICENCES[r["licence"]].notice
    if (DATA / "world-admin.pw").is_file():  # fetched or built here, never committed
        assert crate.fetch() == DATA / "world-admin.pw"


def test_crate_versions():
    assert crate.crate_version("2026.12") == "2026.12.0"
    assert crate.crate_version("2027.01.2", "rc.1") == "2027.1.2-rc.1"


def test_a_licence_spdx_lacks_is_refused():
    with pytest.raises(ValueError, match="LicenseRef-KOGL-Type-1"):
        crate.licence_expression({"x": {"licence": "LicenseRef-KOGL-Type-1"}})
    assert crate.licence_expression({"x": {"licence": "LicenseRef-public-domain"}}) == "(Apache-2.0 OR MIT)"


@pytest.fixture
def copy(tmp_path):
    root = tmp_path / "crate"
    root.mkdir()
    shutil.copyfile(crate.CRATE / "Cargo.toml", root / "Cargo.toml")
    return root


def test_update_then_fetch(tmp_path, copy):
    pack = write_world_admin(tmp_path, sources=("geonames", "cldr"))
    assert crate.update(pack, copy, "rc.2") == "2026.11.0-rc.2" == _toml(copy, "version")
    assert _toml(copy, "license") == "(Apache-2.0 OR MIT) AND CC-BY-4.0 AND Unicode-3.0"
    assert (copy / "data/SHA256").read_text() == hashlib.sha256(pack.read_bytes()).hexdigest()
    kept = copy / "data/world-admin.pw"
    kept.unlink()
    assert crate.fetch(copy, pack.as_uri()).read_bytes() == pack.read_bytes()
    kept.unlink()
    other = tmp_path / "other.pw"
    other.write_bytes(b"not the pack")
    with pytest.raises(ValueError, match="sha256"):
        crate.fetch(copy, other.as_uri())
    assert not kept.exists()


def test_update_takes_only_the_world_admin_pack(tmp_path, copy):
    with pytest.raises(ValueError, match="not 'world-admin'"):
        crate.update(write_world_admin(tmp_path, name="world"), copy)
