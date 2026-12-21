"""A release from the previous one (packbuild.release_index): only the packs that changed are
uploaded, the rest listed again at their paths in the release that published them, and an
incomplete or malformed index is refused (release_checks.index_problems). Synthetic packs only;
nothing touches the network."""

import hashlib
import json

import pytest
from test_release import _pack, _pw, _release, built, lock  # noqa: F401 (fixtures)

from packbuild import release_index
from packbuild.release_checks import index_problems
from placewise.store import Store


def _next_release(tmp_path, built, base):  # noqa: F811
    """2026.12 at <base>/2026.12/, then 2026.12.1 at <base>/2026.12.1/ with usa rebuilt and world
    the very file 2026.12 published."""
    first = _release(built, base / "2026.12")
    usa = _pack(tmp_path / "next", "usa", "2026.12.1", sources=("uscensus",))
    previous = json.loads(first.index_v3.read_text())
    second = _release(
        [usa], base / "2026.12.1", pw=[_pw(built)[0], *_pw([usa])], previous=previous,
        releases=json.loads(first.releases.read_text()),
    )  # fmt: skip
    return first, second, previous


def test_a_release_uploads_only_what_changed_and_lists_the_rest_from_its_own_release(tmp_path, built):  # noqa: F811
    base = tmp_path / "mirror"
    _, second, previous = _next_release(tmp_path, built, base)
    assert [p.name for p in second.pw] == ["usa-2026.12.1.pw"] and second.carried == ("world",)
    assert not (second.out_dir / "world-2026.12.pw").exists()
    doc = json.loads(second.index_v3.read_text())
    assert doc["version"] == "2026.12.1"
    assert doc["packs"]["world"] == {**previous["packs"]["world"], "version": "2026.12"}
    assert doc["packs"]["usa"]["path"] == "2026.12.1/usa-2026.12.1.pw"
    assert doc["assets"]["count"] == len(second.assets)
    assert json.loads(second.releases.read_text()) == {
        "schema": 1,
        "releases": [
            {"version": "2026.12.1", "schema": 3, "index": "2026.12.1/index-v3.json"},
            {"version": "2026.12", "schema": 3, "index": "2026.12/index-v3.json"},
            {"version": "2026.11.1", "schema": 2, "index": "2026.11.1/index.json"},
        ],
    }
    # a client of the new release keeps reading world from 2026.12's directory on the same mirror
    store = Store(data_dir=tmp_path / "data", index_url=(second.out_dir / "index.json").as_uri())
    assert store.install("world").name == "world-2026.12.pw"
    assert store.install("usa").name == "usa-2026.12.1.pw"


def test_a_pack_listed_again_must_be_the_file_the_previous_release_lists(tmp_path, built):  # noqa: F811
    first = _release(built, tmp_path / "mirror" / "2026.12")
    previous = json.loads(first.index_v3.read_text())
    usa = _pack(tmp_path / "next", "usa", "2026.12.1", sources=("uscensus",))
    other = _pack(tmp_path / "other", "world", sources=("naturalearth",))  # 2026.12, other bytes
    with pytest.raises(ValueError, match=r"not the [0-9a-f]{64} the previous release lists"):
        _release([usa], tmp_path / "out", pw=[*_pw([other]), *_pw([usa])], previous=previous)
    older = _pack(tmp_path / "older", "world", "2026.11.2")
    with pytest.raises(ValueError, match=r"world 2026\.11\.2 is neither of this release"):
        _release([usa], tmp_path / "out", pw=[*_pw([older]), *_pw([usa])], previous=previous)
    # usa as 2026.12 published it and as rebuilt
    with pytest.raises(ValueError, match="given at two versions: usa"):
        _release([usa], tmp_path / "out", pw=[*_pw(built), *_pw([usa])], previous=previous)
    assert not (tmp_path / "out").exists()


