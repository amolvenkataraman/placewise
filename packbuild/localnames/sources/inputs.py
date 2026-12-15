"""The raw inputs of the names prototype: read in place from the archive, and only the bytes
sources.lock.json accepts (packbuild.lockfile.verify), like every build."""

from pathlib import Path

from ... import archive, lockfile
from ...sources import url


class MissingInputError(LookupError):
    """A registry download with no archived copy (fetch it, or `python -m packbuild.sources add`)."""


def path(source, download, name=None):
    """The archived, locked copy of the registry's `source`/`download` (a page folder named `name`
    for kind "pages")."""
    root = archive.root()
    if root is None:
        raise MissingInputError(f"archive mode is off: set ${archive.ENV_ARCHIVE}")
    link = url(source, download)
    located = archive.locate(link, source, name=name)
    found = archive.find(root, located)
    if found is None:
        raise MissingInputError(f"{source}.{download}: no archived copy in {root} ({link})")
    return lockfile.verify(Path(found), link, source, name=name)


def optional(source, download, name=None):
    """path(), or None when the input is not archived (a source the build machine cannot reach)."""
    try:
        return path(source, download, name)
    except MissingInputError:
        return None
