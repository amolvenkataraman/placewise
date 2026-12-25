"""eur-parks carried over from a published pack (packbuild.parks eur --from-pack), on the synthetic
sites of natda_kit: the same parks as a build from the EEA's file, read only from locked bytes."""

import hashlib
import json
import tarfile

import pytest
from natda_kit import write_natda

from packbuild import lockfile, parks
from packbuild.sources import url
from packbuild.sources.parks import carried, eea
from placewise.packs import open_pack

ASSET = "eur-parks-2026.11.1.tar.xz"


@pytest.fixture
def published(tmp_path, monkeypatch):
    """(the pack built from the EEA's file, its .tar.xz as a release holds it)."""
    monkeypatch.setattr(eea, "fetch", lambda cache, refresh=False: write_natda(tmp_path / "natda"))
    built = parks.build("eur", tmp_path / "cache", tmp_path / "old", "2026.11.1")
    asset = tmp_path / ASSET
    with tarfile.open(asset, "w:xz") as tar:
        tar.add(built, built.name)

    def down(cache, refresh=False):
        raise OSError("503")

    monkeypatch.setattr(eea, "fetch", down)
    return built, asset


def lock(tmp_path, monkeypatch, asset, sha256=None):
    entry = {
        "source": eea.SOURCE, "download": carried.DOWNLOAD, "file": f"{carried.DOWNLOAD}/{ASSET}",
        "kind": "file", "url": url(eea.SOURCE, carried.DOWNLOAD),
        "sha256": sha256 or hashlib.sha256(asset.read_bytes()).hexdigest(),
        "size": asset.stat().st_size, "retrieved": "2026-12-25", "licence": "CC-BY-4.0", "archived": True,
    }  # fmt: skip
    path = tmp_path / lockfile.NAME
    lockfile.dump([entry], path)
    monkeypatch.setenv(lockfile.ENV_LOCKFILE, str(path))
    monkeypatch.setattr(lockfile, "ENFORCE", True)
    return entry


def test_the_carried_pack_has_the_same_parks(published, tmp_path, monkeypatch):
    built, asset = published
    entry = lock(tmp_path, monkeypatch, asset)
    parks.main(["eur", "--from-pack", str(asset), "--version", "2026.12.2",
                "--cache-dir", str(tmp_path / "cache"), "--out", str(tmp_path / "new")])  # fmt: skip
    path = tmp_path / "new" / "eur-parks-2026.12.2"
    old, new = open_pack(built), open_pack(path, verify=True)
    assert list(new.layers) == list(old.layers) and set(new.sources) == {"eea-natda", "wikidata"}
    for name, layer in old.layers.items():
        assert new[name].sources == layer.sources
        rows = [[p[k].row(i) for i in range(len(p[k]))] for p, k in ((old, name), (new, name))]
        for a, b in zip(*rows, strict=True):
            assert a.pop("area_km2") == pytest.approx(b.pop("area_km2"), rel=1e-6)
            assert a == b
        for i in range(len(layer)):
            assert new[name].feature(i).outlines == layer.feature(i).outlines
    manifest = json.loads((path / "pack.json").read_text())
    assert (manifest["kind"], manifest["covers"]) == ("parks", ["GR", "XX"])
    assert new.names.exact("Nationalpark Alpha Kernzone").row.tolist()  # still found by its aliases
    # the release gates see the published pack as what this one was built from
    record = json.loads(lockfile.inputs_path(path).read_text())
    assert record["inputs"] == [{k: entry[k] for k in ("source", "file", "sha256")}]


def test_only_the_locked_asset_is_carried(published, tmp_path, monkeypatch):
    _, asset = published
    lock(tmp_path, monkeypatch, asset, sha256="0" * 64)
    with pytest.raises(lockfile.LockError):
        parks.build("eur", tmp_path / "cache", tmp_path / "new", "2026.12.2", from_pack=asset)
    assert not (tmp_path / "new").exists()


def test_another_pack_is_refused(published, tmp_path):
    built, _ = published
    other = tmp_path / "can-parks-2026.11.1.tar.xz"
    manifest = json.loads((built / "pack.json").read_text()) | {"name": "can-parks"}
    (built / "pack.json").write_text(json.dumps(manifest))
    with tarfile.open(other, "w:xz") as tar:
        tar.add(built, "can-parks-2026.11.1")
    with pytest.raises(ValueError, match="can-parks, not eur-parks"):
        carried.read(other, "eur-parks")


def test_from_pack_is_for_europe_alone(tmp_path):
    with pytest.raises(SystemExit):
        parks.main(["eur", "world", "--from-pack", "x.tar.xz", "--out", str(tmp_path)])
