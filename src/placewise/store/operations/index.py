"""The published pack index: fetching it from the index URL or a mirror, parsing it and caching it
in the data directory for offline use. Parsing and validation are placewise-store's
(crates/placewise-store, index.rs); fetching is urllib's (net.py)."""

import dataclasses
import json
from dataclasses import dataclass, field

from placewise import _core
from placewise.constants import store as const
from placewise.model import PackInfo

from .. import net
from ..coverage import Coverage
from ..errors import DownloadError, OfflineError, StoreError


@dataclass(frozen=True)
class _Index:
    packs: dict = field(default_factory=dict)  # name -> PackInfo
    urls: dict = field(default_factory=dict)  # name -> absolute archive URL
    source: str = ""  # where the index came from
    coverage: dict = field(default_factory=dict)  # name -> Coverage
    data: bytes = b""  # the document as published (empty when read from the cache)
    core: object = None  # the parsed index (placewise._core.StoreIndex) installs and plans from


class IndexMixin:
    """Store methods for the index. Needs `settings`, `layout`, `index_url`, `mirrors` and
    `_index`."""

    def fetch_index(self) -> dict[str, PackInfo]:
        """Download the index from index_url, then each of `mirrors` in turn, and cache it. At
        each: an address that isn't one release's (a base, a releases.json) reads releases.json
        and takes the index of the newest release whose schema this store reads; without one
        (data up to 2026.12.1), or at one release's address, index-v3.json (schema-3 packs) when
        the release has one, else index.json. Offline, the cache is the only source."""
        if self.settings.locked:
            self._index = self._cached_index()
            return dict(self._index.packs)
        failures, tried = [], set()
        for location in dict.fromkeys((self.index_url, *self.mirrors)):
            for url in _index_urls(location, failures):
                if url in tried:
                    continue
                tried.add(url)
                try:
                    index = parse_index(net.fetch_bytes(url, const.INDEX_MAX_BYTES), url)
                except StoreError as e:
                    failures.append(f"{url}: {e}")
                    continue
                self._write_cache(index)
                self._index = index
                return dict(index.packs)
        message = "couldn't fetch the pack index from any of: " + "; ".join(failures)
        if self.index_url == const.DEFAULT_INDEX_URL:
            message += (
                ". To use another release (a mirror or a local build), set data.index_url in"
                " placewise.toml, PLACEWISE_INDEX_URL, or --index-url; to add copies of it,"
                " data.mirrors, PLACEWISE_DATA_MIRRORS or --mirror"
            )
        raise DownloadError(message)

    def available(self) -> dict[str, PackInfo]:
        """The packs the index offers, by name."""
        return dict(self._get_index().packs)

    def resolve(self, preferences=None):
        """The packs `preferences` (placewise.store.resolve.Preferences) need from the index's
        release, in install order, against what's installed (placewise.store.resolve.Resolution,
        #21). A locked store may not replace packs, so a set mixing versions is refused there.
        Needs an index-v3.json release."""
        from ..resolve.preferences import Preferences
        from ..resolve.resolve import from_json

        prefs = preferences or Preferences.make(share_alike=self.settings.share_alike)
        index = self._get_index()

        def version(name, versions):  # the one the index lists, which may be an earlier release's
            info = index.packs.get(name)
            listed = info.version if info else index.core.version
            return listed if listed in versions else versions[-1]

        installed = {n: version(n, vs) for n, vs in self.installed().items() if vs}
        out = index.core.resolve(json.dumps(prefs.to_json()), json.dumps(installed), not self.settings.locked)
        return from_json(json.loads(out))

    def coverage(self) -> dict:
        """What each pack the index offers covers (placewise.store.coverage.Coverage), by name."""
        return dict(self._get_index().coverage)

    def _get_index(self):
        if self._index is None:
            self.fetch_index()
        return self._index

    def _cached_index(self):
        path = self.layout.index
        if not path.is_file():
            raise OfflineError(
                f"data mode is locked (offline) and there's no cached pack index at {path}; "
                "fetch it once while online (placewise data list)"
            )
        try:
            return read_index(path)
        except StoreError as e:
            raise StoreError(f"cached index {path} is damaged ({e}); fetch it again while online") from None

    def _write_cache(self, index):
        # the cached copy carries absolute URLs, so it means the same thing wherever it's read from;
        # an index-v3 release's set is kept beside it for a pin of that release (Store.pinned)
        self._packs().cache_index(index.core)


def _index_urls(location, failures):
    """Where to read the index for the address `location`, in order (docs/pack-format.md,
    "releases.json"). A releases.json that can't be fetched falls back to the index beside the
    address; one that is malformed, or lists no release of a schema this store reads, is that
    address's failure, appended to `failures`."""
    releases = net.releases_location(location)
    if releases is None:
        return net.index_locations(location)
    try:
        data = net.fetch_bytes(releases, const.INDEX_MAX_BYTES)
    except DownloadError as e:  # none published there: data up to 2026.12.1
        failures.append(f"{releases}: {e}")
        return net.index_locations(location)
    try:
        newest = _core.Releases.parse(data).newest_index(net.releases_base(releases))
    except StoreError as e:
        failures.append(f"{releases}: {e}")
        return []
    if newest is None:
        failures.append(f"{releases}: no release of a schema this placewise reads")
        return []
    return [newest[2]]


def parse_index(data, source):
    """An _Index from index.json bytes; relative URLs resolve against `source`."""
    return dataclasses.replace(_from_core(_core.StoreIndex.parse(data, source)), data=data)


def read_index(path):
    """The _Index cached at `path` (read by placewise-store: on Windows its open file doesn't stop
    another thread replacing the cache)."""
    return _from_core(_core.StoreIndex.read(path, path.as_uri()))


def _from_core(core):
    packs, urls, coverage = {}, {}, {}
    for name, version, schema, sha256, size, sources, url, cov in core.entries():
        kind, covers, requires, installed = cov
        packs[name] = PackInfo(
            name=name, version=version, schema=schema, sha256=sha256, size_bytes=size, sources=tuple(sources)
        )
        urls[name] = url
        coverage[name] = Coverage(kind, tuple(covers), tuple(requires), installed)
    return _Index(packs, urls, core.source, coverage, core=core)
