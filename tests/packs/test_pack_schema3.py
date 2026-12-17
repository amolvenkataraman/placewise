"""Schema 3 end to end on synthetic packs: the converter (packbuild.pack3), the `.pw` reader through
open_pack and the engine, range reads over HTTP, and index-v3.json for a release."""

import functools
import hashlib
import http.server
import json
import threading
import urllib.request

import numpy as np
import pytest
from pack_kit import blob_features, point_layer, polygon_layer

from packbuild.pack3 import index as pack3_index
from packbuild.pack3.convert import cell16, convert, hilbert
from packbuild.pack3.prebuilt import convert_prebuilt, with_prebuilt
from placewise import _core
from placewise.engine import Geocoder
from placewise.packs import open_pack, write_pack
from placewise.packs.reader import PackIntegrityError, open_remote
from placewise.store.resolve import resolve

VERSION = "2026.11"


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    """A schema-2 pack of random polygons (overlapping, so first-match order matters) and
    points (with duplicates, so ties matter), and its schema-3 conversion."""
    root = tmp_path_factory.mktemp("pack3")
    rng = np.random.default_rng(7)
    areas = polygon_layer(blob_features(80, rng, holes=True), cell_deg=2.0)
    lat = rng.uniform(-60, 60, 3000)
    lon = rng.uniform(-180, 180, 3000)
    lat[1500:1600], lon[1500:1600] = lat[:100], lon[:100]  # exact duplicates: equal distances
    spots = point_layer(lat, lon, kind=[f"k{i % 7}" for i in range(3000)])
    s2 = write_pack(root / "s2", "world", VERSION, [areas, spots])
    pw = root / f"world-{VERSION}.pw"
    report = convert(s2, pw, threads=2)
    return s2, pw, report


def _points(n=4000, seed=11):
    rng = np.random.default_rng(seed)
    return rng.uniform(-70, 70, n), rng.uniform(-180, 180, n)


def _ids(layer, rows):
    return [None if r < 0 else layer.value("id", int(r)) for r in np.asarray(rows).tolist()]


def test_hilbert_matches_the_reader():
    # the converter's order is the Rust reader's (placewise_pack::pw::lookup::hilbert)
    x, y = cell16(np.array([0.0, 45.5, -89.9]), np.array([0.0, -120.25, 179.9]))
    d = hilbert(16, x, y)
    assert len(set(d.tolist())) == 3 and (d >= 0).all() and (d < 4**16).all()
    assert hilbert(1, [0, 0, 1, 1], [0, 1, 1, 0]).tolist() == [0, 1, 2, 3]


def test_converted_pack_answers_the_same(packs):
    s2, pw, report = packs
    a, b = open_pack(s2), open_pack(pw)
    assert b.schema3 and not a.schema3 and report["file_bytes"] == pw.stat().st_size
    lats, lons = _points()
    pa, pb = a.layers["areas"], b.layers["areas"]
    assert _ids(pa, pa.query(lats, lons)) == _ids(pb, pb.query(lats, lons))
    for lat, lon in zip(lats[:300], lons[:300], strict=True):
        assert _ids(pa, pa.query_all(lat, lon)) == _ids(pb, pb.query_all(lat, lon))
    sa, sb = a.layers["spots"], b.layers["spots"]
    for lat, lon in zip(lats[:500], lons[:500], strict=True):
        (ra, da), (rb, db) = sa.nearest(lat, lon, k=5), sb.nearest(lat, lon, k=5)
        assert _ids(sa, ra) == _ids(sb, rb) and np.allclose(da, db)
    # ties: at a duplicated point both rows are 0 km away; schema 2's first row wins in both
    for i in range(0, 100, 7):
        lat, lon = (float(v) for v in sa.point(i))
        (ra, _), (rb, _) = sa.nearest(lat, lon, k=2), sb.nearest(lat, lon, k=2)
        assert _ids(sa, ra) == _ids(sb, rb) == [f"synthetic:spots:{i}", f"synthetic:spots:{1500 + i}"]
    assert sorted(sa.column("kind")) == sorted(sb.column("kind"))


