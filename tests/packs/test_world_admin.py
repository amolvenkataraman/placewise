"""world-admin (#16): shared-arc simplification (packbuild.pack3.topology), overview bands
(packbuild.pack3.overview) and the pack built from a world pack (packbuild.world_admin)."""

import json
import math

import numpy as np
import pytest
from pack_kit import blob_features, blob_ring, polygon_layer

from packbuild import popgrid, world_admin, world_admin_names
from packbuild.pack3 import overview, topology
from placewise import _core
from placewise.model import Feature, Outline
from placewise.packs import open_pack, write_pack

CREATED = "2026-11-17T00:00:00Z"


def _jagged(n, south, north, lon, amp, rng):
    """A north-south border at `lon` of n vertices, wiggling by up to `amp` degrees."""
    lats = np.linspace(south, north, n)
    lons = lon + rng.uniform(-amp, amp, n)
    lons[0] = lons[-1] = lon
    return [(round(float(a), 7), round(float(b), 7)) for a, b in zip(lats, lons, strict=True)]


def _neighbours(rng, n=400, amp=0.001):
    """Two boxes sharing a jagged border (west and east of it), and one box around both."""
    border = _jagged(n, 0.0, 4.0, 2.0, amp, rng)
    west = [(0.0, 0.0), *border, (4.0, 0.0)]  # up the border, back along the north and west sides
    east = [(4.0, 4.0), *border[::-1], (0.0, 4.0)]
    whole = [(0.0, 0.0), (0.0, 4.0), (4.0, 4.0), (4.0, 0.0)]
    return west, east, whole


def _rings(*rings):
    lat = np.concatenate([[round(a * 1e7) for a, _ in r] for r in rings]).astype(np.int64)
    lon = np.concatenate([[round(b * 1e7) for _, b in r] for r in rings]).astype(np.int64)
    ring = np.concatenate([[0], np.cumsum([len(r) for r in rings])])
    return topology.Rings(lat, lon, ring)


def _pairs(v, vlat, vlon):
    return list(zip(vlat[v].tolist(), vlon[v].tolist(), strict=True))


def test_neighbours_keep_one_border_and_original_vertices():
    west, east, whole = _neighbours(np.random.default_rng(1))
    layers = [_rings(west, east), _rings(whole)]
    out, vlat, vlon = topology.simplify(layers, 0.002 * 1e7)  # 220 m in e7 degrees, wider than the wiggle
    a, b = (_pairs(v, vlat, vlon) for v in out[0])
    assert len(a) < len(west) / 2 and len(b) < len(east) / 2  # it did simplify
    on_border = {(round(la * 1e7), round(lo * 1e7)) for la, lo in west[1:-1]}
    shared_a = [p for p in a if p in on_border]
    shared_b = [p for p in b if p in on_border]
    assert shared_a == shared_b[::-1]  # the same vertices, walked the other way: no gap, no sliver
    originals = {(round(la * 1e7), round(lo * 1e7)) for la, lo in west + east + whole}
    assert set(a) | set(b) <= originals


def test_tolerance_zero_changes_nothing():
    rng = np.random.default_rng(2)
    west, east, whole = _neighbours(rng, n=50)
    layers = [_rings(west, east), _rings(whole)]
    out, vlat, vlon = topology.simplify(layers, 0.0)
    for layer, rings in zip(layers, out, strict=True):
        for k, v in enumerate(rings):
            want = list(zip(layer.lat[layer.ring[k] : layer.ring[k + 1]].tolist(),
                            layer.lon[layer.ring[k] : layer.ring[k + 1]].tolist(), strict=True))  # fmt: skip
            got = _pairs(v, vlat, vlon)
            start = got.index(want[0])
            assert got[start:] + got[:start] == want


def test_an_island_smaller_than_the_tolerance_collapses():
    island = [(1.0 + 0.0001 * math.sin(t), 1.0 + 0.0001 * math.cos(t)) for t in np.linspace(0, 6, 12)]
    island = [(round(a, 7), round(b, 7)) for a, b in island]
    (rings,), vlat, vlon = topology.simplify([_rings(island)], 0.01 * 1e7)
    assert len(set(_pairs(rings[0], vlat, vlon))) < 3  # callers drop it (or, world_admin, keep a triangle)


def _layer_arrays(features):
    lat, lon, ring, part, feature = [], [], [0], [0], [0]
    for f in features:
        for o in f.outlines:
            for r in o.rings:
                lat += [round(a * 1e7) for a, _ in r]
                lon += [round(b * 1e7) for _, b in r]
                ring.append(len(lat))
            part.append(len(ring) - 1)
        feature.append(len(part) - 1)
    return tuple(np.asarray(x, dtype=np.int64) for x in (lat, lon, ring, part, feature))


