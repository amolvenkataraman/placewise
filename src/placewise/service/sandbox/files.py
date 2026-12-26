"""Files over HTTP for the Sandbox: which file a path names inside a folder, single ranges
(`Range: bytes=...` answers 206), and the headers each file goes out with."""

import contextlib
import email.utils
import mimetypes
import os
from pathlib import PurePosixPath

from placewise.constants import server as const
from placewise.service.server.validation import ApiError

# 'wasm-unsafe-eval': the engine is WebAssembly, compiled in the page (no JavaScript eval).
# MapLibre runs its workers from blob: URLs and draws images from data: and blob: URLs. Beyond its own
# server the page may reach only the imagery hosts, and does only once the user turns imagery on.
_IMAGERY = " ".join(f"https://{host}" for host in const.SANDBOX_IMAGERY_HOSTS)


def page_csp(connect=()):
    """The page's Content-Security-Policy; `connect`: origins it may also read from (a public
    Sandbox's packs on another host, placewise.tools.sandbox_site)."""
    extra = "".join(f" {origin}" for origin in connect)
    return (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; child-src blob:; "
        f"img-src 'self' data: blob: {_IMAGERY}; style-src 'self' 'unsafe-inline'; "
        f"connect-src 'self'{extra} {_IMAGERY}; "
        "frame-ancestors 'none'"
    )


PAGE_CSP = page_csp()
_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".wasm": "application/wasm",
    ".json": "application/json",
    ".pbf": "application/x-protobuf",
    ".npy": "application/octet-stream",
}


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


def inside(root, rel):
    """The file `rel` names under `root`, or None: a missing or hidden file, or a path that climbs out
    with .. or a symlink."""
    parts = PurePosixPath(rel).parts
    if not parts or any(p in ("..", ".") or p.startswith(".") or "\\" in p or "\0" in p for p in parts):
        return None
    root = root.resolve()
    with contextlib.suppress(OSError, ValueError):
        path = root.joinpath(*parts).resolve()
        if path.is_relative_to(root) and path.is_file():
            return path
    return None


class FileReplies:
    """Replies whose body is a file or bytes, for a request handler (service/server/http.py)."""

    def _send_bytes(self, body, content_type, encoding=None):
        """`body`, the whole reply, made for this client's Accept-Encoding."""
        self._settle_body()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        if encoding:
            self.send_header("Content-Encoding", encoding)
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
