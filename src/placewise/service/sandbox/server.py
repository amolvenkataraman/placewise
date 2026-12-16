"""The Sandbox server: the built web app, the packs' files with HTTP Range, and the /v1 API.

    GET /                        the Sandbox (web/sandbox's Vite build)
    GET /packs/index.json        the served packs: {"packs": [{"name", "version", "url", "layers"}],
                                 "country_names": [...]}, the second the world pack's countries'
                                 names per row as this package's Places have them (ISO short
                                 names), which the wasm engine's labels use
    GET /packs/<name>/<file>     a pack file; `Range: bytes=...` answers 206 with that slice
    GET /decisions/<file>        the decision register, read-only, when one is given (decisions.py)
    GET /interim/geojson/...     countries, admin1 and disputed areas as GeoJSON (interim.py)
    GET /coverage/report.json    placewise-data's coverage report, when one is given (coverage.py)
    /v1/...                      the HTTP JSON API (routes.py), the fallback engine (?engine=http)

The page answers lookups itself with the wasm build of the core (#17, the `placewise` npm
package), reading the pack files one byte range at a time; the /v1 API (the Python engine) is its
fallback, and what `?engine=http` asks.

The server binds loopback addresses only and answers only requests addressed to localhost (the
API's Host check, against DNS rebinding); it serves no directory listings and nothing outside its
mounts.
"""

import contextlib
import email.utils
import ipaddress
import mimetypes
import os
import sys
import time
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from placewise.constants import server as const
from placewise.packs import open_pack
from placewise.service.server.routes import Handler
from placewise.service.server.servers import PlacewiseHTTPServer
from placewise.service.server.validation import ApiError

from .coverage import COVERAGE_REPORT, CoverageReport
from .decisions import DECISIONS_PREFIX, served_name
from .interim import INTERIM_PREFIX, InterimLayers

PACKS_PREFIX = "/packs/"
PACKS_INDEX = "/packs/index.json"
# 'wasm-unsafe-eval': the engine is WebAssembly, compiled in the page (no JavaScript eval).
# MapLibre runs its workers from blob: URLs and draws images from data: and blob: URLs
PAGE_CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; child-src blob:; "
    "img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
    "frame-ancestors 'none'"
)
_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".wasm": "application/wasm",
    ".json": "application/json",
    ".pbf": "application/x-protobuf",
    ".pmtiles": "application/octet-stream",
    ".npy": "application/octet-stream",
}


class SandboxError(ValueError):
    """The Sandbox can't start: a non-loopback address, or no built web app."""


def check_loopback(host):
    """`host` when it is a loopback IP address (127.0.0.0/8, ::1); anything else is refused, names
    included (a name can resolve to any address)."""
    try:
        if ipaddress.ip_address(host.strip("[]")).is_loopback:
            return host.strip("[]")
    except ValueError:
        pass
    raise SandboxError(f"the Sandbox only listens on loopback (127.0.0.1 or ::1), not {host!r}")


def pack_mounts(pack_paths):
    """{"<name>": (Path, version, layers)} for packs: directories (schemas 1 and 2) or `.pw` files
    (schema 3). A later duplicate name is skipped."""
    mounts = {}
    for path in map(Path, pack_paths):
        pack = open_pack(path)
        mounts.setdefault(pack.name, (path, pack.version, list(pack.layers)))
    return mounts


def source_info(ids):
    """{id: {name, url, licence, licence_name, licence_url, family, credit}} for the source ids
    the packs name that the shipped registry knows (placewise.attribution), so the page can show
    each field's licence."""
    from placewise.attribution import load_sources
    from placewise.constants.licences import LICENCES

    out = {}
    registry = load_sources()
    for source_id in sorted(ids):
        s = registry.get(source_id)
        if s is None:
            continue
        lic = LICENCES.get(s.licence)
        out[source_id] = {
            "name": s.name,
            "url": s.url,
            "licence": s.licence,
            "licence_name": lic.name if lic else s.licence,
            "licence_url": lic.url if lic else None,
            "family": lic.family if lic else None,
            "credit": s.credit,
        }
    return out


def _index_entry(name, path, version, layers):
    """A pack's entry in /api/packs: where its files are, and for a `.pw` file what opening it by
    range needs (its size, and head_bytes: the bytes that hold its header, directory and
    manifest)."""
    entry = {"name": name, "version": version, "url": f"{PACKS_PREFIX}{name}/", "layers": layers}
    if path.is_file():
        from placewise._core import Pack as CorePack

        entry.update(file=path.name, size=path.stat().st_size, head_bytes=CorePack(str(path)).head_bytes)
    return entry


