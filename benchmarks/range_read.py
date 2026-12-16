"""Range reads of a schema-3 pack over HTTP: requests and bytes per lookup, cold and warm, against
a local static server that honours Range, every answer checked against the mapped file.

    python benchmarks/range_read.py --pack world-2026.11.1.pw [--points 300] [--json out.json]

A lookup is what a reverse geocode reads: the country and the admin1 polygon containing a point
and the nearest city. Cold: a fresh reader per lookup (opening it included: the header, directory
and manifest in one request of `head_bytes`). Warm: one reader for every lookup, its frame cache
(32 MiB) kept. Each run is done twice: without prefetching, and with the index sections fetched
in one request at open (`prefetch_index`, here up to 1 MiB of them; the default threshold is
512 KB).
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import threading
import urllib.request
from pathlib import Path

import numpy as np

SEED = 2026
POLYGONS = ("countries", "admin1")
POINTS = "cities"


class _Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = Path(self.translate_path(self.path))
        size = path.stat().st_size
        spec = self.headers.get("Range", "")
        start, _, end = spec.removeprefix("bytes=").partition("-")
        start, end = int(start or 0), min(int(end or size - 1), size - 1)
        with path.open("rb") as fh:
            fh.seek(start)
            body = fh.read(end - start + 1)
        self.send_response(206 if spec else 200)
        if spec:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(directory):
    httpd = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Handler, directory=str(directory))
    )
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def fetcher(url):
    def fetch(offset, length):
        req = urllib.request.Request(url, headers={"Range": f"bytes={offset}-{offset + length - 1}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()

    return fetch


def lookup(pack, lat, lon):
    return (
        *(pack.first_match(layer, lat, lon) for layer in POLYGONS),
        tuple(pack.nearest_points(POINTS, lat, lon, 1)),
    )


def points(path, n):
    from placewise.packs import open_pack

    cities = open_pack(path).layers[POINTS]
    rng = np.random.default_rng(SEED)
    rows = rng.integers(0, cities.count, n)
    jitter = rng.normal(0, 0.03, (2, n))
    return [(float(cities.point(int(r))[0] + a), float(cities.point(int(r))[1] + b))
            for r, a, b in zip(rows, *jitter, strict=True)]  # fmt: skip


def run(path, n, prefetch):
    from placewise import _core

    path = Path(path)
    local = _core.Pack(str(path))
    size, head = path.stat().st_size, local.head_bytes
    pts = points(path, n)
    expected = [lookup(local, *p) for p in pts]
    httpd = serve(path.parent)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/{path.name}"
    try:
        cold = []
        for p, want in zip(pts, expected, strict=True):
            remote = _core.Pack.remote(fetcher(url), size, head_bytes=head)
            if prefetch:
                remote.prefetch_index(prefetch)
            assert lookup(remote, *p) == want, p
            req, got, *_ = remote.read_stats()
            cold.append((req, got))
        remote = _core.Pack.remote(fetcher(url), size, head_bytes=head)
        if prefetch:
            remote.prefetch_index(prefetch)
        opened = remote.read_stats()[:2]
        warm, before = [], opened
        for p, want in zip(pts, expected, strict=True):
            assert lookup(remote, *p) == want, p
            now = remote.read_stats()[:2]
            warm.append((now[0] - before[0], now[1] - before[1]))
            before = now
    finally:
        httpd.shutdown()
        httpd.server_close()

    def summary(rows):
        req, got = np.array(rows).T
        return {
            "requests_mean": float(req.mean()), "requests_p95": float(np.percentile(req, 95)),
            "bytes_mean": float(got.mean()), "bytes_p95": float(np.percentile(got, 95)),
        }  # fmt: skip

    return {
        "pack": path.name, "size_bytes": size, "head_bytes": head, "index_bytes": local.index_bytes,
        "lookups": n, "prefetch_index_limit": prefetch, "all_match_local": True,
        "cold_per_lookup": summary(cold), "open": {"requests": opened[0], "bytes": opened[1]},
        "warm_per_lookup": summary(warm[1:]), "warm_total": {"requests": before[0], "bytes": before[1]},
    }  # fmt: skip


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pack", required=True, help="a schema-3 .pw file")
    parser.add_argument("--points", type=int, default=300)
    parser.add_argument("--json", help="also write the report here")
    args = parser.parse_args(argv)
    report = [run(args.pack, args.points, prefetch) for prefetch in (0, 1 << 20)]
    text = json.dumps(report, indent=2)
    print(text)
    if args.json:
        Path(args.json).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