def test_engine_answers_the_same(packs):
    s2, pw, _ = packs
    a, b = Geocoder(packs=[s2]), Geocoder(packs=[pw])
    lats, lons = _points(300, seed=3)
    for lat, lon in zip(lats, lons, strict=True):
        ra, rb = a.lookup(lat, lon).to_dict(), b.lookup(lat, lon).to_dict()
        ra.pop("data_version", None), rb.pop("data_version", None)
        assert ra == rb


def test_range_lookups_match_the_mapped_file(packs):
    _, pw, _ = packs
    local = _core.Pack(str(pw))
    lats, lons = _points(200, seed=5)
    with _RangeServer(pw.parent) as server:
        fetch = server.fetcher(pw.name)
        remote = _core.Pack.remote(fetch, pw.stat().st_size, head_bytes=local.head_bytes)
        assert remote.head_bytes == local.head_bytes and remote.dir_sha256 == local.dir_sha256
        for lat, lon in zip(lats, lons, strict=True):
            assert remote.first_match("areas", lat, lon) == local.first_match("areas", lat, lon)
            assert remote.nearest_points("spots", lat, lon, 3) == local.nearest_points("spots", lat, lon, 3)
        row = local.first_match("areas", float(lats[0]), float(lons[0]))
        if row >= 0:
            assert remote.values("areas", row) == local.values("areas", row)
        assert server.requests and all(r is not None for r in server.ranges)
        # the whole pack opened by range answers like the file
        with pytest.raises(PackIntegrityError):
            open_remote(fetch, pw.stat().st_size, dir_sha256="0" * 64)
        pack = open_remote(fetch, pw.stat().st_size, url=server.url + pw.name, dir_sha256=local.dir_sha256)
        mapped = open_pack(pw)
        assert pack.name == "world"
        assert pack.layers["spots"].value("id", 42) == mapped.layers["spots"].value("id", 42)
        areas = pack.layers["areas"]
        assert _ids(areas, areas.query(lats, lons)) == _ids(
            mapped.layers["areas"], mapped.layers["areas"].query(lats, lons)
        )


def test_fids_are_stable(packs):
    _, pw, _ = packs
    core = _core.Pack(str(pw))
    b = open_pack(pw)
    for row in (0, 17, 2999):
        fid = core.fid("spots", row)
        assert core.row_of_fid("spots", fid) == row
        ident = b.layers["spots"].value("id", row)
        assert fid == int.from_bytes(hashlib.sha256(ident.encode()).digest()[:8], "big")


def test_inflated_form_reads_the_same(packs, tmp_path):
    s2, pw, _ = packs
    out = tmp_path / pw.name
    written = _core.Pack(str(pw)).inflate(str(out), "ab" * 32)
    assert written == out.stat().st_size > pw.stat().st_size
    inflated = _core.Pack(str(out))
    assert inflated.inflated and inflated.dir_sha256 != _core.Pack(str(pw)).dir_sha256
    inflated.verify()
    a, b = open_pack(s2), open_pack(out)
    lats, lons = _points(500, seed=9)
    assert _ids(a.layers["areas"], a.layers["areas"].query(lats, lons)) == _ids(
        b.layers["areas"], b.layers["areas"].query(lats, lons)
    )


