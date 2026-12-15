# ruff: noqa: E741, B007, N806, RUF046  (throwaway spike code)
"""Frame-size spike for pack schema 3: sizes, range requests per lookup and per region, open time.

    uv run --with zstandard python -I spikes/schema3/bench.py <packs-dir> <work-dir> > results.json

<packs-dir> holds the unpacked 2026.11.1 schema-2 packs (world-2026.11.1/ ...), <work-dir> gets the
converted files. Throwaway: see s3.py.
"""

import http.server
import json
import math
import subprocess
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3

PACKS = ["world", "ind", "usa"]
# the published schema-2 release assets (gh release view 2026.11.1 -R amolvenkataraman/placewise-data)
XZ_ARCHIVE = {"world": 14316396, "ind": 17892484, "usa": 29240860}
VERSION = "2026.11.1"
ORDERS = ["orig", "hilbert"]
H = ["hilbert"]
CONFIGS = {  # frame: bytes per frame (0: one per section) or (small, large) by section kind
    "f16k": dict(frame=16384),
    "f64k": dict(frame=65536),
    "f256k": dict(frame=262144),
    "f1m": dict(frame=1048576),
    "whole": dict(frame=0),
    "m16-64": dict(frame=(16384, 65536)),
    "m16-64-delta": dict(frame=(16384, 65536), delta=True),
    "rg256-delta": dict(frame=(16384, 65536), delta=True, rowgroup=256, orders=H),
    "rg1024-delta": dict(frame=(16384, 65536), delta=True, rowgroup=1024, orders=H),
    "rg4096-delta": dict(frame=(16384, 65536), delta=True, rowgroup=4096, orders=H),
    "rg1024-delta-256k": dict(frame=(16384, 262144), delta=True, rowgroup=1024, orders=H),
}

POINTS = {
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "rajasthan": (26.9, 72.0),
    "nyc": (40.7128, -74.0060),
    "kansas": (38.5, -98.5),
    "la": (34.0522, -118.2437),
    "london": (51.5074, -0.1278),
    "tokyo": (35.6762, 139.6503),
    "pacific": (0.0, -150.0),
}
PACK_POINTS = {
    "world": ["mumbai", "delhi", "nyc", "kansas", "london", "tokyo", "pacific"],
    "ind": ["mumbai", "delhi", "rajasthan"],
    "usa": ["nyc", "kansas", "la"],
}
# about 28 km x 30 km round a city centre
REGIONS = {"world": ["mumbai", "nyc", "london"], "ind": ["mumbai", "delhi"], "usa": ["nyc", "la"]}
HALF = (0.125, 0.15)


# -- lookups over a V3 reader ---------------------------------------------------------------------


def grid_cell(meta, lat, lon):
    g = meta["grid"]
    d = g["cell_deg"]
    R, C = math.ceil(180 / d), math.ceil(360 / d)
    row = min(max(int(math.floor((lat + 90) / d)), 0), R - 1)
    col = min(max(int(math.floor((lon + 180) / d)), 0), C - 1)
    r, j = row - g["row0"], (col - g["col0"]) % C
    if 0 <= r < g["rows"] and j < g["cols"]:
        return r * g["cols"] + j
    return None


