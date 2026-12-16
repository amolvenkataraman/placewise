"""Looking after installed packs: re-verifying them, pruning old versions and removing packs
(placewise-store does each under the data directory's lock)."""

import os

from ..errors import PackNotInstalled
from ..paths import check_name


class MaintenanceMixin:
    """Store methods that check and delete installed packs. Needs `installed` and `_packs`."""

    def verify(self, name=None) -> list[str]:
        """Re-hash installed packs (all, or every version of `name`); one line per problem found."""
        if name is not None:
            check_name(name)
            if name not in self.installed():
                raise PackNotInstalled(name)
        return self._packs().verify(name)

    def published_sha256(self, name, version) -> str | None:
        """The SHA-256 of the file the release published for installed pack `name` `version`, as
        its index, SHA256SUMS and build-manifest.json list it: the `.pw` itself when kept
        compressed, the hash recorded in it at install when inflated. None for a schema-1 or -2
        directory, whose archive isn't kept."""
        return self._packs().published_sha256(name, version)

    def size_on_disk(self, name, version) -> int:
        """Bytes the installed pack's files take (their sizes, not the archive's)."""
        path = self.layout.pack(name, version)
        if path.is_file():  # schema 3: one .pw
            return path.stat().st_size
        total = 0
        for root, _, files in os.walk(path):
            for file in files:
                try:
                    total += os.lstat(os.path.join(root, file)).st_size
                except OSError:
                    continue
        return total

    def prune(self, keep=1) -> list[tuple[str, str]]:
        """Delete all but the newest `keep` versions of each pack, never the pinned or current one."""
        return self._packs().prune(keep, self.settings.pin)

    def remove(self, name, version=None) -> list[str]:
        """Delete one installed version of a pack, or every version. Returns the versions removed."""
        return self._packs().remove(name, version)
