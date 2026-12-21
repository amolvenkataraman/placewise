"""The packs the Sandbox serves under /packs/: where each pack's files are, and what the page needs to
open them (/packs/index.json). ReadyGeocoder is the Python engine over them, behind /v1."""

import threading
from pathlib import Path

from placewise.packs import open_pack
from placewise.service.server.validation import ApiError
from placewise.store.resolve.share_alike import pack_is_share_alike

from .files import inside

PACKS_PREFIX = "/packs/"
PACKS_INDEX = "/packs/index.json"
# sources the names tables name their places from, whatever a pack's own list says
_NAME_SOURCES = ("cldr", "wikidata", "geonames", "naturalearth")


def pack_mounts(pack_paths, share_alike=False):
    """{"<name>": (Path, version, layers)} for packs: directories (schemas 1 and 2) or `.pw` files
    (schema 3). A later duplicate name is skipped, and so is a share-alike (`-sa`) pack unless
    `share_alike` (data.share_alike: the browser's engine would answer from it)."""
    mounts = {}
    for path in map(Path, pack_paths):
        pack = open_pack(path)
        if not share_alike and pack_is_share_alike(pack):
            continue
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


class Packs:
    """The packs served, by name: `(path, version, layers)` each. Packs can be added while the server
    runs (library.py); what the page reads of them is made once per pack."""

    def __init__(self, mounts=()):
        self._mounts = dict(mounts)
        self._entries = {}
        self._country_names = {}
        self._lock = threading.Lock()

    def add(self, path):
        pack = open_pack(Path(path))
        with self._lock:
            self._mounts[pack.name] = (Path(path), pack.version, list(pack.layers))
            self._entries.pop(pack.name, None)
            self._country_names.pop(pack.name, None)

    def remove(self, name):
        """Stops serving `name` (library.py's `forget`); its files are the caller's to delete."""
        with self._lock:
            self._mounts.pop(name, None)
            self._entries.pop(name, None)
            self._country_names.pop(name, None)

    def __contains__(self, name):
        return name in self._mounts

    def __len__(self):
        return len(self._mounts)

    def names(self):
        return sorted(self._mounts)

    def paths(self):
        """The packs' paths, the world pack first: the order the engine reads them in."""
        with self._lock:
            mounts = dict(self._mounts)
        order = sorted(mounts, key=lambda n: (n != "world", n != "world-admin", n))
        return [mounts[n][0] for n in order]

    def index(self):
        """/packs/index.json: each pack's entry, the world pack's countries' names per row as this
        package's Places have them (the wasm engine's labels use them), and the sources."""
        with self._lock:
            for name in self._mounts.keys() - self._entries.keys():
                self._entries[name] = _index_entry(name, *self._mounts[name])
            entries = [self._entries[n] for n in sorted(self._entries)]
            ids = set(_NAME_SOURCES)
            for entry in entries:
                ids.update(entry["sources"], *entry["layer_sources"].values())
            return {"packs": entries, "country_names": self._names(), "sources": source_info(ids)}

    def _names(self):
        """The world pack's (else world-admin's) country names per row; [] without either."""
        world = next((n for n in ("world", "world-admin") if n in self._mounts), None)
        if world is None:
            return []
        if world not in self._country_names:
            from placewise.engine._layers import Layers

            self._country_names[world] = Layers([open_pack(self._mounts[world][0])]).country_names()
        return self._country_names[world]

    def file(self, name, rel):
        """The file `/packs/<name>/<rel>` is, or None. A `.pw` is served under its own name only."""
        mount = self._mounts.get(name)
        if mount and mount[0].is_file():
            return mount[0].resolve() if rel == mount[0].name else None
        return inside(mount[0], rel) if mount else None


def _index_entry(name, path, version, layers):
    """A pack's entry: where its files are, its sources (and each layer's), and for a `.pw` file what
    opening it by range needs (its size, and head_bytes: the bytes that hold its header, directory
    and manifest)."""
    pack = open_pack(path)
    entry = {
        "name": name,
        "version": version,
        "url": f"{PACKS_PREFIX}{name}/",
        "layers": layers,
        "sources": list(pack.sources),
        "layer_sources": {n: list(getattr(pack[n], "sources", ()) or ()) for n in pack.layers},
    }
    if path.is_file():
        from placewise._core import Pack as CorePack

        entry.update(file=path.name, size=path.stat().st_size, head_bytes=CorePack(str(path)).head_bytes)
    return entry


class ReadyGeocoder:
    """A Geocoder over the packs ready now, opened on the first question and again when more are
    ready. It never downloads: without a pack every question is a 503."""

    def __init__(self, settings, packs):
        self.settings = settings
        self._packs = packs
        self._lock = threading.Lock()
        self._paths = None
        self._geocoder = None

    def _current(self):
        from placewise.engine import Geocoder
        from placewise.overrides import load_overrides

        paths = self._packs.paths()
        if not paths:
            raise ApiError(503, "not_ready", "no pack is ready yet; start the Sandbox in its page")
        with self._lock:
            if paths != self._paths:
                rules = load_overrides(settings=self.settings)
                self._geocoder = Geocoder(packs=paths, settings=self.settings, overrides=rules)
                self._paths = paths
            return self._geocoder

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._current(), name)