def pip(lat, lon, lats, lons, rings):
    """Even-odd over all rings; rings = list of (a, b) vertex ranges into lats/lons (e7)."""
    y, x = lat * 1e7, lon * 1e7
    inside = False
    for a, b in rings:
        ys, xs = lats[a:b].astype(np.float64), lons[a:b].astype(np.float64)
        y2, x2 = np.roll(ys, -1), np.roll(xs, -1)
        cross = (ys > y) != (y2 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = xs + (y - ys) * (x2 - xs) / (y2 - ys)
        inside ^= bool(np.count_nonzero(cross & (x < xi)) % 2)
    return inside


def neighbour_keys(level, lat, lon, span=1):
    n = 1 << level
    x, y = s3.cell_xy(lat, lon, level)
    xs = [(int(x) + dx) % n for dx in range(-span, span + 1)]
    ys = [min(max(int(y) + dy, 0), n - 1) for dy in range(-span, span + 1)]
    return sorted({int(s3.hilbert(level, np.array([a]), np.array([b]))[0]) for a in xs for b in ys})


def region_keys(level, s, w, n_, e):
    n = 1 << level
    x0, y0 = s3.cell_xy(s, w, level)
    x1, y1 = s3.cell_xy(n_, e, level)
    xs, ys = np.meshgrid(np.arange(int(x0), int(x1) + 1), np.arange(int(y0), int(y1) + 1))
    return sorted(set(s3.hilbert(level, xs.ravel() % n, ys.ravel()).tolist()))


def _attributes(r, rows_by_layer):
    """Rounds G-I: every column of the given rows, strings resolved."""
    man = r.manifest["layers"]
    wants, keys = [], []
    for layer, rows in rows_by_layer.items():
        for f, spec in man[layer]["fields"].items():
            sec = f"{layer}/col/{f}"
            if sec not in r.sections:
                continue
            for row in rows:
                wants.append((sec, row, row + 1))
                keys.append((layer, f, spec["type"]))
    if not wants:
        return {}
    vals = r.elems(wants)
    sw = []
    for (layer, f, t), v in zip(keys, vals, strict=True):
        if t == "str" and int(v[0]) > 0:
            n = r.sections[f"{layer}/strings.bin"]["raw_len"]
            sw.append((f"{layer}/strings.bin", int(v[0]), min(int(v[0]) + 128, n)))
    if sw:
        r.elems(sw)  # a string longer than 127 bytes would need one more read: none here
    return {}


def lookup(r, lat, lon):
    """Reverse lookup through every layer: first-match polygon, nearest point. Returns winners."""
    man = r.manifest["layers"]
    a_wants, a_meta = [], []
    for layer, meta in man.items():
        if meta["kind"] == "polygon":
            c = grid_cell(meta, lat, lon)
            if c is not None:
                a_wants += [(f"{layer}/grid/cell", c, c + 2), (f"{layer}/grid/inside", c, c + 1)]
                a_meta.append(("poly", layer))
        else:
            ks = neighbour_keys(meta["pcell_level"], lat, lon)
            a_wants += [(f"{layer}/pcell/start", k, k + 2) for k in ks]
            a_meta.append(("pt", layer, len(ks)))
    res = r.elems(a_wants)
    k = 0
    winners, b_wants, b_meta = {}, [], []
    for m in a_meta:
        if m[0] == "poly":
            cell, inside = res[k], res[k + 1]
            k += 2
            if inside[0] >= 0:
                winners[m[1]] = int(inside[0])
            elif cell[1] > cell[0]:
                b_wants.append((f"{m[1]}/grid/items", int(cell[0]), int(cell[1])))
                b_meta.append(m)
        else:
            starts = res[k : k + m[2]]
            k += m[2]
            for st in starts:
                if st[1] > st[0]:
                    if f"{m[1]}/pcell/items" in r.sections:
                        b_wants.append((f"{m[1]}/pcell/items", int(st[0]), int(st[1])))
                    else:
                        b_wants += [
                            (f"{m[1]}/geom/lat", int(st[0]), int(st[1])),
                            (f"{m[1]}/geom/lon", int(st[0]), int(st[1])),
                        ]
                    b_meta.append(("pt", m[1], int(st[0])))
    res = r.elems(b_wants)
    # round C
    c_wants, c_meta, pts, pt_wants = [], [], {}, []
    k = 0
    for m in b_meta:
        if m[0] == "poly":
            items = res[k]
            k += 1
            for it in items:
                c_wants.append((f"{m[1]}/geom/bbox", int(it), int(it) + 1))
            c_meta.append((m[1], [int(i) for i in items]))
        else:
            layer = m[1]
            if f"{layer}/pcell/items" in r.sections:
                for it in res[k]:
                    pt_wants += [
                        (f"{layer}/geom/lat", int(it), int(it) + 1),
                        (f"{layer}/geom/lon", int(it), int(it) + 1),
                    ]
                    pts.setdefault(layer, []).append(int(it))
                k += 1
            else:
                la, lo = res[k], res[k + 1]
                k += 2
                for i in range(len(la)):
                    pts.setdefault(layer, []).append((m[2] + i, la[i], lo[i]))
    res = r.elems(c_wants + pt_wants)
    k = 0
    poly_cands = {}
    y, x = lat * 1e7, lon * 1e7
    for layer, items in c_meta:
        cs = []
        for it in items:
            s_, w, n_, e = res[k][0]
            k += 1
            inlon = (w <= x <= e) if w <= e else (x >= w or x <= e)
            if s_ <= y <= n_ and inlon:
                cs.append(it)
        poly_cands[layer] = cs
    for layer, lst in pts.items():
        best = None
        for p in lst:
            if isinstance(p, int):
                la, lo = res[k][0], res[k + 1][0]
                k += 2
                row = p
            else:
                row, la, lo = p
            d = s3_hav(lat, lon, la / 1e7, lo / 1e7)
            if best is None or (d, row) < best:
                best = (d, row)
        if best:
            winners[layer] = best[1]
    # rounds D-F: every bbox-passing candidate's geometry in one go per stage
    flat = [(layer, c) for layer, cs in poly_cands.items() for c in cs]
    geo = {}
    if flat:
        # batch across layers: rounds are shared
        geo = _geometry_multi(r, flat)
    for layer, cs in poly_cands.items():
        for c in cs:
            la, lo, rings = geo[layer, c]
            if pip(lat, lon, la, lo, rings):
                winners[layer] = c
                break
    _attributes(r, {layer: [row] for layer, row in winners.items()})
    return winners


def _geometry_multi(r, flat):
    feat = r.elems([(f"{l}/geom/feature", c, c + 2) for l, c in flat])
    parts = r.elems(
        [(f"{l}/geom/part", int(f[0]), int(f[1]) + 1) for (l, c), f in zip(flat, feat, strict=True)]
    )
    rings = r.elems(
        [(f"{l}/geom/ring", int(p[0]), int(p[-1]) + 1) for (l, c), p in zip(flat, parts, strict=True)]
    )
    vw = []
    for (l, c), ri in zip(flat, rings, strict=True):
        vw += [(f"{l}/geom/lat", int(ri[0]), int(ri[-1])), (f"{l}/geom/lon", int(ri[0]), int(ri[-1]))]
    verts = r.elems(vw)
    geo = {}
    for i, ((l, c), ri) in enumerate(zip(flat, rings, strict=True)):
        base = int(ri[0])
        geo[l, c] = (
            verts[2 * i],
            verts[2 * i + 1],
            [(int(ri[j]) - base, int(ri[j + 1]) - base) for j in range(len(ri) - 1)],
        )
    return geo


def s3_hav(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(a)))


