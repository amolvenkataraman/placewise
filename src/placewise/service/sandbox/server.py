"""The Sandbox server: the built web app, the packs' files with HTTP Range, and the /v1 API.

    GET /                        the Sandbox (web/sandbox's Vite build)
    GET /packs/index.json        the packs ready to read (mounts.py): {"packs": [...],
                                 "country_names": [...], "sources": {...}}
    GET /packs/<name>/<file>     a pack file; `Range: bytes=...` answers 206 with that slice
    GET /sandbox/state           whether fetching has been agreed to, and how far each pack is
    GET /sandbox/catalog         every pack of the release: what it covers, needs and holds; its sources
    POST /sandbox/start          the user agrees to fetching: read the index, get the base packs
    POST /sandbox/packs          {"names": [...], "retry": false, "ahead": [...]}: the packs wanted
                                 next, and those to fetch after them that the map may want soon
    POST /sandbox/forget         {"names": [...]}: delete fetched packs from the cache, to measure a
                                 cold start again (the base packs stay)
    GET /decisions/<file>        the decision register, read-only, when one is given (decisions.py)
    GET /coverage/report.json    the release's coverage report, when there is one (coverage.py)
    /v1/...                      the HTTP JSON API (routes.py), the fallback engine (?engine=http)

The page answers lookups itself with the wasm build of the core (#17, the `placewise` npm
package), reading the pack files one byte range at a time; the /v1 API (the Python engine) is its
fallback, and what `?engine=http` asks.

The server binds loopback addresses only and answers only requests addressed to localhost (the
API's Host check, against DNS rebinding); it serves no directory listings and nothing outside its
mounts. Any site a browser has open can send a POST to localhost, so the three that make the server
act take one only from this page: its own Origin, and a JSON body, which other sites can't send
without a permission this server never gives.
"""

import errno
import ipaddress
import sys
import time
from functools import partial
from pathlib import Path
from urllib.parse import unquote, urlsplit

from placewise.constants import server as const
from placewise.service.server.routes import Handler
from placewise.service.server.servers import PlacewiseHTTPServer
from placewise.service.server.validation import ApiError, bad

from .cache import SandboxError
from .coverage import COVERAGE_REPORT, CoverageReport
from .decisions import DECISIONS_PREFIX, served_name
from .files import FileReplies, inside
from .library import CacheLibrary, LocalLibrary
from .mounts import PACKS_INDEX, PACKS_PREFIX, Packs, ReadyGeocoder, pack_mounts, source_info

STATE, CATALOG = "/sandbox/state", "/sandbox/catalog"
START, WANT, FORGET = "/sandbox/start", "/sandbox/packs", "/sandbox/forget"


def check_loopback(host):
    """`host` when it is a loopback IP address (127.0.0.0/8, ::1); anything else is refused, names
    included (a name can resolve to any address)."""
    try:
        if ipaddress.ip_address(host.strip("[]")).is_loopback:
            return host.strip("[]")
    except ValueError:
        pass
    raise SandboxError(f"the Sandbox only listens on loopback (127.0.0.1 or ::1), not {host!r}")


class SandboxHandler(FileReplies, Handler):
    """The API under /v1; everything else is a file from one of the server's mounts."""

    def _handle(self):
        path = urlsplit(self.path).path
        if path == const.API_PREFIX or path.startswith(const.API_PREFIX + "/"):
            return super()._handle()
        self._check_host()
        self._check_proxy()
        if path in (START, WANT, FORGET):
            return self._act(path)
        if self.command not in ("GET", "HEAD"):
            raise ApiError(405, "method_not_allowed", "use GET or HEAD", {"Allow": "GET, HEAD"})
        if path == STATE:
            return self._write_json(200, self.server.library.state())
        if path == CATALOG:
            packs = self.server.library.catalog()
            sources = source_info(set().union(*(p["sources"] for p in packs.values())))
            return self._write_json(200, {"packs": packs, "sources": sources})
        if path == PACKS_INDEX:
            return self._write_json(200, self.server.packs.index())
        if path == COVERAGE_REPORT:
            return self._coverage()
        found = self.server.resolve(unquote(path))
        if found is None:
            raise ApiError(404, "not_found", "no such file")
        self._send_file(found, cache="no-cache")

    def _act(self, path):
        """The requests that make the server do something, from its own page only."""
        if self.command != "POST":
            raise ApiError(405, "method_not_allowed", "use POST", {"Allow": "POST"})
        self._check_same_origin()
        body = self._read_json()
        library = self.server.library
        if path == START:
            library.start()
        elif path == FORGET:
            library.forget(_names(body))
        else:
            names, retry, ahead = _wanted(body)
            library.want(names, retry, ahead=ahead)
        self._write_json(200, library.state())

    def _check_same_origin(self):
        """Browsers name the page's origin on every POST; one that isn't this server's, or is
        missing, is refused."""
        host = self.headers.get("Host", "").strip().lower()
        origin = self.headers.get("Origin", "").strip().lower()
        if not host or origin != f"http://{host}":
            raise ApiError(403, "forbidden", "only the Sandbox's own page may ask for this")
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            raise ApiError(403, "forbidden", "only the Sandbox's own page may ask for this")

    def _coverage(self):
        gzip = "gzip" in self.headers.get("Accept-Encoding", "")
        body = self.server.coverage.body(zipped=gzip)
        if body is None:
            raise ApiError(404, "not_found", "this release has no coverage report")
        self._send_bytes(body, "application/json", "gzip" if gzip else None)


