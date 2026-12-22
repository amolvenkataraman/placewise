"""Where the Sandbox's packs come from. Two kinds answer the page the same way:

- `LocalLibrary`: the packs of `--packs` or `--data-dir`, all there from the start. No cache, no
  consent and no network.
- `CacheLibrary`: the configured release's packs, fetched into the cache folder (cache.py) as the
  page asks. Nothing is fetched, the index included, until the user agrees (`start`).

One thread fetches, one pack at a time: the base packs first, then what the page last asked for, in
its order, then what it asked to have ahead (packs the map is likely to want next, marked
`"ahead": true` until they are ready). Every pack is checked against the index's SHA-256 before it
is served: a download by the store, a pack from an earlier run here, which is fetched again when it
isn't the same.
"""

import dataclasses
import hashlib
import json
import threading

from placewise.constants import server as const
from placewise.constants import store as store_const
from placewise.packs import open_pack
from placewise.service.server.validation import ApiError
from placewise.store import Store
from placewise.store.errors import StoreError
from placewise.store.operations.index import parse_index
from placewise.store.resolve.share_alike import is_share_alike, pack_is_share_alike, refusal

from .coverage import fetch_report

READY, ABSENT, QUEUED, CHECKING, FETCHING, FAILED = (
    "ready", "absent", "queued", "checking", "fetching", "failed",
)  # fmt: skip
REFUSED = "refused"  # a share-alike pack, without data.share_alike
_RELEASE_FILE = "release.json"  # the index as last read, for a run without network


def _catalog_entry(entry, name, size, layers):
    """What the page chooses packs by: what it covers (None: not said), what it needs, what it holds."""
    kind = entry.get("kind") or store_const.KIND_OTHER
    names = kind == store_const.KIND_NAMES  # covers nearly every country, and isn't chosen by it
    return {
        "kind": kind,
        "covers": [] if names else entry.get("covers"),
        "requires": list(entry.get("requires") or ()),
        "size": size,
        "layers": list(layers),
        "sources": list(entry.get("sources") or ()),
        "targets": sorted(set((entry.get("targets") or {}).values())),
        "languages": sorted(entry.get("languages") or ()) if names else [],
        "share_alike": is_share_alike(name, entry),
    }


def _folder_size(path):
    """What a schema-2 pack, a folder, takes: its files' bytes."""
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


class LocalLibrary:
    """Packs on this machine, served as they are."""

    mode = "local"

    def __init__(self, packs, paths=()):
        self._catalog = {}
        self._states = {}
        for path in paths:
            pack = open_pack(path)
            size = path.stat().st_size if path.is_file() else _folder_size(path)
            entry = _catalog_entry(pack.manifest, pack.name, size, pack.layers)
            entry["share_alike"] = pack_is_share_alike(pack)
            self._catalog.setdefault(pack.name, entry)
            self._states[pack.name] = {"state": READY if pack.name in packs else REFUSED}

    def state(self):
        return {"mode": self.mode, "started": True, "release": None, "error": None, "packs": self._states}

    def catalog(self):
        return self._catalog

    def start(self):
        """Nothing to agree to."""

    def want(self, names, retry=False, ahead=()):
        """Everything there is is ready already."""

    def forget(self, names):
        """Packs on this machine are the user's own: never deleted."""
        raise ApiError(409, "not_cached", "these packs are on this machine, not in the Sandbox's cache")

    def close(self):
        pass


class _ClosingError(Exception):
    pass