def region(r, lat, lon):
    """Everything a map view of ~28 x 30 km needs: features whose bbox meets it (geometry and
    attributes) and points inside it."""
    s, w, n_, e = lat - HALF[0], lon - HALF[1], lat + HALF[0], lon + HALF[1]
    man = r.manifest["layers"]
    a_wants, a_meta = [], []
    for layer, meta in man.items():
        if meta["kind"] == "polygon":
            g = meta["grid"]
            c0, c1 = grid_cell(meta, s, w), grid_cell(meta, n_, e)
            if c0 is None or c1 is None:
                continue
            r0, j0 = divmod(c0, g["cols"])
            r1, j1 = divmod(c1, g["cols"])
            for rr in range(r0, r1 + 1):
                a_wants.append((f"{layer}/grid/cell", rr * g["cols"] + j0, rr * g["cols"] + j1 + 2))
            a_meta.append(("poly", layer, r1 - r0 + 1))
        else:
            ks = region_keys(meta["pcell_level"], s, w, n_, e)
            a_wants += [(f"{layer}/pcell/start", k_, k_ + 2) for k_ in ks]
            a_meta.append(("pt", layer, len(ks)))
    res = r.elems(a_wants)
    k = 0
    b_wants, b_meta = [], []
    for m in a_meta:
        chunk = res[k : k + m[2]]
        k += m[2]
        for c in chunk:
            if c[-1] > c[0]:
                if m[0] == "poly":
                    b_wants.append((f"{m[1]}/grid/items", int(c[0]), int(c[-1])))
                elif f"{m[1]}/pcell/items" in r.sections:
                    b_wants.append((f"{m[1]}/pcell/items", int(c[0]), int(c[-1])))
                else:
                    b_wants += [
                        (f"{m[1]}/geom/lat", int(c[0]), int(c[-1])),
                        (f"{m[1]}/geom/lon", int(c[0]), int(c[-1])),
                    ]
                b_meta.append((m[0], m[1], int(c[0])))
    res = r.elems(b_wants)
    k = 0
    poly, pts, c_wants = {}, {}, []
    for m in b_meta:
        if m[0] == "poly":
            poly.setdefault(m[1], set()).update(int(i) for i in res[k])
            k += 1
        elif f"{m[1]}/pcell/items" in r.sections:
            pts.setdefault(m[1], []).extend(int(i) for i in res[k])
            k += 1
        else:
            la, lo = res[k], res[k + 1]
            k += 2
            for i in range(len(la)):
                if s * 1e7 <= la[i] <= n_ * 1e7 and w * 1e7 <= lo[i] <= e * 1e7:
                    pts.setdefault(m[1], []).append(m[2] + i)
    order = []
    for layer, cs in poly.items():
        for c in sorted(cs):
            c_wants.append((f"{layer}/geom/bbox", c, c + 1))
            order.append(("poly", layer, c))
    for layer, ps in pts.items():
        if f"{layer}/pcell/items" in r.sections:
            for p in ps:
                c_wants += [(f"{layer}/geom/lat", p, p + 1), (f"{layer}/geom/lon", p, p + 1)]
                order.append(("pt", layer, p))
    res = r.elems(c_wants)
    k = 0
    flat, rows = [], {}
    for o in order:
        if o[0] == "poly":
            s_, w_, n2, e_ = res[k][0]
            k += 1
            if s_ <= n_ * 1e7 and n2 >= s * 1e7 and w_ <= e * 1e7 and e_ >= w * 1e7:
                flat.append((o[1], o[2]))
                rows.setdefault(o[1], []).append(o[2])
        else:
            la, lo = res[k][0], res[k + 1][0]
            k += 2
            if s * 1e7 <= la <= n_ * 1e7 and w * 1e7 <= lo <= e * 1e7:
                rows.setdefault(o[1], []).append(o[2])
    for layer, ps in pts.items():
        if f"{layer}/pcell/items" not in r.sections:
            rows.setdefault(layer, []).extend(ps)
    if flat:
        _geometry_multi(r, flat)
    _attributes(r, rows)
    return {layer: len(v) for layer, v in rows.items()}