def test_an_overview_band_is_row_aligned_and_crosses_nothing_within_a_layer():
    rng = np.random.default_rng(3)
    centres = [(lat, lon) for lat in range(-60, 61, 12) for lon in range(-170, 171, 40)]  # apart
    features = [
        Feature(outlines=(Outline((blob_ring(a, b, 3.0, 300, rng, wiggle=0.05),)),)) for a, b in centres
    ]
    arrays = _layer_arrays(features)
    made = overview.band({"areas": arrays}, overview.BANDS[1][1])["areas"]
    feature, part, ring, lat, lon = made
    assert len(feature) == len(features) + 1 and feature[-1] == len(part) - 1 and part[-1] == len(ring) - 1
    assert ring[-1] == len(lat) < len(arrays[0]) / 2
    originals = set(zip(arrays[0].tolist(), arrays[1].tolist(), strict=True))
    assert set(zip(lat.tolist(), lon.tolist(), strict=True)) <= originals
    ids = np.arange(len(lat))
    rings = [ids[ring[k] : ring[k + 1]] for k in range(len(ring) - 1)]
    assert not overview.crossing_edges(rings, lat.astype(np.int64), lon.astype(np.int64))


def test_permuted_bands_follow_the_rows():
    features = blob_features(6, np.random.default_rng(4), vertices=(20, 40))
    made = overview.band({"areas": _layer_arrays(features)}, overview.BANDS[0][1])["areas"]
    perm = np.array([5, 3, 1, 0, 2, 4])
    feature, part, ring, lat, _ = overview.permute(made, perm)
    for row, src in enumerate(perm.tolist()):
        f0, f1 = made[0][src], made[0][src + 1]
        v0, v1 = made[2][made[1][f0]], made[2][made[1][f1]]
        g0, g1 = feature[row], feature[row + 1]
        assert lat[ring[part[g0]] : ring[part[g1]]].tolist() == made[3][v0:v1].tolist()


# -- the pack -------------------------------------------------------------------------------------------


def _world(tmp_path):
    """A world pack: countries AA and BB west and east of a wiggling border at 2°E, each split at
    2°N into admin1 units that share the border's vertices exactly, a disputed strip across the
    border, and a country_facts layer (world_admin keeps the four)."""
    from pack_kit import point_layer

    border = _jagged(301, 0.0, 4.0, 2.0, 0.002, np.random.default_rng(5))  # border[150] is at 2°N
    west, east = [(0.0, 0.0), *border, (4.0, 0.0)], [(4.0, 4.0), *border[::-1], (0.0, 4.0)]
    lat_mid = border[150][0]
    units = {
        "AA-S": [(0.0, 0.0), *border[:151], (lat_mid, 0.0)],
        "AA-N": [(lat_mid, 0.0), *border[150:], (4.0, 0.0)],
        "BB-S": [(lat_mid, 4.0), *border[150::-1], (0.0, 4.0)],
        "BB-N": [(4.0, 4.0), *border[:149:-1], (lat_mid, 4.0)],
    }

    def feature(ring, fid):
        return Feature(outlines=(Outline((tuple(ring),)),), id=fid)

    strip = [(1.0, 1.9), (1.0, 2.1), (1.5, 2.1), (1.5, 1.9)]
    layers = [
        polygon_layer([feature(west, "iso:AA"), feature(east, "iso:BB")], name="countries", cell_deg=0.5),
        polygon_layer([feature(r, f"iso:{k}") for k, r in units.items()], name="admin1", cell_deg=0.5),
        polygon_layer([feature(strip, "area:Strip")], name="worldviews", cell_deg=0.5),
        point_layer([1.0, 1.0], [1.0, 3.0], name="country_facts"),
    ]
    return write_pack(tmp_path / "packs", "world", "2026.11", layers, created=CREATED)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("wa")
    world = _world(tmp)
    path, report, bands = world_admin.build(world, tmp / "out", tolerance_m=100, quantum_e7=256)
    return world, path, report, bands


def test_world_admin_is_one_pw_with_the_admin_layers_and_overviews(built):
    _, path, report, bands = built
    assert path.name == "world-admin-2026.11.pw" and report["file_bytes"] == path.stat().st_size
    manifest = json.loads(_core.Pack(str(path)).manifest)
    assert manifest["name"] == "world-admin" and manifest["kind"] == "admin"
    assert manifest["requires"] == manifest["fallback"] == []
    assert manifest["derived_from"] == "world-2026.11"
    assert list(manifest["layers"]) == list(world_admin.LAYERS)
    outline = manifest["layers"]["countries"]["outline"]
    assert outline["from"] == "world-2026.11"
    assert outline["tolerance_e7"] == pytest.approx(125 * 1e7 / 111_320 + 192, abs=0.1)
    for name in world_admin.OVERVIEW:
        assert [b["zmax"] for b in manifest["layers"][name]["overview"]] == [1, 3]
    assert set(bands) == {0, 1}