class CacheLibrary:
    """The configured release's packs, kept in `folder`. `packs`: the mounts (mounts.Packs) each
    becomes part of when it is ready; `report`: the CoverageReport that serves the release's own, or
    None when another is served."""

    mode = "cache"

    def __init__(self, folder, settings, packs, *, index_url=None, report=None):
        self.folder = folder
        self.packs = packs
        # as published, so a pack's file has the index's SHA-256; and only what the page asks for
        settings = dataclasses.replace(settings, storage=store_const.STORAGE_COMPRESSED, storage_packs=())
        mode = store_const.MODE_LOCKED if settings.locked else store_const.MODE_MANUAL
        self.settings = dataclasses.replace(settings, mode=mode, pin=None, data_dir=None)
        self.store = Store(folder, self.settings, index_url=index_url)
        self._report = report
        self._cond = threading.Condition()
        self._started = False
        self._closing = False
        self._release = None  # the index-v3.json document, once read
        self._catalog = {}
        self._error = None
        self._note = None
        self._states = {}  # name -> {"state", "size", "done", "error"}; a name not here is absent
        self._queue = []
        self._ahead = set()  # queued only because the page asked to have them ahead
        self._thread = None
        self._last = self._read_last()

    # -- what the page reads ----------------------------------------------------------------------

    def state(self):
        with self._cond:
            return {
                "mode": self.mode,
                "started": self._started,
                "offline": self.settings.locked,
                "cache": str(self.folder),
                "release": _version(self._release) if self._release else None,
                "start": self._start_packs(),
                "error": self._error,
                "note": self._note,
                "packs": {n: {"state": REFUSED} for n in self._catalog if self._refused(n)}
                | {n: dict(s) for n, s in self._states.items()},
            }

    def catalog(self):
        return self._catalog

    def _start_packs(self):
        """The packs the Sandbox starts with: their sizes, from the index last read (else about what
        they have been), and whether a copy is here already."""
        index = self._release or (self._last[0] if self._last else None)
        known = _entries(index) if index else {}
        out = []
        for name, about in const.SANDBOX_BASE_PACKS.items():
            entry = known.get(name)
            if index and entry is None:
                continue
            version = (entry or {}).get("version") or _version(index or {})
            here = bool(version) and self.store.layout.pack_file(name, version).is_file()
            size = entry["size_bytes"] if entry else about
            out.append({"name": name, "size": size, "exact": entry is not None, "cached": here})
        return out

    # -- what the page asks -----------------------------------------------------------------------

    def start(self):
        """The user agreed: read the index and fetch the base packs (again, after a failure)."""
        with self._cond:
            self._started = True
            self._error = None
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="sandbox-packs", daemon=True)
                self._thread.start()
            self._cond.notify_all()

    def want(self, names, retry=False, ahead=()):
        """Fetch `names` (and what they require) after the base packs, in this order, then `ahead`,
        in place of what was asked for before and hasn't begun. `retry`: the ones that failed too."""
        with self._cond:
            if not self._started:
                raise ApiError(403, "consent_required", "nothing is fetched before the user starts it")
            if self._release is None:
                raise ApiError(409, "not_ready", "the release's index hasn't been read yet")
            for name in (*names, *ahead):
                if name not in self._catalog:
                    raise ApiError(400, "bad_request", f"the release has no pack named {name[:80]!r}")
                if self._refused(name):
                    raise ApiError(403, "share_alike", refusal(name))
            queue = []
            for name in (*self._base(), *names):
                self._add_with_required(name, queue)
            now = len(queue)
            for name in ahead:
                self._add_with_required(name, queue)
            self._ahead = set(queue[now:])
            states = (None, QUEUED, FAILED) if retry else (None, QUEUED)
            waiting = [n for n in queue if self._states.get(n, {}).get("state") in states]
            for name in self._queue:
                if name not in waiting:
                    self._states.pop(name, None)
            self._queue = waiting
            for name in waiting:
                size = self._catalog[name]["size"]
                self._states[name] = self._marked(name, {"state": QUEUED, "size": size})
            self._cond.notify_all()

    def forget(self, names):
        """Delete `names` from the cache and stop serving them, so the next time the page asks they
        are downloaded again (a cold start, to measure). The base packs stay; a pack being fetched
        now finishes first."""
        with self._cond:
            if self._release is None:
                raise ApiError(409, "not_ready", "the release's index hasn't been read yet")
            for name in names:
                if name not in self._catalog:
                    raise ApiError(400, "bad_request", f"the release has no pack named {name[:80]!r}")
                if name in self._base():
                    raise ApiError(400, "bad_request", f"{name} is a base pack: the map is drawn from it")
            for name in names:
                if self._states.get(name, {}).get("state") in (CHECKING, FETCHING):
                    continue
                if name in self._queue:
                    self._queue.remove(name)
                self.packs.remove(name)
                for version in self.store.installed().get(name, ()):
                    self.store.remove(name, version)
                self._states.pop(name, None)

    def close(self):
        with self._cond:
            self._closing = True
            self._cond.notify_all()
            thread = self._thread
        if thread is not None:
            thread.join(const.SHUTDOWN_GRACE_S)

    def _marked(self, name, state):
        """`state`, marked as fetched ahead when that is why `name` is fetched."""
        return state | {"ahead": True} if name in self._ahead else state

    def _refused(self, name):
        return self._catalog[name]["share_alike"] and not self.settings.share_alike

    def _base(self):
        return [n for n in const.SANDBOX_BASE_PACKS if n in self._catalog]

    def _add_with_required(self, name, queue, seen=()):
        if name in queue or name in seen or name not in self._catalog:
            return
        for other in self._catalog[name]["requires"]:
            self._add_with_required(other, queue, (*seen, name))
        queue.append(name)

    # -- the fetching thread ----------------------------------------------------------------------

    def _run(self):
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._closing or self._queue or self._must_open())
                if self._closing:
                    return
                name = None if self._release is None else self._queue.pop(0)
                if name is not None:
                    size = self._catalog[name]["size"]
                    self._states[name] = self._marked(name, {"state": CHECKING, "size": size})
            try:
                self._open_release() if name is None else self._get(name)
            except _ClosingError:
                return
            except Exception as e:  # shown in the page, which offers to try again
                with self._cond:
                    if name is None:
                        self._error = _one_line(e)
                    else:
                        self._states[name] = {"state": FAILED, "error": _one_line(e)}

    def _must_open(self):
        return self._release is None and self._error is None

    def _open_release(self):
        """Read the index, drop other releases' packs and queue the base packs."""
        doc, source, note = self._read_release()
        catalog = {
            n: _catalog_entry(e, n, e.get("size_bytes"), e.get("layers") or ())
            for n, e in _entries(doc).items()
        }
        wanted = self.store.available()
        for name, versions in self.store.installed().items():
            for version in versions:
                if name not in wanted or wanted[name].version != version:
                    self.store.remove(name, version)
        with self._cond:
            self._release, self._catalog, self._note = doc, catalog, note
            self.want(())  # in the same step: what the page asks for next must not be dropped by it
        if self._report is not None:
            try:
                path = fetch_report(doc, source, self.folder, self.store.mirrors, self.settings.locked)
            except (StoreError, OSError) as e:
                with self._cond:
                    self._note = _one_line(e)
            else:
                if path is not None:
                    self._report.use(path)

    def _read_release(self):
        """(document, the URL it came from, a note): from the configured address, else, offline or
        when that fails, as last read."""
        if not self.settings.locked:
            try:
                self.store.fetch_index()
            except StoreError as e:
                if self._last is None:
                    raise
                note = f"the release's index couldn't be read again, so this is the last one: {_one_line(e)}"
            else:
                index = self.store._index
                doc = json.loads(index.data)
                (self.folder / _RELEASE_FILE).write_text(json.dumps({"source": index.source, "index": doc}))
                return doc, index.source, None
        elif self._last is None:
            raise StoreError("offline, and no release was fetched before; start without --offline once")
        else:
            note = None
        doc, source = self._last
        self.store._index = parse_index(json.dumps(doc).encode(), source)
        return doc, source, note

    def _read_last(self):
        """The (document, source) of the index as last read, or None."""
        try:
            kept = json.loads((self.folder / _RELEASE_FILE).read_bytes())
            parse_index(json.dumps(kept["index"]).encode(), kept["source"])
            return kept["index"], kept["source"]
        except (OSError, ValueError, KeyError, TypeError, StoreError):
            return None

    def _get(self, name):
        """Make `name` ready: the copy in the cache when it is the index's, else a download."""
        info = self.store.available()[name]
        here = info.version in self.store.installed().get(name, ())
        if here and not self._is_the_index_s(name, info):
            self.store.remove(name, info.version)
        if info.version not in self.store.installed().get(name, ()):
            self._states[name] = self._marked(name, {"state": FETCHING, "size": info.size_bytes, "done": 0})
            self.store.install(name, progress=lambda done, _total: self._progress(name, done))
        self.packs.add(self.store.layout.pack(name, info.version))
        with self._cond:
            self._states[name] = {"state": READY, "size": info.size_bytes}

    def _progress(self, name, done):
        if self._closing:  # stopping: the store takes back what it was writing, and its lock
            raise _ClosingError
        self._states[name]["done"] = done

    def _is_the_index_s(self, name, info):
        file = self.store.layout.pack_file(name, info.version)
        if not file.is_file():  # a schema-2 pack: a folder, whose files its manifest hashes
            return self.store._packs().is_build(self.store._index.core, name) and not self.store.verify(name)
        if file.is_symlink() or file.stat().st_size != info.size_bytes:
            return False
        digest = hashlib.sha256()
        with file.open("rb", buffering=0) as f:
            while chunk := f.read(const.SANDBOX_FILE_CHUNK):
                if self._closing:
                    raise _ClosingError
                digest.update(chunk)
        return digest.hexdigest() == info.sha256


def _entries(doc):
    """The packs of an index document (index-v3.json or index.json), by name."""
    return doc.get("packs") or {}


def _version(doc):
    """A release's version: index-v3.json's, else (index.json) its world pack's."""
    return doc.get("version") or next((e["version"] for e in _entries(doc).values() if "version" in e), None)


def _one_line(error):
    return " ".join(str(error).split()) or type(error).__name__