def byte_range(header, size):
    """(start, stop) of a `Range: bytes=...` header over a file of `size` bytes; None to serve the
    whole file (no header, another unit, several ranges, or bad syntax: RFC 9110 lets a server
    ignore Range); raises ApiError 416 when the one range is unsatisfiable."""
    if not header:
        return None
    unit, _, spec = header.partition("=")
    if unit.strip().lower() != "bytes" or "," in spec:
        return None
    first, dash, last = spec.strip().partition("-")
    if not dash or not (first or last) or not (first + last).isdigit():
        return None
    if not first:  # the last N bytes
        n = int(last)
        if n == 0 or size == 0:
            raise _unsatisfiable(size)
        return max(0, size - n), size
    start = int(first)
    stop = min(size, int(last) + 1) if last else size
    if last and int(last) < start:
        return None
    if start >= size:
        raise _unsatisfiable(size)
    return start, stop


def _unsatisfiable(size):
    return ApiError(
        416, "range_not_satisfiable", "the range is outside the file", {"Content-Range": f"bytes */{size}"}
    )


class SandboxHandler(Handler):
    """The API under /v1; everything else is a file from one of the server's mounts."""

    def _handle(self):
        path = urlsplit(self.path).path
        if path == const.API_PREFIX or path.startswith(const.API_PREFIX + "/"):
            return super()._handle()
        self._check_host()
        self._check_proxy()
        if self.command not in ("GET", "HEAD"):
            raise ApiError(405, "method_not_allowed", "use GET or HEAD", {"Allow": "GET, HEAD"})
        if path == PACKS_INDEX:
            return self._write_json(
                200,
                {
                    "packs": self.server.pack_index(),
                    "country_names": self.server.country_names(),
                    "sources": self.server.source_info(),
                },
            )
        if path.startswith(INTERIM_PREFIX):
            return self._interim(path[len(INTERIM_PREFIX) :])
        if path == COVERAGE_REPORT:
            return self._coverage()
        found = self.server.resolve(unquote(path))
        if found is None:
            raise ApiError(404, "not_found", "no such file")
        self._send_file(found, cache="no-cache")

    def _interim(self, rest):
        layers = self.server.interim
        if rest == "index.json":
            return self._write_json(200, {"layers": layers.available()})
        gzip = "gzip" in self.headers.get("Accept-Encoding", "")
        name = rest.removesuffix(".json")
        body = (layers.gzipped(name) if gzip else layers.body(name)) if rest.endswith(".json") else None
        if body is None:
            raise ApiError(404, "not_found", "no such layer")
        self._settle_body()
        self.send_response(200)
        self.send_header("Content-Type", "application/geo+json")
        if gzip:  # the countries and admin1 layers are 11 MB as text, about a quarter of it zipped
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self._headers_sent = True
        if self.command != "HEAD":
            self.wfile.write(body)

    def _coverage(self):
        gzip = "gzip" in self.headers.get("Accept-Encoding", "")
        body = self.server.coverage.body(zipped=gzip)
        if body is None:
            raise ApiError(
                404, "not_found", "no coverage report is served (placewise sandbox --coverage FILE)"
            )
        self._settle_body()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        if gzip:  # 1.5 MB of JSON, a tenth of it zipped
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self._headers_sent = True
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_file(self, path, cache):
        with path.open("rb") as f:
            stat = os.fstat(f.fileno())
            size = stat.st_size
            etag = f'"{stat.st_mtime_ns:x}-{size:x}"'
            span = byte_range(self.headers.get("Range"), size)
            if_range = self.headers.get("If-Range")
            if span is not None and if_range is not None and if_range != etag:
                span = None  # the client's copy is stale: send the whole new file
            start, stop = span or (0, size)
            self._settle_body()
            self.send_response(206 if span else 200)
            content_type = _TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0]
            self.send_header("Content-Type", content_type or "application/octet-stream")
            self.send_header("Content-Length", str(stop - start))
            if span:
                self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", etag)
            self.send_header("Last-Modified", email.utils.formatdate(stat.st_mtime, usegmt=True))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if path.suffix == ".html":
                self.send_header("Content-Security-Policy", PAGE_CSP)
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            self._headers_sent = True
            if self.command == "HEAD":
                return
            f.seek(start)
            left = stop - start
            while left > 0:
                chunk = f.read(min(left, const.SANDBOX_FILE_CHUNK))
                if not chunk:  # the file shrank under us; the client sees a short body
                    self.close_connection = True
                    return
                self.wfile.write(chunk)
                left -= len(chunk)


