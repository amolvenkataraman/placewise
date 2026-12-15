"""An inter-process lock on the data directory: placewise-store's (crates/placewise-store, lock.rs),
built on creating a file that mustn't exist yet, so it works on every OS and filesystem without
fcntl or msvcrt. A lock file untouched for LOCK_STALE_S belongs to a process that died and is taken
over; on Windows a lock file still being deleted counts as held (#30)."""

from placewise import _core
from placewise.constants import store as const


def lock_timings():
    """(wait, stale, poll, heartbeat) in seconds, read when a lock is made (tests shorten them)."""
    return (const.LOCK_WAIT_S, const.LOCK_STALE_S, const.LOCK_POLL_S, const.LOCK_HEARTBEAT_S)


class DirLock:
    """Context manager. While held, call `touch()` during long work so others don't think it's stale
    (installs touch it themselves as data arrives)."""

    def __init__(self, path):
        self.path = path
        self._lock = None

    def __enter__(self):
        self._lock = _core.StoreLock(self.path, *lock_timings())
        self._lock.__enter__()
        return self

    def touch(self):
        if self._lock is not None:
            self._lock.touch()

    def __exit__(self, *exc):
        if self._lock is not None:
            self._lock.__exit__(None, None, None)
            self._lock = None
