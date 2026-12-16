"""The coverage report under /coverage/: one placewise-data computed coverage report, read-only.

    GET /coverage/report.json     the report (`coverage/computed/<version>.json` in placewise-data,
                                  packbuild.coverage), gzipped when the client accepts it

The Sandbox draws its coverage choropleth from it: each country's quality grade, as placewise-data's
README map grades it (packbuild.coverage.grade, ported in web/sandbox/src/coverage.ts), or one
population share ("admin1:local") per country and worldview. Without a report the path answers 404
and the page leaves the overlay out.
"""

import gzip
import os
import re
import threading
from pathlib import Path

from placewise.constants.server import ENV_COVERAGE

COVERAGE_PREFIX = "/coverage/"
COVERAGE_REPORT = "/coverage/report.json"
# a data release's report: computed/<CalVer>.json (not admin2-sources.json or osm-sa-study.json)
_RELEASE = re.compile(r"(\d{4})\.(\d{1,2})(?:\.(\d+))?\.json")
# a source checkout's root: this file is <root>/src/placewise/service/sandbox/coverage.py
_CHECKOUT = Path(__file__).resolve().parents[4]


def _version(path):
    m = _RELEASE.fullmatch(path.name)
    return tuple(int(g or 0) for g in m.groups()) if m else None


def newest_report(folder):
    """The newest data release's report in placewise-data's coverage/computed/, or None."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    found = [(v, p) for p in folder.iterdir() if p.is_file() and (v := _version(p)) is not None]
    return max(found)[1] if found else None


def default_coverage(environ=None, checkout=_CHECKOUT):
    """The report to serve when --coverage isn't given: $PLACEWISE_COVERAGE, else the newest
    ../placewise-data/coverage/computed/<version>.json beside a placewise source checkout; else
    None."""
    environ = os.environ if environ is None else environ
    if environ.get(ENV_COVERAGE):
        return Path(environ[ENV_COVERAGE])
    if (checkout / "pyproject.toml").is_file():
        return newest_report(checkout.parent / "placewise-data" / "coverage" / "computed")
    return None


def check_coverage(path):
    """`path` as a Path when it is a file; ValueError otherwise."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"no coverage report at {path}")
    return path


class CoverageReport:
    """The report's bytes, read on first request and kept (with a gzipped copy)."""

    def __init__(self, path):
        self.path = None if path is None else Path(path)
        self._lock = threading.Lock()
        self._body = None
        self._zipped = None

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
