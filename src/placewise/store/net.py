"""Fetching URLs with the standard library: size limits, a generic User-Agent, and only the schemes
the store expects (https, http, file)."""

import functools
import re
import urllib.parse

import placewise
from placewise.constants import store as const

from .errors import DownloadError

_VERSION_DIR = re.compile(const.PACK_VERSION_PATTERN)  # a release's directory: `<base>/<version>/`

# urllib.request (with http.client and email) costs ~20 ms to import and only downloads need it, so
# lookups that read installed packs never load it


@functools.cache
def _opener():
    import urllib.request

    class _SafeRedirects(urllib.request.HTTPRedirectHandler):
        # urllib would follow a redirect to ftp://; a server should only ever bounce us to another web URL
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if urllib.parse.urlsplit(newurl).scheme not in ("http", "https"):
                raise DownloadError(f"{req.full_url} redirected to a non-web URL {newurl}")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    return urllib.request.build_opener(_SafeRedirects)


def check_scheme(url):
    scheme = urllib.parse.urlsplit(url).scheme.lower()
    if scheme not in const.URL_SCHEMES:
        raise DownloadError(f"unsupported URL scheme {scheme!r} in {url}; use {', '.join(const.URL_SCHEMES)}")


def _open(url):
    import urllib.error
    import urllib.request

    check_scheme(url)
    request = urllib.request.Request(
        url, headers={"User-Agent": const.USER_AGENT.format(version=placewise.__version__)}
    )
    try:
        return _opener().open(request, timeout=const.HTTP_TIMEOUT_S)
    except urllib.error.HTTPError as e:
        raise DownloadError(f"HTTP {e.code} {e.reason}") from None
    except urllib.error.URLError as e:
        raise DownloadError(str(e.reason)) from None
    except (OSError, ValueError) as e:  # timeouts, resets, malformed URLs
        raise DownloadError(str(e) or type(e).__name__) from None


def _check_length(response, limit):
    length = response.headers.get("Content-Length")
    if length and length.isdigit() and int(length) > limit:
        raise DownloadError(f"{response.geturl()} is {length} bytes, larger than the {limit}-byte limit")


def fetch_bytes(url, limit):
    """The whole body, refusing anything over `limit` bytes."""
    with _open(url) as response:
        _check_length(response, limit)
        try:
            data = response.read(limit + 1)
        except OSError as e:
            raise DownloadError(str(e) or type(e).__name__) from None
    if len(data) > limit:
        raise DownloadError(f"{url} is larger than the {limit}-byte limit")
    return data


def open_stream(url, expected_size, expected_sha256=None):
    """The fetcher the store installs with (placewise-store's Fetcher, #8): `url` opened for reading,
    its response refused up front if it announces more than `expected_size` plus a little slack. The
    store reads it, stops past that limit, and checks the size and SHA-256; a failure here makes it
    try the next mirror."""
    response = _open(url)
    try:
        _check_length(response, expected_size + const.DOWNLOAD_SLACK_BYTES)
    except BaseException:
        response.close()
        raise
    return response


def releases_location(url):
    """Where the releases.json for the address `url` is (docs/pack-format.md, "releases.json"),
    None for an address naming one release: an index file, or a release's directory
    (`…/2026.12.1/`). A URL naming releases.json is kept; any other directory (a mirror's base,
    GitHub's `releases/latest/download/`) gets releases.json appended."""
    url = as_url(url)
    path = urllib.parse.urlsplit(url).path
    if path.endswith("/" + const.RELEASES_FILENAME):
        return url
    if path.endswith(".json") or _VERSION_DIR.fullmatch(path.rstrip("/").rpartition("/")[2]):
        return None
    return url.rstrip("/") + "/" + const.RELEASES_FILENAME


def releases_base(releases_url):
    """The base a releases.json's index paths are under: the directory holding it (its parent, for
    a copy in a release's directory). On GitHub that is `releases/download/`, each release's tag a
    directory there: `releases/latest/download/` serves only the latest release's files."""
    base = urllib.parse.urljoin(as_url(releases_url), ".")
    if base.endswith(const.GITHUB_LATEST_DIR):
        return base.removesuffix(const.GITHUB_LATEST_DIR) + const.GITHUB_RELEASES_DIR
    head, _, last = base.rstrip("/").rpartition("/")
    return head + "/" if _VERSION_DIR.fullmatch(last) else base


def index_read_through(source, url):
    """Whether an index read from `source` is one the address `url` leads to: one of its
    index_locations, or a file in a release's directory under the base of its releases.json."""
    if source in index_locations(url):
        return True
    releases = releases_location(url)
    if releases is None:
        return False
    base = releases_base(releases)
    version, _, file = source.removeprefix(base).partition("/") if source.startswith(base) else ("", "", "")
    return bool(_VERSION_DIR.fullmatch(version)) and bool(file) and "/" not in file


def index_locations(url):
    """Where to look for the index at `url` without releases.json, in order: index-v3.json beside
    it (schema-3 packs), then the index itself. A release with no index-v3.json falls through to
    index.json."""
    first = index_location(url)
    if urllib.parse.urlsplit(first).path.endswith("/" + const.INDEX_FILENAME):
        return [urllib.parse.urljoin(first, const.INDEX_V3_FILENAME), first]
    return [first]


def as_url(location):
    """A mirror or index location as a URL: a URL is kept; a local path (absolute, relative to the
    working directory, `~/...`, or a Windows drive path) becomes a file:// URL, so a plain directory
    holding a copy of a release is a mirror."""
    location = str(location)
    if len(urllib.parse.urlsplit(location).scheme) > 1:  # one letter is a Windows drive (C:)
        return location
    import os.path
    from pathlib import Path

    url = Path(os.path.abspath(os.path.expanduser(location))).as_uri()
    return url + "/" if location.endswith(("/", "\\")) and not url.endswith("/") else url


def index_location(url):
    """A mirror or index URL naming a directory gets index.json appended, as does one naming the
    releases.json in it; one naming another file is kept."""
    url = as_url(url)
    path = urllib.parse.urlsplit(url).path
    if path.endswith("/" + const.RELEASES_FILENAME):
        return urllib.parse.urljoin(url, const.INDEX_FILENAME)
    if path.endswith(".json"):
        return url
    return url.rstrip("/") + "/" + const.INDEX_FILENAME


def mirror_base(url):
    """The directory a mirror's index sits in (a mirror given as a directory or as its index.json):
    the base its packs' relative URLs resolve against."""
    return urllib.parse.urljoin(index_location(url), ".")
