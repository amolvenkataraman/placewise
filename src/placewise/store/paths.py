"""Where placewise keeps its data, and the layout inside that directory."""

import os
import re
from pathlib import Path

from placewise.constants import store as const
from placewise.constants.lookup import DEFAULT_PACK
from placewise.constants.packs import SHARE_ALIKE_SUFFIX

_NAME = re.compile(const.PACK_NAME_PATTERN)
_VERSION = re.compile(const.PACK_VERSION_PATTERN)
# non-greedy name: "us-nature-2026.11" splits at the last hyphen that starts a version
_PACK_DIR = re.compile(rf"({const.PACK_NAME_PATTERN}?)-({const.PACK_VERSION_PATTERN})")


def resolve_data_dir(explicit=None, settings=None):
    """The data directory: an explicit argument, then DataSettings.data_dir, then $PLACEWISE_DATA_DIR,
    then ~/.placewise on every platform (one place to find, back up or delete everything placewise
    downloads)."""
    for candidate in (explicit, settings.data_dir if settings else None, os.environ.get(const.ENV_DATA_DIR)):
        if candidate:
            return Path(candidate).expanduser()
    return Path.home() / const.DEFAULT_DATA_DIR


def check_name(name):
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"invalid pack name {name!r}: lowercase letters, digits and hyphens only")
    return name


def check_version(version):
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValueError(f"invalid pack version {version!r}: expected YYYY.MM or YYYY.MM.N")
    return version


def version_key(version):
    """Sort key: "2026.10.10" is newer than "2026.10.2", which plain string order gets wrong."""
    return tuple(int(part) for part in version.split("."))


def parse_pack_dir(dirname):
    """("us-nature", "2026.11") for "us-nature-2026.11"; None for anything that isn't a pack directory."""
    match = _PACK_DIR.fullmatch(dirname)
    return (match.group(1), match.group(2)) if match else None


def parse_pack_path(path):
    """(name, version) of a pack on disk: a `<name>-<version>` directory with a pack.json (schemas
    1 and 2) or a `<name>-<version>.pw` file (schema 3); None for anything else."""
    path = Path(path)
    if path.name.endswith(const.PACK_FILE_SUFFIX):
        return parse_pack_dir(path.name[: -len(const.PACK_FILE_SUFFIX)]) if path.is_file() else None
    return parse_pack_dir(path.name) if (path / const.PACK_MANIFEST).is_file() else None


def pack_dirs(paths, share_alike=True):
    """The packs `paths` name: a pack (a directory with a pack.json, or a `.pw` file) is itself; a
    folder of `<name>-<version>` packs gives the newest version of each, in name order (a `.pw`
    file over a directory of the same version), leaving out share-alike (`-sa`) packs unless
    `share_alike` (data.share_alike); the world pack comes first. A path that is neither is a
    ValueError."""
    out = []
    for path in map(Path, paths):
        if (path / const.PACK_MANIFEST).is_file() or (
            path.is_file() and path.name.endswith(const.PACK_FILE_SUFFIX)
        ):
            out.append(path)
            continue
        newest = {}
        for child in (
            sorted(path.iterdir(), key=lambda c: (c.name.endswith(const.PACK_FILE_SUFFIX), c.name))
            if path.is_dir()
            else ()
        ):
            parsed = parse_pack_path(child)
            if parsed and (share_alike or not parsed[0].endswith(SHARE_ALIKE_SUFFIX)):
                name, version = parsed
                if name not in newest or version_key(version) >= version_key(newest[name][0]):
                    newest[name] = (version, child)
        if not newest:
            raise ValueError(f"no packs at {path}: expected a pack directory or a folder of them")
        out += [newest[name][1] for name in sorted(newest)]
    # the world pack first: a Geocoder reads each world layer (cities, admin1 ...) from the first
    # pack that has one, and country packs have layers of those names too
    return sorted(out, key=lambda p: (parse_pack_path(p) or (p.name,))[0] != DEFAULT_PACK)


class Layout:
    """Paths inside a data directory. Pack paths are built only from validated names, so a name can
    never point outside packs/."""

    __slots__ = ("root",)

    def __init__(self, root):
        self.root = Path(root)

    @property
    def packs(self):
        return self.root / const.PACKS_DIR

    @property
    def index(self):
        return self.root / const.INDEX_CACHE

    @property
    def overrides(self):
        return self.root / const.OVERRIDES_FILE

    @property
    def lock(self):
        return self.root / const.LOCK_FILE

    def pack(self, name, version):
        """Where `name` `version` is installed: its `.pw` file (schema 3) when there is one, else
        its directory (which may not exist)."""
        file = self.pack_file(name, version)
        return file if file.is_file() else self.packs / f"{check_name(name)}-{check_version(version)}"

    def pack_file(self, name, version):
        return self.packs / f"{check_name(name)}-{check_version(version)}{const.PACK_FILE_SUFFIX}"

    def __repr__(self):
        return f"Layout({str(self.root)!r})"
