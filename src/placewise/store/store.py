"""The pack store: reads the published index, installs packs into the data directory and looks after
them. The install procedure follows docs/pack-format.md, "Distribution": a pack is either fully in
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

    data_dir: overrides DataSettings.data_dir, $PLACEWISE_DATA_DIR and the platform default.
    index_url: overrides DataSettings.index_url, $PLACEWISE_INDEX_URL and the published default.
    """

    def __init__(self, data_dir=None, settings: DataSettings | None = None, index_url=None):
        self.settings = settings or DataSettings()
        self.layout = Layout(resolve_data_dir(data_dir, self.settings))
        self.index_url = (
            index_url
            or self.settings.index_url
            or os.environ.get(const.ENV_INDEX_URL)
            or const.DEFAULT_INDEX_URL
        )
        self._index = None
        self._plan_index_cache = None  # the index auto mode plans from (False: none to be had)
        self._fetch_lock = threading.Lock()  # one on-demand fetch at a time in this process
        self._skipped = set()  # packs on-demand fetching gave up on, or already hinted at

    @property
    def data_dir(self) -> Path:
        return self.layout.root

    def __repr__(self):
        return f"Store({str(self.data_dir)!r}, index_url={self.index_url!r})"

    # -- what's installed -------------------------------------------------------------------------

    def installed(self) -> dict[str, list[str]]:
        """Installed versions per pack, oldest first."""
        return self._packs().installed()

    def current(self, name) -> Path:
        """The installed version to read: the pinned one if DataSettings.pin is set, else the newest."""
        check_name(name)
        versions = self.installed().get(name, [])
        pin = self.settings.pin
        if pin:
            if pin not in versions:
                raise PackNotInstalled(name, pin, pinned=True)
            return self.layout.pack(name, pin)
        if not versions:
            raise PackNotInstalled(name)
        return self.layout.pack(name, versions[-1])

    def _lock(self):
        return DirLock(self.layout.lock)

    def _packs(self):
        """placewise-store over this data directory, with the lock timings configured now."""
        return _core.PackStore(self.layout.root, *lock_timings())
