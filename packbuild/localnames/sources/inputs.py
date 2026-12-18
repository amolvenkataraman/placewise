"""The raw inputs of the names prototype: read in place from the archive, and only the bytes
sources.lock.json accepts (packbuild.lockfile.verify), like every build."""

import logging
from pathlib import Path

from ... import archive, lockfile
from ...sources import url

log = logging.getLogger(__name__)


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
    """path(), or None when the input is not archived (a source the build machine cannot reach) or
    not in sources.lock.json (a lookup archived but not yet reviewed into it: a build reads what the
    lockfile lists, whatever else the archive holds)."""
    if not lockfile.lists(url(source, download), source, name=name):
        log.warning("%s.%s%s: archived or not, not in the lockfile; left out", source, download,
                    f" ({name})" if name else "")  # fmt: skip
        return None
    try:
        return path(source, download, name)
    except MissingInputError:
        return None


def wikidata_labels():
    """The Wikidata names of the linked items (wikidata.read_labels): the locked `labels` folder,
    then `labels-more` where it is locked."""
    from . import wikidata

    yield from wikidata.read_labels(path(wikidata.SOURCE, wikidata.DOWNLOAD, wikidata.LABELS))
    more = optional(wikidata.SOURCE, wikidata.DOWNLOAD, wikidata.LABELS_MORE)
    if more is not None:
        yield from wikidata.read_labels(more)
