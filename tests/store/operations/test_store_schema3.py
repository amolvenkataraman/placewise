"""Installing schema-3 packs: index-v3.json beside index.json, one `.pw` per pack, kept compressed
or inflated as the storage policy says (docs/pack-format.md, "The storage policy")."""

import json

import numpy as np
import pytest
from store_kit import make_store, sha256

from packbuild.pack3 import index as pack3_index
from packbuild.pack3.convert import convert
from placewise import _core
from placewise.packs import LayerData, open_pack, write_pack
from placewise.store import IntegrityError, UnsupportedSchemaError

VERSION = "2026.11"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A schema-2 world pack and its `.pw`."""
    root = tmp_path_factory.mktemp("s3store")
    rng = np.random.default_rng(1)
    n = 200
    spots = LayerData(
        "cities", "point",
        {"id": [f"geonames:{i}" for i in range(n)], "name": [f"Town {i}" for i in range(n)]},
        ("synthetic",), lat=rng.uniform(-60, 60, n), lon=rng.uniform(-180, 180, n),
    )  # fmt: skip
    s2 = write_pack(root / "s2", "world", VERSION, [spots])
    pw = root / f"world-{VERSION}.pw"
    convert(s2, pw)
    return s2, pw


@pytest.fixture
def v3_release(release, built):
    """A release with index.json (empty) and index-v3.json listing world as a `.pw`."""
    _, pw = built
    (release.root / pw.name).write_bytes(pw.read_bytes())
    doc = pack3_index.build([release.root / pw.name], budget=800, assets=4)
    (release.root / "index-v3.json").write_text(json.dumps(doc))
    release.write()  # index.json: schema 1, nothing listed
    return release


@pytest.mark.parametrize("storage", ["compressed", "inflated"])
def test_a_pw_installs_in_the_form_the_policy_names(data_dir, v3_release, built, storage):
    _, pw = built
    store = make_store(data_dir, v3_release, storage=storage)
    path = store.install("world")
    assert path.name == pw.name and path.is_file()
    core = _core.Pack(str(path))
    assert core.inflated == (storage == "inflated")
    if storage == "compressed":
        assert sha256(path.read_bytes()) == sha256(pw.read_bytes())
    else:
        assert path.stat().st_size > pw.stat().st_size
    assert store.installed() == {"world": [VERSION]}
    assert store.verify() == []
    assert store.size_on_disk("world", VERSION) == path.stat().st_size
    assert open_pack(store.current("world")).layers["cities"].count == 200
    assert store.install("world") == path  # intact: left alone
    assert store.remove("world") == [VERSION] and not path.exists()


def test_per_pack_storage_overrides_the_default(data_dir, v3_release):
    store = make_store(data_dir, v3_release, storage="compressed", storage_packs=("world:inflated",))
    assert _core.Pack(str(store.install("world"))).inflated


def test_bad_storage_settings_are_refused(data_dir, v3_release):
    with pytest.raises(ValueError, match="storage"):
        make_store(data_dir, v3_release, storage="zipped")
    with pytest.raises(ValueError, match="storage_packs"):
        make_store(data_dir, v3_release, storage_packs=("world",))


def test_a_damaged_pw_is_refused_and_nothing_is_left(data_dir, v3_release, built):
    _, pw = built
    data = bytearray(pw.read_bytes())
    data[-100] ^= 0xFF  # a frame's or section's bytes
    (v3_release.root / pw.name).write_bytes(bytes(data))
    doc = json.loads((v3_release.root / "index-v3.json").read_text())
    doc["packs"]["world"]["sha256"] = sha256(bytes(data))  # an index that agrees with the damage
    (v3_release.root / "index-v3.json").write_text(json.dumps(doc))
    with pytest.raises(IntegrityError):
        make_store(data_dir, v3_release).install("world")
    assert not any(p for p in (data_dir / "packs").iterdir() if not p.name.startswith("."))


def test_a_pw_listed_in_index_json_is_refused(data_dir, release, built):
    _, pw = built
    (release.root / pw.name).write_bytes(pw.read_bytes())
    release.packs["world"] = {
        "version": VERSION, "schema": 3, "url": pw.name, "sha256": sha256(pw.read_bytes()),
        "size_bytes": pw.stat().st_size, "sources": ["synthetic"],
    }  # fmt: skip
    release.write()
    with pytest.raises(UnsupportedSchemaError, match="index-v3"):
        make_store(data_dir, release).install("world")


def test_index_json_is_used_when_a_release_has_no_index_v3(data_dir, release):
    release.add("world", VERSION, schema=2)
    store = make_store(data_dir, release)
    assert store.install("world").name == f"world-{VERSION}"


@pytest.mark.parametrize("storage", ["compressed", "inflated"])
def test_the_published_digest_survives_either_form(data_dir, v3_release, built, storage):
    # the digest an app pins (#15): the published file's, whether kept as published or inflated
    _, pw = built
    store = make_store(data_dir, v3_release, storage=storage)
    path = store.install("world")
    assert store.published_sha256("world", VERSION) == sha256(pw.read_bytes())
    assert (sha256(path.read_bytes()) == sha256(pw.read_bytes())) == (storage == "compressed")
    assert store.published_sha256("world", "2027.01") is None  # not installed


def test_the_store_resolves_preferences_against_its_index_and_what_is_installed(data_dir, v3_release):
    store = make_store(data_dir, v3_release)
    r = store.resolve()
    assert [(c.name, c.action, c.reasons) for c in r.packs] == [("world", "download", ("base: world-wide",))]
    store.install("world")
    # the offline cache keeps what the resolver selects by, so a locked store resolves the same
    cached = json.loads(store.layout.index.read_text())["packs"]["world"]
    assert {"languages", "worldviews"} <= set(cached)
    assert make_store(data_dir, v3_release).resolve().packs[0].action == "keep"
    assert make_store(data_dir, v3_release, mode="locked").resolve().packs[0].action == "keep"


def test_data_plan_and_install_by_preferences(capsys, data_dir, v3_release):
    from placewise.cli import main

    base = ["--data-dir", str(data_dir), "--index-url", v3_release.index_url, "data"]
    assert main([*base, "plan", "--region", "fr", "--language", "local,en"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].split()[:3] == ["world", "base", "download"]
    assert "gap: kind country for FR" in out
    assert main([*base, "install", "--region", "FR"]) == 0
    assert f"world {VERSION} installed" in capsys.readouterr().out
    assert main([*base, "install", "--region", "FR"]) == 0
    assert f"world {VERSION} already installed" in capsys.readouterr().out
    assert main([*base, "install", "world", "--region", "FR"]) != 0
    assert "not both" in capsys.readouterr().err  # usage: exit 2


def test_a_version_built_again_replaces_the_installed_one(data_dir, v3_release, built, tmp_path):
    """A release rebuilt before it is published keeps its version: its sha256 says it is another."""
    store = make_store(data_dir, v3_release)
    path = store.install("world")
    assert store.update() == []
    old = path.read_bytes()

    layers = [LayerData("cities", "point", {"id": ["geonames:1"], "name": ["Rebuilt"]}, ("synthetic",),
                        lat=np.array([1.0]), lon=np.array([2.0]))]  # fmt: skip
    pw = v3_release.root / f"world-{VERSION}.pw"
    pw.unlink()
    convert(write_pack(tmp_path / "again", "world", VERSION, layers), pw)
    doc = pack3_index.build([pw], budget=800, assets=4)
    (v3_release.root / "index-v3.json").write_text(json.dumps(doc))

    locked = make_store(data_dir, v3_release, mode="locked")
    assert locked.ensure("world") == path and path.read_bytes() == old  # never downloads
    assert make_store(data_dir, v3_release).update() == [("world", VERSION, VERSION)]
    assert path.read_bytes() == pw.read_bytes()
    assert make_store(data_dir, v3_release).update() == []
    path.write_bytes(old)
    assert make_store(data_dir, v3_release).install("world", VERSION).read_bytes() == pw.read_bytes()