class SandboxServer(PlacewiseHTTPServer):
    """The API server with file mounts: `web` at /, each pack at /packs/<name>/ (a `.pw` pack as
    /packs/<name>/<name>-<version>.pw), the decision
    register (a folder, or None) at /decisions/, a coverage report (a file, or None) at
    /coverage/report.json, interim GeoJSON of the packs' polygon layers at
    /interim/geojson/, and `extra` URL prefixes ("/spike/") mapped to folders."""

    handler_class = SandboxHandler

    def __init__(self, address, *, web, packs, decisions=None, coverage=None, extra=None, **app):
        check_loopback(address[0])
        self.web = Path(web)
        self.packs = dict(packs)
        self.decisions = None if decisions is None else Path(decisions)
        self.coverage = CoverageReport(coverage)
        self.interim = InterimLayers(path for path, _, _ in self.packs.values())
        self.extra = {prefix: Path(folder) for prefix, folder in (extra or {}).items()}
        self._country_names = None
        self._pack_index = None
        self._source_info = None
        super().__init__(address, **app)

    def handle_error(self, request, client_address):
        # a browser closing a tab drops its keep-alive connections mid-read: not worth a traceback
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)

    def pack_index(self):
        if self._pack_index is None:  # a .pw entry opens the file for its head_bytes: once
            self._pack_index = [_index_entry(name, *mount) for name, mount in sorted(self.packs.items())]
            for entry in self._pack_index:  # each layer's sources, for the page's licences
                pack = open_pack(self.packs[entry["name"]][0])
                entry["sources"] = list(pack.sources)
                entry["layer_sources"] = {n: list(getattr(pack[n], "sources", ()) or ()) for n in pack.layers}
        return self._pack_index

    def source_info(self):
        """The registry's entries for every source a served pack names (made once)."""
        if self._source_info is None:
            ids = set()
            for path, _, _ in self.packs.values():
                pack = open_pack(path)
                ids.update(pack.sources)
                for name in pack.layers:
                    ids.update(getattr(pack[name], "sources", ()) or ())
            ids.update(("cldr", "wikidata", "geonames", "naturalearth"))  # names tables' sources
            self._source_info = source_info(ids)
        return self._source_info

    def country_names(self):
        """The world pack's (else world-admin's) countries' names per row, as the Python Places
        have them (made once; [] without either)."""
        if self._country_names is None:
            from placewise.engine._layers import Layers

            world = self.packs.get("world") or self.packs.get("world-admin")
            self._country_names = Layers([open_pack(world[0])]).country_names() if world else []
        return self._country_names

    def resolve(self, url_path):
        """The file a URL path names inside a mount, or None (outside every mount, a directory
        without index.html, a hidden file, or a path that climbs out with .. or a symlink)."""
        if url_path.startswith(PACKS_PREFIX):
            name, _, rest = url_path[len(PACKS_PREFIX) :].partition("/")
            mount = self.packs.get(name)
            if mount and mount[0].is_file():  # a .pw: served under its own name only
                return mount[0].resolve() if rest == mount[0].name else None
            return _inside(mount[0], rest) if mount else None
        if url_path.startswith(DECISIONS_PREFIX):
            name = served_name(url_path[len(DECISIONS_PREFIX) :])
            return _inside(self.decisions, name) if self.decisions and name else None
        for prefix, folder in self.extra.items():
            if url_path.startswith(prefix):
                return _inside(folder, url_path[len(prefix) :])
        found = _inside(self.web, url_path.lstrip("/") or "index.html")
        if found is None and url_path.endswith("/"):
            found = _inside(self.web, url_path.lstrip("/") + "index.html")
        return found


def _inside(root, rel):
    parts = PurePosixPath(rel).parts
    if not parts or any(p in ("..", ".") or p.startswith(".") or "\\" in p or "\0" in p for p in parts):
        return None
    root = root.resolve()
    with contextlib.suppress(OSError, ValueError):
        path = root.joinpath(*parts).resolve()
        if path.is_relative_to(root) and path.is_file():
            return path
    return None


def make_sandbox_server(
    geocoder,
    settings,
    *,
    web,
    packs,
    decisions=None,
    coverage=None,
    host="127.0.0.1",
    port=const.SANDBOX_PORT,
    extra=None,
    clock=None,
):
    """A bound Sandbox server on a loopback address. web: the built Sandbox (a folder holding
    index.html). packs: packs to serve (directories, or schema-3 `.pw` files). decisions:
    placewise-data's decisions/ folder (served read-only), or None. coverage: a placewise-data
    coverage report (served read-only), or None. extra: {"/prefix/": folder}
    more mounts."""
    host = check_loopback(host)
    web = Path(web)
    if not (web / "index.html").is_file():
        raise SandboxError(
            f"the Sandbox isn't built ({web / 'index.html'} is missing): run `pnpm install && "
            "pnpm build` in web/ of a placewise checkout, or pass --web-dir"
        )
    return SandboxServer(
        (host, port),
        web=web,
        packs=pack_mounts(packs),
        decisions=decisions,
        coverage=coverage,
        extra=extra,
        geocoder=geocoder,
        settings=settings,
        keys=None,
        require_keys=False,
        local_only=True,
        check_host=True,
        clock=clock or time.monotonic,
        ip_rate_limit=0,  # one local user clicking around; no per-address limit
        max_body=const.MAX_BODY_BYTES,
        max_connections=const.MAX_CONNECTIONS,
    )
