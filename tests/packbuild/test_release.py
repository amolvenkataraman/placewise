"""Release tooling: `.pw` packs, index-v3.json, ATTRIBUTION.md, build-manifest.json and SHA256SUMS
from built packs, and the `gh release create` command. index.json is frozen at data 2026.11.1
(packbuild.frozen): every release carries the same pointer to it, and no schema-2 archive.
Synthetic packs only; nothing touches the network or runs gh."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from packbuild import build_manifest, frozen, lockfile, release
from placewise import attribution
from placewise.constants.licences import LICENCES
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


def _pack(out, name, version="2026.12", sources=("naturalearth",), inputs=(), about=None):
    layer = LayerData(
        name="spots",
        kind="point",
        columns={"id": [f"synthetic:{name}:0", f"synthetic:{name}:1"], "name": ["Spot A", "Spot B"]},
        sources=tuple(sources),
        lat=np.array([10.0, -20.5]),
        lon=np.array([30.25, -40.0]),
    )
    path = write_pack(out, name, version, [layer], created=CREATED, about=about)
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


def _plan_for(packs, path, version="2026.12"):
    """A plan-<version>.json planning exactly `packs` (pack directories), as the planner writes it."""
    from packbuild.planner.units import EXTRA_ASSETS

    names = [Path(p).name.removesuffix(f"-{version}") for p in packs]
    doc = {"schema": 1, "version": version, "packs": {n: {"units": [n]} for n in names}}
    doc["assets"] = {"count": len(names) + len(EXTRA_ASSETS), "budget": 800}
    Path(path).write_text(json.dumps(doc))
    return Path(path)


def _release(packs, out, **kw):
    """prepare_release with every pack's `.pw` (what a release publishes)."""
    kw.setdefault("provenance", CLEAN)
    return release.prepare_release(packs, out, pw=kw.pop("pw", None) or _pw(packs), **kw)


def exclude_names(data, *rows):
    """The overrides.json of `data`, a placewise-data checkout, excluding `rows` of (id, name)."""
    path = data / "datasets" / "names" / "overrides.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"excluded_aliases": [{"id": i, "name": n} for i, n in rows]}))
    return path


@pytest.fixture(autouse=True)
def lock(tmp_path, monkeypatch):
    """An empty sources.lock.json as placewise-data's, beside an overrides.json that excludes no
    name; tests add entries with lockfile.dump."""
    path = tmp_path / "sources.lock.json"
    exclude_names(tmp_path)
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


def _derived(tmp_path, sources, derived_from="world-2026.12"):
    """A schema-3 pack derived from the world pack (as packbuild.world_admin writes world-admin),
    with no schema-2 pack of its own in the release."""
    about = {"kind": "admin", "derived_from": derived_from} if derived_from else {"kind": "admin"}
    return _pw([_pack(tmp_path / "derived", "world-admin", sources=sources, about=about)])[0]


def test_a_pack_derived_from_a_released_pack_needs_no_schema_2_form(tmp_path, built):
    derived = _derived(tmp_path, ("naturalearth",))
    plan = _release(built, tmp_path / "release", pw=[*_pw(built), derived])
    assert "world-admin-2026.12.pw" in {p.name for p in plan.pw}


def test_attribution_credits_what_the_published_packs_cite(tmp_path, built, monkeypatch):
    # the conversion adds sources of its own (worldview and names tables): a .pw citing one its
    # schema-2 pack doesn't is credited in ATTRIBUTION.md
    real = release._pw_manifest

    def with_cldr(path):
        m = real(path)
        return {**m, "sources": [*m["sources"], "cldr"]} if m["name"] == "world" else m

    monkeypatch.setattr(release, "_pw_manifest", with_cldr)
    plan = _release(built, tmp_path / "release")
    assert "Unicode CLDR" in plan.attribution.read_text()


@pytest.mark.parametrize(
    "sources, derived_from",
    [
        (("naturalearth", "uscensus"), "world-2026.12"),
        (("naturalearth",), "world-2026.11"),
        (("naturalearth",), None),
    ],
)
def test_a_derived_pack_is_refused_unless_its_origin_and_sources_are_released(
    tmp_path, built, sources, derived_from
):
    # a source its origin lacks, an origin not in this release, or no origin named
    derived = _derived(tmp_path, sources, derived_from)
    with pytest.raises(ValueError, match="no schema-2 pack of the same version"):
        _release(built, tmp_path / "release", pw=[*_pw(built), derived])


def test_prepare_writes_pw_index_v3_attribution_manifest_and_sums(tmp_path, built):
    out = tmp_path / "release"
    plan = _release(built, out)
    names = {p.name for p in out.iterdir()}
    assert names == {
        "index-v3.json",
        "releases.json",
        "index.json",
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
        plan.releases,
        plan.index,
        plan.attribution,
        plan.disclaimer,
        plan.manifest,
        plan.sums,
        *plan.pw,
    )
    assert plan.notes.is_file() and plan.notes not in plan.assets