def test_a_pack_requiring_a_rebuilt_one_is_rebuilt_unless_it_names_it_by_content(tmp_path):
    """A names pack built before the content key names its target by name and version, which a
    rebuild changes: listed again beside a rebuilt target, its rows would be another build's. One
    that names its target by content is listed again where the rebuilt target keeps those `fid`
    sections, and refused where it doesn't."""
    names, world = tmp_path / "world-names-de-2026.12.pw", tmp_path / "world-2026.12.1.pw"
    names.write_bytes(b"names")
    world.write_bytes(b"world")
    entry = {"path": "2026.12/world-names-de-2026.12.pw", "version": "2026.12", "requires": ["world"],
             "sha256": hashlib.sha256(b"names").hexdigest()}  # fmt: skip
    previous = {"version": "2026.12", "packs": {"world-names-de": entry}}
    manifests = {
        names: {"name": "world-names-de", "version": "2026.12"},
        world: {"name": "world", "version": "2026.12.1"},
    }
    with pytest.raises(ValueError, match=r"world-names-de \(requires world\); rebuild them at 2026\.12\.1"):
        release_index.split(manifests, "2026.12.1", previous)
    # by content: the rebuilt world's fid sections are the ones the names pack was built against
    search = {"layers": ["cities", "admin1"], "rows": "world-2026.12",
              "rows_fid_sha256": {"cities": "a" * 64, "admin1": "b" * 64}}  # fmt: skip
    manifests[names] = {**manifests[names], "search": search}
    asked = []

    def fid_sha256(hashes):
        def read(path, layer):
            asked.append((path, layer))
            return hashes.get(layer)

        return read

    own, again = release_index.split(
        manifests, "2026.12.1", previous, fid_sha256({"cities": "a" * 64, "admin1": "b" * 64})
    )
    assert list(again) == ["world-names-de"] and list(own) == [world]
    assert {p for p, _ in asked} == {world}
    # a layer's rows changed, or a section is missing: rows of another build, so it is rebuilt
    for hashes in ({"cities": "a" * 64, "admin1": "c" * 64}, {"cities": "a" * 64}):
        with pytest.raises(ValueError, match=r"world-names-de \(requires world\)"):
            release_index.split(manifests, "2026.12.1", previous, fid_sha256(hashes))
    # a key that misses one of its layers claims nothing
    manifests[names]["search"] = {**search, "rows_fid_sha256": {"cities": "a" * 64}}
    with pytest.raises(ValueError, match=r"world-names-de \(requires world\)"):
        release_index.split(manifests, "2026.12.1", previous, fid_sha256({"cities": "a" * 64}))
    # its target unchanged too, it is listed again
    own, again = release_index.split(
        {names: manifests[names], tmp_path / "usa.pw": {"name": "usa", "version": "2026.12.1"}},
        "2026.12.1",
        previous,
    )
    assert list(again) == ["world-names-de"] and len(own) == 1


def test_an_incomplete_or_malformed_index_is_found():
    sha = "a" * 64
    good = {
        "path": "2026.12/world-2026.12.pw",
        "sha256": sha,
        "size_bytes": 9,
        "kind": "base",
        "requires": [],
    }
    doc = {"schema": 3, "version": "2026.12.1", "packs": {"world": {**good, "version": "2026.12"}}}
    assert index_problems(doc) == []
    for change, message in [
        ({"path": "../2026.12/world-2026.12.pw"}, "path"),
        ({"path": None}, "path"),
        ({"version": "2027.01"}, "after the release's"),
        ({"url": "https://elsewhere.example/w.pw"}, "a url beside its path"),
        ({"sha256": "A" * 64}, "sha256"),
        ({"size_bytes": 0}, "size_bytes"),
        ({"requires": ["usa"]}, "lacks: usa"),
    ]:
        bad = {**doc, "packs": {"world": {**doc["packs"]["world"], **change}}}
        assert any(message in p for p in index_problems(bad)), change
    assert index_problems({**doc, "packs": {}}) == ["no packs"]