def _names(body):
    """The names of a POST /sandbox/forget body."""
    names = body.get("names") if isinstance(body, dict) else None
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise bad('send {"names": ["can", ...]}')
    if len(names) > const.SANDBOX_MAX_WANTED:
        raise bad(f"at most {const.SANDBOX_MAX_WANTED} packs at a time")
    return names


def _wanted(body):
    """(names, retry, ahead) of a POST /sandbox/packs body."""
    names = body.get("names") if isinstance(body, dict) else None
    ahead = body.get("ahead", []) if isinstance(body, dict) else None
    for given in (names, ahead):
        if not isinstance(given, list) or not all(isinstance(n, str) for n in given):
            raise bad('send {"names": ["can", ...], "ahead": ["usa", ...]}')
        if len(given) > const.SANDBOX_MAX_WANTED:
            raise bad(f"at most {const.SANDBOX_MAX_WANTED} packs at a time")
    return names, body.get("retry") is True, ahead


class SandboxServer(PlacewiseHTTPServer):
    """The API server with file mounts: `web` at /, each of `packs` (mounts.Packs) at /packs/<name>/
    (a `.pw` pack as /packs/<name>/<name>-<version>.pw), the decision register (a folder, or None) at
    /decisions/ and `coverage` (a CoverageReport) at /coverage/report.json. `library` says where the
    packs come from (library.py)."""

    handler_class = SandboxHandler

    def __init__(self, address, *, web, packs, library, coverage, decisions=None, **app):
        check_loopback(address[0])
        self.web = Path(web)
        self.packs = packs
        self.library = None
        self.decisions = None if decisions is None else Path(decisions)
        self.coverage = coverage
        super().__init__(address, **app)
        self.library = library

    def server_close(self):
        super().server_close()
        if self.library is not None:  # None: the port was taken, and the next try takes the library
            self.library.close()

    def handle_error(self, request, client_address):
        # a browser closing a tab drops its keep-alive connections mid-read: not worth a traceback
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)

    def resolve(self, url_path):
        """The file a URL path names inside a mount, or None (outside every mount, a directory
        without index.html, a hidden file, or a path that climbs out with .. or a symlink)."""
        if url_path.startswith(PACKS_PREFIX):
            name, _, rest = url_path[len(PACKS_PREFIX) :].partition("/")
            return self.packs.file(name, rest)
        if url_path.startswith(DECISIONS_PREFIX):
            name = served_name(url_path[len(DECISIONS_PREFIX) :])
            return inside(self.decisions, name) if self.decisions and name else None
        found = inside(self.web, url_path.lstrip("/") or "index.html")
        if found is None and url_path.endswith("/"):
            found = inside(self.web, url_path.lstrip("/") + "index.html")
        return found


def check_web(web):
    """The built Sandbox at `web` as a Path; SandboxError when there is none."""
    web = Path(web)
    if not (web / "index.html").is_file():
        raise SandboxError(
            f"the Sandbox isn't built ({web / 'index.html'} is missing): run `pnpm install && "
            "pnpm build` in web/ of a placewise checkout, or pass --web-dir"
        )
    return web


# Windows' WSAEADDRINUSE, and WSAEACCES: a port another server holds exclusively, or a reserved one
_PORT_TAKEN = {errno.EADDRINUSE, 10048, 10013}


def _first_free(host, port, bind):
    """`bind((host, port))`'s server on the first free port from `port` up (0: the system's pick)."""
    last = min(65535, port + const.SANDBOX_PORT_TRIES - 1) if port else 0
    for candidate in range(port, last + 1):
        try:
            return bind((host, candidate))
        except OSError as e:
            if e.errno not in _PORT_TAKEN:
                raise
    raise SandboxError(f"no free port from {port} to {last}; stop what listens there, or pass --port 0")


def make_sandbox_server(
    geocoder,
    settings,
    *,
    web,
    packs=(),
    cache=None,
    decisions=None,
    coverage=None,
    host="127.0.0.1",
    port=const.SANDBOX_PORT,
    clock=None,
):
    """A bound Sandbox server on a loopback address, on `port` or the first free one above it (0: any;
    `server.url` says which). geocoder: the engine behind /v1, or None for one over the packs served.
    web: the built Sandbox (a folder holding index.html). packs: packs to serve (directories, or
    schema-3 `.pw` files). cache: serve the configured release instead, fetched into this folder
    (cache.cache_folder) once the user agrees in the page. decisions: placewise-data's decisions/
    folder (served read-only), or None. coverage: a coverage report (coverage.check_coverage), or None
    for the release's own."""
    host = check_loopback(host)
    web = check_web(web)
    data = getattr(settings, "data", None)
    mounts = Packs(pack_mounts(packs, getattr(data, "share_alike", False)))
    report = CoverageReport(coverage)
    if cache is None:
        library = LocalLibrary(mounts, map(Path, packs))
    else:
        own = report if coverage is None else None
        library = CacheLibrary(cache, data, mounts, index_url=data.index_url, report=own)
    bind = partial(
        SandboxServer,
        web=web,
        packs=mounts,
        library=library,
        decisions=decisions,
        coverage=report,
        geocoder=geocoder or ReadyGeocoder(settings, mounts),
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
    return _first_free(host, port, bind)