def test_display_names_are_one_per_tag_in_the_bundled_and_local_languages():
    entries = [
        ("de", "Shanghai", "local", "cldr", "names"),
        ("en", "Shanghai", "local", "cldr", "location"),
        ("en", "Shanghai Municipality", "alias", "wikidata", "location"),
        ("sw", "Shanghai", "local", "cldr", "names"),  # neither bundled nor local
        ("und", "Shanghai Shi", "local", "pack:world", "location"),
        ("wuu", "上海", "local", "wikidata", "location"),  # local: kept though not bundled
        ("zh-Hans", "上海市", "local", "cldr", "location"),
        ("zh-Hant", "上海市", "local", "cldr", "names"),
        ("zh-Hant-HK", "上海市", "local", "cldr", "names"),  # zh-Hant answers it
        ("zh-Hant-TW", "上海", "local", "wikidata", "names"),
    ]
    assert [(t, x) for t, x, *_ in world_admin_names.display_names(entries)] == [
        ("de", "Shanghai"), ("en", "Shanghai"), ("und", "Shanghai Shi"), ("wuu", "上海"),
        ("zh-Hans", "上海市"), ("zh-Hant", "上海市"), ("zh-Hant-TW", "上海"),
    ]  # fmt: skip
    fallback = [("en", "Sansha", "transliteration", "geonames", "location")]
    assert world_admin_names.display_names(fallback) == [("en", "Sansha", "transliteration", "geonames")]


def test_names_are_those_of_the_worlds_table(tmp_path, monkeypatch):
    from packbuild.localnames.ship import tables
    from placewise.engine import Geocoder
    from placewise.model import Settings

    world = _world(tmp_path)
    ids = {name: list(open_pack(world).layers[name].column("id")) for name in world_admin_names.NAMED}
    texts = (("en", "Land", "location"), ("sw", "Nchi", "names"), ("zh-Hans", "地", "location"))
    rows = [
        ("world", layer, i, "CN", tag, f"{text} {i}", "local", "cldr", where)
        for layer in sorted(ids) for i in sorted(ids[layer])
        for tag, text, where in texts
    ] + [("world-towns", "towns", "x", "CN", "en", "Town", "local", "cldr", "location")]  # fmt: skip
    table = tmp_path / "names.tsv.gz"
    with tables.write_gz(table) as f:
        for row in (tables.COLUMNS, *rows):
            f.write("\t".join(row) + "\n")
    monkeypatch.setattr("packbuild.pack3.names.policy", lambda: {"CN": ["zh-Hans"]})
    named, *_ = world_admin.build(
        world, tmp_path / "out", tolerance_m=100, names=world_admin_names.names_for(table)
    )
    manifest = json.loads(_core.Pack(str(named)).manifest)
    assert set(manifest["names"]["layers"]) == set(world_admin_names.NAMED)
    assert set(manifest["languages"]) == {"en", "zh-Hans"}
    geo = Geocoder(packs=[str(named)], settings=Settings())
    for languages, text in ((["zh-Hans"], "地"), (["en"], "Land"), (["sw"], "地"), (None, "地")):
        country = geo.lookup(1.0, 1.0, languages=languages).country
        assert country.name == f"{text} {country.id}"


def test_far_from_every_outline_it_answers_as_the_world_pack(built):
    world, path, _, _ = built
    a, b = open_pack(world), open_pack(path)
    rng = np.random.default_rng(6)
    lats, lons = rng.uniform(-0.5, 4.5, 20_000), rng.uniform(-0.5, 4.5, 20_000)
    tol = 125 / 111_320 + 192e-7  # the manifest's tolerance, in degrees
    edges = [np.abs(lons - 2.0) - 0.002, np.abs(lats - 2.0), np.abs(lats), np.abs(lats - 4), np.abs(lons),
             np.abs(lons - 4)]  # fmt: skip
    near = np.minimum.reduce(edges) < tol
    for name in ("countries", "admin1"):
        fa = [None if r < 0 else a[name].feature(int(r)).id for r in a[name].query(lats, lons)]
        fb = [None if r < 0 else b[name].feature(int(r)).id for r in b[name].query(lats, lons)]
        differ = np.array([x != y for x, y in zip(fa, fb, strict=True)])
        assert not (differ & ~near).any()  # a difference only within the tolerance of an outline
        assert (~near).sum() > 15_000


# -- adaptive: tighter where people live ----------------------------------------------------------------