def test_prebuilt_indexes_answer_the_same(packs, tmp_path):
    """The prebuilt indexes (docs/pack-format.md, "Prebuilt indexes") are added raw, every other
    section keeps its bytes, and distances and lookups answer as the pack without them."""
    s2, pw, _ = packs
    out = tmp_path / pw.name
    with_prebuilt(pw, out, threads=2)
    before = {r[0]: r for r in _core.Pack(str(pw)).sections()}
    after = {r[0]: r for r in _core.Pack(str(out)).sections()}
    added = sorted(set(after) - set(before))
    assert added == [f"areas/edges/{n}" for n in ("cap", "kids", "node")] + [
        f"spots/kd/{n}" for n in ("box", "node", "order")
    ]
    assert all(after[name][2] == 0 for name in added)  # codec raw
    a, b = _core.Pack(str(pw)), _core.Pack(str(out))
    lats, lons = _points(400, seed=13)
    la, lb = a.polygon_layer("areas"), b.polygon_layer("areas")
    for km in (None, 300.0):
        got = la.nearest_boundary(lats, lons, km), lb.nearest_boundary(lats, lons, km)
        for x, y in zip(*got, strict=True):
            np.testing.assert_array_equal(x, y)
    for x, y in zip(la.near_boundary(lats, lons, 150.0), lb.near_boundary(lats, lons, 150.0), strict=True):
        np.testing.assert_array_equal(x, y)
    ga, gb = Geocoder(packs=[s2]), Geocoder(packs=[out])
    for lat, lon in zip(lats[:150], lons[:150], strict=True):
        ra, rb = ga.lookup(lat, lon).to_dict(), gb.lookup(lat, lon).to_dict()
        ra.pop("data_version", None), rb.pop("data_version", None)
        assert ra == rb
    # converting with them gives the same sections
    again = tmp_path / "again" / pw.name
    again.parent.mkdir()
    convert_prebuilt(s2, again, threads=2)
    assert {r[0]: r for r in _core.Pack(str(again)).sections()} == after


def test_index_v3_lists_the_pack_and_the_resolver_reads_it(packs, tmp_path):
    _, pw, _ = packs
    doc = pack3_index.build([pw], budget=800, assets=7)
    entry = doc["packs"]["world"]
    assert doc["schema"] == 3 and doc["version"] == VERSION and doc["assets"] == {"count": 7, "budget": 800}
    assert entry["url"] == pw.name and entry["size_bytes"] == pw.stat().st_size
    assert entry["installed_bytes"] > entry["size_bytes"] > entry["head_bytes"] > 0
    assert entry["layers"] == {"areas": 80, "spots": 3000}
    resolution = resolve(doc)
    world = next(c for c in resolution.packs if c.name == "world")
    assert resolution.version == VERSION and world.head_bytes == entry["head_bytes"]
    with pytest.raises(ValueError, match="budget"):
        pack3_index.build([pw], budget=5, assets=7)


def test_index_json_check_catches_a_schema_3_leak():
    ok = {"schema": 1, "packs": {"world": {"schema": 2, "url": "world-2026.11.tar.xz"}}}
    assert pack3_index.check_v2_index(ok) == []
    leaked = {"schema": 1, "packs": {"world": {"schema": 3, "url": "world-2026.11.pw"}}}
    assert pack3_index.check_v2_index(leaked)


# -- a static server that honours Range ---------------------------------------------------------


class _RangeHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        spec = self.headers.get("Range")
        self.server.seen.append(spec)
        path = self.translate_path(self.path)
        with open(path, "rb") as fh:
            data = fh.read()
        if not spec:
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        start, _, end = spec.removeprefix("bytes=").partition("-")
        start, end = int(start), min(int(end), len(data) - 1)
        body = data[start : end + 1]
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _RangeServer:
    def __init__(self, directory):
        self.httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(_RangeHandler, directory=str(directory))
        )
        self.httpd.seen = []
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/"

    @property
    def ranges(self):
        return self.httpd.seen

    @property
    def requests(self):
        return len(self.httpd.seen)

    def fetcher(self, name):
        url = self.url + name

        def fetch(offset, length):
            req = urllib.request.Request(url, headers={"Range": f"bytes={offset}-{offset + length - 1}"})
            with urllib.request.urlopen(req, timeout=10) as r:
                assert r.status == 206
                return r.read()

        return fetch

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()


def test_manifest_carries_requires_and_fallback(packs):
    _, pw, _ = packs
    manifest = json.loads(_core.Pack(str(pw)).manifest)
    assert manifest["schema"] == 3 and "requires" in manifest and "fallback" in manifest
    assert manifest["layers"]["spots"]["order"] == "hilbert16"