# -- driver ---------------------------------------------------------------------------------------


def measure_file(path):
    out = {"lookups": {}, "regions": {}, "lookups_prefetched": {}}
    pack = Path(path).name.split("-")[0]
    for name in PACK_POINTS[pack]:
        src = s3.Source(path)
        r = s3.V3(src)
        head = (src.requests, src.bytes)
        rounds0 = r.rounds
        win = lookup(r, *POINTS[name])
        out["lookups"][name] = dict(
            requests=src.requests - head[0],
            bytes=src.bytes - head[1],
            rounds=r.rounds - rounds0,
            decoded=sum(len(v) for v in r.cache.values()),
            winners={k: int(v) for k, v in win.items()},
        )
    for name in PACK_POINTS[pack]:
        src = s3.Source(path)
        r = s3.V3(src)
        h = (src.requests, src.bytes)
        r.read_bytes_round([(n_, 0, s_["raw_len"]) for n_, s_ in r.sections.items() if s3.is_index(n_)])
        pre = (src.requests - h[0], src.bytes - h[1])
        rounds0 = r.rounds
        lookup(r, *POINTS[name])
        out["lookups_prefetched"][name] = dict(
            prefetch_requests=pre[0],
            prefetch_bytes=pre[1],
            requests=src.requests - h[0] - pre[0],
            bytes=src.bytes - h[1] - pre[1],
            rounds=r.rounds - rounds0,
        )
    for name in REGIONS[pack]:
        src = s3.Source(path)
        r = s3.V3(src)
        head = (src.requests, src.bytes)
        rounds0 = r.rounds
        cnt = region(r, *POINTS[name])
        out["regions"][name] = dict(
            requests=src.requests - head[0],
            bytes=src.bytes - head[1],
            rounds=r.rounds - rounds0,
            features=cnt,
        )
    src = s3.Source(path)
    r = s3.V3(src)
    out["head"] = dict(requests=src.requests, bytes=src.bytes, dir_bytes=r.head_bytes)
    t = time.perf_counter()
    for _ in range(20):
        src2 = s3.Source.__new__(s3.Source)
        src2.buf, src2.url, src2.requests, src2.bytes = src.buf, None, 0, 0
        s3.V3(src2)
    out["open_ms_inmemory_py"] = (time.perf_counter() - t) / 20 * 1000
    return out