def test_every_release_carries_the_frozen_pointer_and_no_schema_2_archive(tmp_path, built):
    plan = _release(built, tmp_path / "release")
    assert plan.index == plan.out_dir / "index.json" and plan.index in plan.assets
    assert plan.index.read_bytes() == frozen.POINTER.read_bytes()
    assert not list(plan.out_dir.glob("*.tar.xz")) and not list(built[0].parent.glob("*.tar.xz"))
    assert not any(p.name.endswith(".tar.xz") for p in plan.assets)
    doc = json.loads(plan.manifest.read_text())
    assert {"name": "index.json", "sha256": frozen.POINTER_SHA256, "size": plan.index.stat().st_size} in doc[
        "outputs"
    ]


def test_index_v3_lists_each_pw_at_its_path_under_a_mirrors_base_with_its_hash(tmp_path, built):
    plan = _release(built, tmp_path / "release")
    doc = json.loads(plan.index_v3.read_text())
    assert doc["schema"] == 3 and doc["version"] == "2026.12" and set(doc["packs"]) == {"world", "usa"}
    world = doc["packs"]["world"]
    assert world["path"] == "2026.12/world-2026.12.pw" and "url" not in world  # never a URL
    assert world["sha256"] == _sha(plan.out_dir / "world-2026.12.pw")
    assert world["sources"] == ["naturalearth", "geonames"]
    assert doc["assets"] == {"count": len(plan.assets), "budget": release.ASSET_BUDGET}


def test_index_v3_credits_exactly_the_sources_its_packs_name(tmp_path, built):
    doc = json.loads(_release(built, tmp_path / "release").index_v3.read_text())
    used = {s for p in doc["packs"].values() for s in p["sources"]}
    assert list(doc["sources"]) == sorted(used)
    geonames, known = doc["sources"]["geonames"], attribution.source("geonames")
    assert geonames["credit"] == known.credit and geonames["licence"] == "CC-BY-4.0"
    assert geonames["licence_url"].startswith("https://creativecommons.org/")
    assert geonames["notice"] == LICENCES["CC-BY-4.0"].notice
    assert "licence_url" not in doc["sources"]["naturalearth"]  # public domain: no text to link
    with pytest.raises(KeyError, match="nowhere"):
        attribution.source_records(["geonames", "nowhere"])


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
    # written as <base>/<version>/, the base is a mirror the index's paths lead into
    plan = _release(built, tmp_path / "mirror" / "2026.12")
    store = Store(data_dir=tmp_path / "data", index_url=(plan.out_dir / "index.json").as_uri())
    assert store.install("usa").name == "usa-2026.12.pw"
    assert open_pack(store.install("world"), verify=True)["spots"].value("name", 1) in ("Spot A", "Spot B")


def _next_release(tmp_path, built, base):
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


def test_a_release_uploads_only_what_changed_and_lists_the_rest_from_its_own_release(tmp_path, built):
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


def test_a_pack_listed_again_must_be_the_file_the_previous_release_lists(tmp_path, built):
    first = _release(built, tmp_path / "mirror" / "2026.12")
    previous = json.loads(first.index_v3.read_text())
    usa = _pack(tmp_path / "next", "usa", "2026.12.1", sources=("uscensus",))
    other = _pack(tmp_path / "other", "world", sources=("naturalearth",))  # 2026.12, other bytes
    with pytest.raises(ValueError, match=r"not the [0-9a-f]{64} the previous release lists"):
        _release([usa], tmp_path / "out", pw=[*_pw([other]), *_pw([usa])], previous=previous)
    older = _pack(tmp_path / "older", "world", "2026.11.2")
    with pytest.raises(ValueError, match=r"world 2026\.11\.2 is neither of this release"):
        _release([usa], tmp_path / "out", pw=[*_pw([older]), *_pw([usa])], previous=previous)
    assert not (tmp_path / "out").exists()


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
    assert release.index_problems(doc) == []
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
        assert any(message in p for p in release.index_problems(bad)), change
    assert release.index_problems({**doc, "packs": {}}) == ["no packs"]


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
    # two packs and eight other files (without a plan, no plan.json): ten
    with pytest.raises(ValueError, match="10 release assets over the budget of 6"):
        _release(built, tmp_path / "release", budget=6)
    assert not (tmp_path / "release").exists()
    assert release.ASSET_BUDGET == 800


def test_refuses_nothing_to_release(tmp_path):
    with pytest.raises(ValueError, match="no packs"):
        release.prepare_release([], tmp_path / "release", pw=[])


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
    from packbuild.osm.sa import ABOUT

    notices = {k: v for k, v in ABOUT.items() if k not in ("requires", "kind")}
    pack = _pack(tmp_path / "built", "world-sa", sources=(with_share_alike_source,), about=notices)
    plan = _release([pack], tmp_path / "release")
    assert plan.packs == ("world-sa",)
    assert "Share-alike packs** (world-sa)" in plan.notes.read_text(encoding="utf-8")
    # without its licence and notices it is refused
    bare = _pack(tmp_path / "bare", "world-sa", sources=(with_share_alike_source,))
    with pytest.raises(ValueError, match="lacks share_alike"):
        _release([bare], tmp_path / "release2")
