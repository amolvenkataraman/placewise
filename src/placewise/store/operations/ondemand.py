"""Packs on demand: which packs a batch of points or a search needs, and, in auto mode, fetching
them (once, under a lock, with a log line naming the pack and its size). Manual and locked modes
never download here: manual says once which pack would help, locked plans only from the cached
index and never touches the network.

The caller works out the countries (alpha-2) its points are in; the store only knows what each
pack covers (placewise.store.coverage), never what is inside a pack. Which packs that makes is
placewise-store's choice (crates/placewise-store, ondemand.rs): the pack resolver's over an
index-v3.json (regional packs, names packs by language, one data release), the packs the caller
reads by name over an index.json. A choice is kept until the packs on disk or the index change, so
asking again costs a look at the packs folder's time.
"""

import logging
import time
from pathlib import Path

from placewise.constants import store as const

from .. import net
from ..coverage import Coverage
from ..errors import StoreError
from .index import parse_index

log = logging.getLogger("placewise.store")

# in `_skipped` beside pack names (which they can't be): what was already logged once
_HELD = "(held)"
_UNRESOLVED = "(unresolved)"


class OnDemandMixin:
    """Store methods for auto mode. Needs the index and install methods, `installed`, `settings`,
    `_fetch_lock`, `_skipped`, `_plans` and `_plan_index_cache`.

    The methods that plan also take, for an index-v3.json (an index.json has no use for them):
    `languages`, BCP-47 tags and `local`, whose names packs are wanted too; `region_languages`,
    the operator's (code, tags) pairs (names.regions); `release`, the data release the caller has
    open (default: data.pin, else the installed world pack's)."""

    @property
    def mode(self) -> str:
        """ "auto", "manual" or "locked" (DataSettings.effective_mode)."""
        return self.settings.effective_mode

    def plan(self, countries=(), extra_kinds=(), usable=None, *, everywhere=False, **naming) -> list[str]:
        """The packs not yet installed that would add to answers in `countries`: those of the kinds
        in data.auto_packs (plus `extra_kinds`, a search's own), serving one of the countries or the
        whole world, each after the packs it requires. `everywhere` plans for every country.
        Share-alike (`-sa`) packs are planned only when data.share_alike is set. Planned from the
        cached index unless auto mode may fetch a fresh one; none known means none planned.

        From an index-v3.json: the pack resolver's choice, names packs of `languages` included; []
        when its release isn't the one in use, since packs of two releases aren't used together.
        From an index.json: `usable` limits them to packs the caller reads (share-alike ones
        aside); a schema-3 pack's kind says that instead."""
        names, held = self._planned(countries, extra_kinds, usable, everywhere, **naming)
        return [] if held else list(names)

    def pending(self, usable=None, **naming) -> set:
        """The countries (alpha-2, or "*" for world-wide) served by the packs of the auto kinds
        still missing and not given up on: points outside them can't need a fetch, and when the
        set is empty a caller needn't work out its points' countries at all."""
        index = self._plan_index()
        return {code for n in self._missing(usable, naming) for code in index.coverage[n].covers}

    def wants(self, usable=None, **naming) -> bool:
        """Whether some pack of the auto kinds is missing and not given up on."""
        return bool(self._missing(usable, naming))

    def fetch_for(self, countries=(), extra_kinds=(), usable=None, **naming) -> list:
        """In auto mode, install what `plan` names and return the new packs' paths; a failed
        download is logged once and not retried by this Store. Manual and locked modes return []
        and log once per pack which one would help."""
        names, held = self._left(countries, extra_kinds, usable, **naming)
        if not names:
            return []
        if self.mode != const.MODE_AUTO:
            self._hint_held(held) if held else self._hint(names, countries)
            return []
        with self._fetch_lock:
            self._refresh_index()
            names, held = self._left(countries, extra_kinds, usable, **naming)
            if held:
                self._hint_held(held)
                return []
            return [path for name in names if (path := self._fetch_one(name, countries)) is not None]

    def regional(self, version, known=()) -> list[Path]:
        """The installed schema-3 packs of release `version` a Geocoder answers from, besides
        those it opens by name (`known`): location packs, then the names packs whose targets are
        installed. Share-alike ones only when data.share_alike is set; with data.pin, the pinned
        release's set (Store.pinned)."""
        found = self._packs().regional(
            version, set(known), self.settings.share_alike, self.settings.pin or None
        )
        return [Path(p) for p in found]

    # -- planning ---------------------------------------------------------------------------------

    def _missing(self, usable, naming):
        return self._left((), (), usable, everywhere=True, **naming)[0]

    def _left(self, *args, **kwargs):
        """`_planned` without what was given up on or already hinted at."""
        names, held = self._planned(*args, **kwargs)
        if held and _HELD in self._skipped:
            return [], None
        return [n for n in names if n not in self._skipped], held

    def _planned(self, countries, extra_kinds, usable, everywhere=False, *, languages=(),
                 region_languages=(), release=None):  # fmt: skip
        """(names, held): placewise-store's choice (ondemand::needed); `held` is the release in
        use when the index offers another, and `names` then only says what is missing."""
        index = self._plan_index()
        if index is None:
            return (), None
        release = release or self.settings.pin
        regions = tuple((code, tuple(tags)) for code, tags in region_languages)
        key = (frozenset(countries), frozenset(extra_kinds), None if usable is None else frozenset(usable),
               everywhere, tuple(languages), regions, release)  # fmt: skip
        plans = self._plans_now(index)
        found = plans.get(key)
        if found is None:
            kinds = (set(self.settings.auto_packs) | set(extra_kinds)) - {const.KIND_BASE}
            try:
                names, held = index.core.needed(
                    self.installed(), kinds, set(countries), None if usable is None else set(usable),
                    everywhere, self.settings.share_alike, list(languages),
                    [(code, list(tags)) for code, tags in regions], release,
                )  # fmt: skip
            except StoreError as e:  # an inconsistent index: lookups go on with what's installed
                if _UNRESOLVED not in self._skipped:
                    self._skipped.add(_UNRESOLVED)
                    log.warning("placewise: couldn't plan packs from the index (%s); none are fetched", e)
                names, held = (), None
            pin = self.settings.pin
            if names and not held and pin and index.core.version not in (None, pin):
                # pinned to another release: the base pack open may be the very file this index
                # lists, but the other packs of the pinned release aren't this one's
                held = pin
            found = plans[key] = (tuple(names), held)
        return found

    def _plans_now(self, index):
        """The choices made so far for `index`, these settings and the packs now on disk, by
        arguments; a new dict when any of them changed. Every install and removal renames or
        deletes in the packs folder, so its modification time tells; one too recent to tell the
        next change apart isn't relied on."""
        try:
            stamp = self.layout.packs.stat().st_mtime_ns
        except OSError:
            stamp = None  # nothing installed yet
        seen = self._plans
        if seen and seen[0] is index and seen[1] is self.settings and seen[2] == stamp and len(seen[3]) < 256:
            return seen[3]
        plans = {}
        settled = stamp is not None and time.time_ns() - stamp > const.PACKS_SETTLED_S * 1e9
        self._plans = (index, self.settings, stamp, plans) if settled else None
        return plans

    def _refresh_index(self):
        """Before downloading: the archives a fresh index names, since the cache may be stale.
        When none can be had, or only the older index.json of a release that has an index-v3.json
        (one failed request mustn't mix two releases), the index planned from stays."""
        planned = self._plan_index()
        try:
            self.fetch_index()
        except StoreError as e:
            log.warning("placewise: couldn't refresh the pack index (%s); using the cached one", e)
            self._index = planned
        else:
            if planned.core.version is not None and self._index.core.version is None:
                self._index = planned
                self._write_cache(planned)
        self._plan_index_cache = self._index

    # -- helpers ----------------------------------------------------------------------------------

    def _fetch_one(self, name, countries):
        index = self._get_index()
        info, cov = index.packs[name], index.coverage.get(name, Coverage(const.KIND_OTHER))
        log.warning(
            'placewise: downloading %s %s (%s)%s; data.mode = "manual" or "locked" stops automatic downloads',
            name,
            info.version,
            _sizes(info.size_bytes, cov.installed_bytes),
            _for(cov, countries),
        )
        try:
            return self.install(name)
        except StoreError as e:
            self._skipped.add(name)
            log.warning("placewise: couldn't install %s (%s); answers go on without it", name, e)
            return None

    def _hint(self, names, countries):
        index = self._plan_index()
        for name in names:
            self._skipped.add(name)
            info, cov = index.packs[name], index.coverage[name]
            log.warning(
                "placewise: the %s pack would add detail%s (%s); data mode is %s, so it isn't "
                "downloaded: placewise data install %s",
                name,
                _for(cov, countries),
                _sizes(info.size_bytes, cov.installed_bytes),
                self.mode,
                name,
            )

    def _hint_held(self, release):
        self._skipped.add(_HELD)
        offered = self._plan_index().core.version
        pinned = " (data.pin)" if self.settings.pin else ""
        log.warning(
            "placewise: the pack index offers release %s, but the packs in use are %s%s; packs of two "
            "releases aren't used together, so none is downloaded: placewise data update",
            offered,
            release,
            pinned,
        )

    def _plan_index(self):
        """The index to plan from: the one already loaded, else the cached copy (fresh enough in
        auto mode, any age otherwise, and of the release index_url names: another's says nothing of
        it), else in auto mode a fetched one; None when none can be had."""
        if self._index is not None:
            return self._index
        if self._plan_index_cache is not None:
            return self._plan_index_cache or None
        index = self._read_cache(fresh_only=self.mode == const.MODE_AUTO)
        if index is None and self.mode == const.MODE_AUTO:
            try:
                self.fetch_index()
                index = self._index
            except StoreError as e:
                log.warning(
                    "placewise: couldn't fetch the pack index (%s); no packs are fetched automatically", e
                )
                index = self._read_cache(fresh_only=False)
        self._plan_index_cache = index if index is not None else False
        return index

    def _read_cache(self, fresh_only):
        path = self.layout.index
        try:
            if fresh_only and time.time() - path.stat().st_mtime > const.INDEX_PLAN_MAX_AGE_S:
                return None
            index = parse_index(path.read_bytes(), path.as_uri())
        except (OSError, StoreError):
            return None
        return index if self.mode == const.MODE_LOCKED or self._is_ours(index) else None

    def _is_ours(self, index):
        """Whether a cached index was fetched from where this store would: index_url or a mirror
        (True when it doesn't say)."""
        source = index.core.fetched_from
        return source is None or any(
            net.index_read_through(source, u) for u in (self.index_url, *self.mirrors)
        )


def human_size(n):
    """1234567 -> "1.2 MB" (decimal units, as download sizes are usually given)."""
    if n < 1000:
        return f"{n} B"
    for unit in ("KB", "MB", "GB"):
        n /= 1000
        if n < 1000 or unit == "GB":
            return f"{n:.1f} {unit}"
    return None  # unreachable


def _sizes(archive_bytes, installed_bytes):
    text = f"{human_size(archive_bytes)} download"
    return text + (f", {human_size(installed_bytes)} on disk" if installed_bytes else "")


def _for(cov, countries):
    if cov.worldwide:
        return ""
    served = sorted(set(cov.covers) & set(countries))
    return f" for points in {', '.join(served)}" if served else ""