def test_split_tolerance_is_tight_only_where_near_and_borders_stay_shared():
    west, east, whole = _neighbours(np.random.default_rng(7))
    layers = [_rings(west, east), _rings(whole)]
    arcs = topology.Arcs(layers)
    near = arcs.lat >= 2 * 10**7  # the border's northern half is "populated"
    loose, tight = 0.002 * 1e7, 0.00001 * 1e7
    kept = arcs.simplify_split(loose, tight, near)
    out = arcs.rings(kept)
    a, b = (_pairs(v, arcs.lat, arcs.lon) for v in out[0])
    on_border = {(round(la * 1e7), round(lo * 1e7)) for la, lo in west[1:-1]}
    shared_a = [p for p in a if p in on_border]
    shared_b = [p for p in b if p in on_border]
    assert shared_a == shared_b[::-1]  # still one border, walked both ways
    north = [p for p in shared_a if p[0] > 2.01e7]
    south = [p for p in shared_a if p[0] < 1.99e7]
    all_north = [p for p in on_border if p[0] > 2.01e7]
    assert len(north) > 0.9 * len(all_north)  # tight: nearly every wiggle kept
    assert len(south) < 0.25 * len(north)  # loose: simplified away
    # nothing near: the same as the plain simplification
    plain = arcs.simplify(loose)
    split = arcs.simplify_split(loose, tight, np.zeros(len(arcs.lat), dtype=bool))
    assert all(np.array_equal(x, y) for x, y in zip(plain, split, strict=True))


def test_population_near_reaches_neighbouring_cells():
    d = np.zeros((180 * 2, 360 * 2), dtype=np.float32)
    d[90 * 2 - 1, 180 * 2] = 50.0  # the cell just north of (0, 0)
    pop = popgrid.Population(d, 2)
    assert pop.density(np.array([0.25]), np.array([0.25])).tolist() == [50.0]
    near = pop.near(np.array([0.25, -0.25, 3.0]), np.array([0.25, 0.75, 0.25]), threshold=10)
    assert near.tolist() == [True, True, False]


def test_adaptive_build_records_both_tolerances(tmp_path):
    world = _world(tmp_path)
    everywhere = popgrid.Population(np.full((180, 360), 100.0, dtype=np.float32), 1)
    adaptive = popgrid.Adaptive(everywhere, tolerance_m=10, threshold=10)
    path, *_ = world_admin.build(world, tmp_path / "out", tolerance_m=400, quantum_e7=256, adaptive=adaptive)
    plain, *_ = world_admin.build(world, tmp_path / "plain", tolerance_m=400, quantum_e7=256)
    outline = json.loads(_core.Pack(str(path)).manifest)["layers"]["countries"]["outline"]
    assert outline["tolerance_e7"] == pytest.approx(500 * 1e7 / 111_320 + 192, abs=0.1)
    assert outline["populated_tolerance_e7"] == pytest.approx(12.5 * 1e7 / 111_320 + 192, abs=0.1)
    assert path.stat().st_size > plain.stat().st_size  # every border is populated: more vertices kept


def test_long_edges_near_a_pole_keep_vertices_until_their_arcs_follow_the_line():
    # a parallel at 80°S over 40° of longitude: a straight line in latitude/longitude, which the
    # simplifier keeps as one edge, but whose great-circle arc bulges far toward the pole
    ring = [(-80.0, float(lon)) for lon in np.linspace(-60, -20, 401)] + [(-85.0, -20.0), (-85.0, -60.0)]
    (layer,) = [_rings([(round(a, 7), round(b, 7)) for a, b in ring])]
    arcs = topology.Arcs([layer])
    kept = arcs.simplify(0.0003 * 1e7)
    v = kept[0]
    sag = topology.sagitta_km(arcs.lat[v[:-1]], arcs.lon[v[:-1]], arcs.lat[v[1:]], arcs.lon[v[1:]])
    assert sag.max() > 10  # the simplified parallel's arc is kilometres off
    fixed = topology.refine_great_circle(arcs, kept, 0.01)[0]
    a, b = fixed[:-1], fixed[1:]
    sag = topology.sagitta_km(arcs.lat[a], arcs.lon[a], arcs.lat[b], arcs.lon[b])
    original = {(x, y) for x, y in zip(fixed[:-1].tolist(), fixed[1:].tolist(), strict=True)} & {
        (x, y) for x, y in zip(arcs.keys[0], (*arcs.keys[0][1:], arcs.keys[0][0]), strict=True)
    }
    merged = np.array([(x, y) not in original for x, y in zip(a.tolist(), b.tolist(), strict=True)])
    assert sag[merged].max() <= 0.01 and len(v) < len(fixed) < 401  # the pole's own edges stay as they are
    assert set(v.tolist()) <= set(fixed.tolist()) and fixed[0] == fixed[-1]
