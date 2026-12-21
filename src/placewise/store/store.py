"""The pack store: reads the published index, installs packs into the data directory and looks after
them. The install procedure follows docs/pack-format-schema2.md, "Distribution": a pack is either fully in
place and verified, or not there at all.

`Store` composes its operations (operations/): the index (index.py), installing (install.py),
maintenance (maintenance.py) and packs on demand (ondemand.py); this module holds what they share:
settings, the on-disk layout, what's installed and the lock. The work on disk is placewise-store's
(crates/placewise-store, through placewise._core.PackStore); settings, modes, the network (urllib,
net.py) and the messages stay here.
"""

import os
import threading
from pathlib import Path

from placewise import _core
from placewise.constants import store as const
from placewise.model import DataSettings

from .errors import PackNotInstalled
from .lock import DirLock, lock_timings
from .operations.index import IndexMixin
from .operations.install import InstallMixin
from .operations.maintenance import MaintenanceMixin
from .operations.ondemand import OnDemandMixin
from .paths import Layout, check_name, resolve_data_dir


class Store(IndexMixin, InstallMixin, MaintenanceMixin, OnDemandMixin):
    """Packs on disk under `<data_dir>/packs/<name>-<version>/`, fed from an index of releases.

    settings: DataSettings; default: the user's, from placewise.toml and the environment.
    data_dir: overrides DataSettings.data_dir, $PLACEWISE_DATA_DIR and the platform default.
    index_url: overrides DataSettings.index_url, $PLACEWISE_INDEX_URL and the published default.
    mirrors: copies of the release (base URLs, file:// URLs or local directories) to try before
    DataSettings.mirrors ($PLACEWISE_DATA_MIRRORS); see `mirrors` for the order.
    """

    def __init__(self, data_dir=None, settings: DataSettings | None = None, index_url=None, mirrors=()):
        if settings is None:
            from placewise.config import load_settings  # placewise.config needs the store's constants

            settings = load_settings().data
        self.settings = settings
        self.layout = Layout(resolve_data_dir(data_dir, self.settings))
        self.index_url = (
            index_url
            or self.settings.index_url
            or os.environ.get(const.ENV_INDEX_URL)
            or const.DEFAULT_INDEX_URL
        )
        self._caller_mirrors = tuple(mirrors or ())
        self._index = None
        self._plan_index_cache = None  # the index auto mode plans from (False: none to be had)
        self._fetch_lock = threading.Lock()  # one on-demand fetch at a time in this process
        self._plans = None  # auto mode's last choices, and what they hold for (operations/ondemand.py)
        self._skipped = set()  # packs on-demand fetching gave up on, or already hinted at

    @property
    def data_dir(self) -> Path:
        return self.layout.root

    @property
    def mirrors(self) -> tuple[str, ...]:
        """The copies of the release a person or caller chose, in the order tried: those passed to
        Store, then DataSettings.mirrors (placewise.toml data.mirrors or $PLACEWISE_DATA_MIRRORS).

        For a pack, these come first, then the index's own URL, then the index's `mirrors`
        (#18): a mirror someone configured is usually closer or unthrottled, and trying a slow or
        blocked primary first would cost every pack a failed request. The index itself is read
        from index_url first and these only when it fails, since the index says which release is
        current and anchors every hash. Integrity never depends on the host: every download is
        checked against the index's size and SHA-256, and a copy that fails is passed over."""
        return tuple(dict.fromkeys((*self._caller_mirrors, *self.settings.mirrors)))

    def __repr__(self):
        return f"Store({str(self.data_dir)!r}, index_url={self.index_url!r})"

    # -- what's installed -------------------------------------------------------------------------

    def installed(self) -> dict[str, list[str]]:
        """Installed versions per pack, oldest first."""
        return self._packs().installed()

    def current(self, name) -> Path:
        """The installed version to read: the one DataSettings.pin holds (`pinned`) if it is set,
        else the newest."""
        check_name(name)
        versions = self.installed().get(name, [])
        if self.settings.pin:
            pinned = self.pinned(name)
            if pinned not in versions:
                raise PackNotInstalled(name, pinned, pinned=True)
            return self.layout.pack(name, pinned)
        if not versions:
            raise PackNotInstalled(name)
        return self.layout.pack(name, versions[-1])

    def pinned(self, name) -> str | None:
        """The version of pack `name` DataSettings.pin holds, or None without a pin. The pin names
        a data release; an index-v3 release lists each pack at the release that published it,
        which may be an earlier one, so it is the version that release's index listed when the store
        cached it (kept under `sets/`, so a newer release's index replacing the cache doesn't move a
        pin), else the pin itself (docs/pack-planning.md, "One release")."""
        pin = self.settings.pin
        if not pin:
            return None
        return self._packs().pinned(pin).get(name, pin)

    def _lock(self):
        return DirLock(self.layout.lock)

    def _packs(self):
        """placewise-store over this data directory, with the lock timings configured now."""
        return _core.PackStore(self.layout.root, *lock_timings())