def build(job):
    pack, order, packs_dir, work = job
    man, files = s3.load_schema2(Path(packs_dir) / f"{pack}-{VERSION}")
    if order == "hilbert":
        s3.reorder_hilbert(man, files)
    s3.point_index(man, files, order == "hilbert")
    s3.nul_strings(man, files)
    secs = s3.sections_of(man, files)
    res = {}
    raw = Path(work) / f"{pack}-{order}-raw.pw"
    head, size = s3.write_v3(raw, secs, 0, compress=False)
    subprocess.run(
        ["zstd", "-q", "-f", "-19", "--long=27", "-T1", str(raw), "-o", str(raw) + ".zst"], check=True
    )
    res["raw"] = dict(size=size, head=head, zstd19_long=Path(str(raw) + ".zst").stat().st_size)
    rg = {l: m["count"] for l, m in json.loads(secs[0][3])["layers"].items()}
    for cname, kw in CONFIGS.items():
        if order not in kw.get("orders", ORDERS):
            continue
        kw = {k: v for k, v in kw.items() if k != "orders"}
        if "rowgroup" in kw:
            g = kw.pop("rowgroup")
            kw["rowgroups"] = {l: (n, g) for l, n in rg.items()}
        frame = kw.pop("frame")
        if isinstance(frame, tuple):
            frame = s3.mixed_frames(*frame)
        p = Path(work) / f"{pack}-{order}-{cname}.pw"
        t = time.perf_counter()
        head, size = s3.write_v3(p, secs, frame, **kw)
        res[cname] = dict(size=size, head_written=head, build_s=time.perf_counter() - t, **measure_file(p))
    res["sections"] = len(secs)
    return pack, order, res


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = Path(self.translate_path(self.path))
        rng = self.headers.get("Range")
        size = path.stat().st_size
        with path.open("rb") as fh:
            if rng:
                a, b = rng.split("=")[1].split("-")
                a, b = int(a), min(int(b), size - 1)
                fh.seek(a)
                body = fh.read(b - a + 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            else:
                body = fh.read()
                self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def http_check(work):
    """A lookup over HTTP Range against a local static server gives the same winners as the
    local file; returns wall times."""
    import functools

    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(RangeHandler, directory=str(work))
    )
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    out = {}
    for pack, name in [("world", "mumbai"), ("ind", "mumbai"), ("usa", "nyc")]:
        f = f"{pack}-hilbert-rg1024-delta.pw"
        t = time.perf_counter()
        src = s3.Source(url=f"http://127.0.0.1:{srv.server_port}/{f}")
        r = s3.V3(src)
        t_open = time.perf_counter() - t
        win = lookup(r, *POINTS[name])
        t_all = time.perf_counter() - t
        loc = lookup(s3.V3(s3.Source(Path(work) / f)), *POINTS[name])
        out[f"{pack}/{name}"] = dict(
            open_ms=t_open * 1000,
            open_plus_lookup_ms=t_all * 1000,
            requests=src.requests,
            bytes=src.bytes,
            same=win == loc,
        )
    srv.shutdown()
    return out


