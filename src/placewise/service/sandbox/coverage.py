"""The coverage report under /coverage/: a data release's `coverage-<version>.json`, read-only.

    GET /coverage/report.json     the report, gzipped when the client accepts it

packbuild.release_coverage makes it and says what it holds: per country how deep the data goes, how
many of its names are in each language, and what is known to be missing; and each source's date. The
page's data views read nothing else. index-v3.json lists the file under `files` with its size and
SHA-256, and it is fetched and checked like a pack (`fetch_report`). Without a report the path answers
404 and the page leaves those views out.
"""

import gzip
import hashlib
import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import urljoin

from placewise.constants.server import ENV_COVERAGE
from placewise.store import net
from placewise.store.errors import StoreError

COVERAGE_PREFIX = "/coverage/"
COVERAGE_REPORT = "/coverage/report.json"
KIND = "placewise-coverage"  # the report's own `kind`
MAX_BYTES = 8 * 1024 * 1024
_NAME = re.compile(r"coverage-(\d{4})\.(\d{1,2})(?:\.(\d+))?\.json")


def _version(path):
    m = _NAME.fullmatch(path.name)
    return tuple(int(g or 0) for g in m.groups()) if m else None


def newest_report(folder):
    """The newest `coverage-<version>.json` directly in `folder`, or None."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    found = [(v, p) for p in folder.iterdir() if p.is_file() and (v := _version(p)) is not None]
    return max(found)[1] if found else None


def default_coverage(packs=(), environ=None):
    """The report to serve when --coverage isn't given: $PLACEWISE_COVERAGE, else the newest one beside
    the `packs` served (a folder holding a whole release); else None."""
    environ = os.environ if environ is None else environ
    if environ.get(ENV_COVERAGE):
        return Path(environ[ENV_COVERAGE])
    for folder in dict.fromkeys(Path(p).parent for p in packs):
        found = newest_report(folder)
        if found is not None:
            return found
    return None


def check_coverage(path):
    """`path` as a Path when it is a compact report; ValueError otherwise."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"no coverage report at {path}")
    try:
        doc = json.loads(path.read_bytes())
    except ValueError as e:
        raise ValueError(f"{path} isn't JSON: {e}") from None
    if not isinstance(doc, dict) or doc.get("kind") != KIND:
        raise ValueError(
            f"{path} isn't a release's coverage report; make one from placewise-data's computed report: "
            "python -m packbuild.release_coverage"
        )
    return path


def listed_report(index):
    """(name, entry) of the report an index-v3.json document lists under `files`, or None."""
    files = index.get("files") if isinstance(index, dict) else None
    for name, entry in (files if isinstance(files, dict) else {}).items():
        if _NAME.fullmatch(name) and isinstance(entry, dict):
            sha256, size = entry.get("sha256"), entry.get("size_bytes")
            if isinstance(sha256, str) and isinstance(size, int) and 0 < size <= MAX_BYTES:
                return name, entry
    return None


def fetch_report(index, source, folder, mirrors=(), offline=False):
    """The report `index` (the document read from the URL `source`) lists, as a file in `folder`: the
    copy already there when it has the index's SHA-256, else fetched from the first of `mirrors`, the
    index's own address and its `mirrors` that sends those bytes. None when the release has none."""
    listed = listed_report(index)
    if listed is None:
        return None
    name, entry = listed
    path = Path(folder) / name

    def right(data):
        return len(data) == entry["size_bytes"] and hashlib.sha256(data).hexdigest() == entry["sha256"]

    if path.is_file() and right(path.read_bytes()):
        return path
    if offline:
        return None
    others = index.get("mirrors")
    bases = [*map(net.mirror_base, mirrors), source, *(others if isinstance(others, list) else ())]
    failures = []
    for base in dict.fromkeys(b for b in bases if isinstance(b, str)):
        try:
            data = net.fetch_bytes(urljoin(base, name), entry["size_bytes"])
        except StoreError as e:
            failures.append(str(e))
            continue
        if right(data):
            part = path.with_suffix(".part")
            part.write_bytes(data)
            os.replace(part, path)
            return path
        failures.append("it isn't the file the index names")
    raise StoreError(f"couldn't fetch {name}: " + "; ".join(failures))


class CoverageReport:
    """The report's bytes, read on first request and kept (with a gzipped copy)."""

    def __init__(self, path):
        self.path = None if path is None else Path(path)
        self._lock = threading.Lock()
        self._body = None
        self._zipped = None

    def use(self, path):
        """Serve the report at `path` from now on."""
        with self._lock:
            self.path, self._body, self._zipped = Path(path), None, None

    def body(self, zipped=False):
        """The report's bytes (gzipped when asked), or None without a readable report."""
        if self.path is None:
            return None
        with self._lock:
            if self._body is None:
                try:
                    self._body = self.path.read_bytes()
                except OSError:
                    return None
                self._zipped = gzip.compress(self._body, 6, mtime=0)
            return self._zipped if zipped else self._body
