"""Installing packs: download, verify, unpack and move into place atomically (docs/pack-format-schema2.md,
"Distribution"; placewise-store does it, fetching through net.open_stream), plus ensure-on-first-use
and updates from the index."""

import contextlib
from pathlib import Path

from .. import net
from ..errors import DownloadError, OfflineError, PackNotInstalled, StoreError
from ..paths import check_name, check_version, version_key
from ..resolve.share_alike import is_share_alike, refusal


class InstallMixin:
    """Store methods that put packs on disk. Needs the index methods, `installed`, `current`,
    `pinned` and `_packs`."""

    def ensure(self, name, *, progress=None) -> Path:
        """The current version, installing it first if needed (and allowed): what lookups call."""
        try:
            return self.current(name)
        except PackNotInstalled as e:
            if self.settings.locked:
                raise PackNotInstalled(
                    name, e.version, pinned=bool(self.settings.pin), offline=True
                ) from None
        version = None
        if self.settings.pin:
            with contextlib.suppress(StoreError):  # install says why it can't
                self._get_index()  # cached: the pinned release's says which version it holds
            version = self.pinned(name)
        return self.install(name, version, progress=progress)

    def install(self, name, version=None, *, progress=None, _requiring=()) -> Path:
        """Install `name` (the index's version, or `version`, which must be the one the index offers),
        after any pack it requires (index.json `requires`) that isn't installed yet. A version that's
        already installed and verifies is left alone, unless the index names another build of it (by
        its SHA-256: a release rebuilt under the same version), which replaces it. `progress(done,
        total)` is called with byte counts during the download.

        placewise-store does the work: under the data directory's lock it streams the archive from
        the first of `mirrors` (the caller's, then data.mirrors), the index's URL and the index's
        mirrors that sends the bytes the index names (a copy that fails or sends other bytes is
        passed over), unpacks it safely, checks every file and renames the directory into place. A
        schema-3 pack (index-v3.json) is one file, hashed whole and kept compressed or inflated as
        data.storage and data.storage_packs say. A share-alike (`-sa`) pack is refused unless
        data.share_alike is set (docs/share-alike.md)."""
        check_name(name)
        if is_share_alike(name) and not self.settings.share_alike:
            raise StoreError(refusal(name))
        if version is not None:
            check_version(version)
        try:
            index = self._get_index()
        except (DownloadError, OfflineError):
            if version is not None and self._intact(name, version):
                return self.layout.pack(name, version)  # no index says it's another build
            raise
        mirrors = [net.mirror_base(m) for m in self.mirrors]
        try:
            path = self._packs().install(
                index.core,
                name,
                version,
                _fetch,
                not self.settings.locked,
                mirrors,
                progress,
                self.settings.storage,
                self.settings.storage_overrides(),
            )
        except OfflineError as e:
            raise OfflineError(_locked(str(e))) from None
        return Path(path)

    def update(self, names=None, *, progress=None) -> list[tuple[str, str | None, str]]:
        """Install newer versions from the index for `names` (default: every installed pack), and the
        index's build of a version it was rebuilt under (`old` and `new` are then the same). Never
        deletes an older version; a pack held by DataSettings.pin is left alone. Returns (name, old,
        new) per change."""
        if self.settings.locked:
            raise OfflineError(_locked("updating needs the network"))
        index = self.fetch_index()
        installed = self.installed()
        changes = []
        for name in names or list(installed):
            check_name(name)
            have = installed.get(name, [])
            if self.settings.pin and self.pinned(name) in have:
                continue
            if is_share_alike(name) and not self.settings.share_alike and not names:
                continue  # opted out since it was installed: left as it is, never updated
            info = index.get(name)
            if info is None:
                if names:
                    raise StoreError(f"the index has no pack named {name!r}")
                continue  # retired from the index; what's installed keeps working
            old = have[-1] if have else None
            if old and version_key(info.version) < version_key(old):
                continue
            if old == info.version and self._packs().is_build(self._index.core, name):
                continue
            self.install(name, info.version, progress=progress)
            changes.append((name, old, info.version))
        return changes

    def _intact(self, name, version):
        return self._packs().intact(name, version)


def _fetch(url, expected_size, expected_sha256):
    """The store's fetcher: urllib (net.open_stream), looked up per call."""
    return net.open_stream(url, expected_size, expected_sha256)


def _locked(what):
    return (
        f"data mode is locked (offline), so {what}; to allow downloads, run "
        "`placewise data mode manual` (and drop --offline or data.offline if set)"
    )