def schema2_reference(packs_dir):
    """Winners from the schema-2 reader (placewise.packs), by id, and its open time."""
    from placewise.packs import open_pack

    out = {}
    for pack in PACKS:
        t = time.perf_counter()
        p = open_pack(Path(packs_dir) / f"{pack}-{VERSION}")
        out[pack] = {"open_ms": (time.perf_counter() - t) * 1000, "winners": {}}
        for name in PACK_POINTS[pack]:
            lat, lon = POINTS[name]
            w = {}
            for layer in p:
                if layer.kind == "polygon":
                    i = int(np.asarray(layer.query(np.array([lat]), np.array([lon])))[0])
                    if i >= 0:
                        w[layer.name] = layer.value("id", i)
                else:
                    i, _ = layer.nearest(lat, lon)
                    w[layer.name] = layer.value("id", int(i))
            out[pack]["winners"][name] = w
    return out


def ids_of(path, winners):
    r = s3.V3(s3.Source(path))
    out = {}
    for layer, row in winners.items():
        sec = f"{layer}/col/id"
        if sec not in r.sections:
            out[layer] = None  # derived id: not resolved in the spike
            continue
        (code,) = r.elems([(sec, row, row + 1)])
        n = r.sections[f"{layer}/strings.bin"]["raw_len"]
        (b,) = r.elems([(f"{layer}/strings.bin", int(code[0]), min(int(code[0]) + 256, n))])
        out[layer] = b.split(b"\0")[0].decode()
    return out


def main():
    packs_dir, work = sys.argv[1], Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    jobs = [(p, o, packs_dir, str(work)) for p in PACKS for o in ORDERS]
    results = {}
    with ProcessPoolExecutor(len(jobs)) as ex:
        for pack, order, res in ex.map(build, jobs):
            results.setdefault(pack, {})[order] = res
            print(f"done {pack} {order}", file=sys.stderr)
            (work / "build-results.json").write_text(json.dumps(results, default=float))
    for pack in PACKS:
        results[pack]["xz_archive"] = XZ_ARCHIVE[pack]
    results["http"] = http_check(work)
    ref = schema2_reference(packs_dir)
    agree = {}
    for pack in PACKS:
        for order in ORDERS:
            for name in PACK_POINTS[pack]:
                cfg = "rg1024-delta" if order == "hilbert" else "m16-64-delta"
                p = work / f"{pack}-{order}-{cfg}.pw"
                got = ids_of(p, results[pack][order][cfg]["lookups"][name]["winners"])
                exp = ref[pack]["winners"][name]
                diff = {
                    k: (got.get(k), exp.get(k))
                    for k in exp
                    if got.get(k) is not None and got.get(k) != exp.get(k)
                }
                agree[f"{pack}/{order}/{name}"] = diff or "same"
    results["schema2_open_ms"] = {p: ref[p]["open_ms"] for p in PACKS}
    results["agreement"] = agree
    json.dump(results, sys.stdout, indent=1, default=float)


if __name__ == "__main__":
    main()
