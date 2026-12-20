"""LayerData and write_pack, re-exported so source loaders depend on one place.

packbuild's write_pack is placewise's, plus the record of what the pack was built from: the inputs
this process read, each checked against sources.lock.json (packbuild.lockfile.verify), written
in the output folder as `.inputs/<name>-<version>.json`. packbuild.release reads it to keep packs with
blocked inputs out of releases. A process that builds several packs records every input it read
in each, which errs on the side of blocking.

It also fixes pack.json's `created`, so that a rebuild gives the same bytes (docs/determinism.md,
"Reproducible releases"): `$SOURCE_DATE_EPOCH` (the reproducible-builds convention) when set, else the
first day of the pack's version (2026.12 and 2026.12.1: 2026-12-01T00:00:00Z), never the clock. A
builder that passes `created` keeps its own.
"""

import datetime as dt
import os

from placewise.packs.writer import LayerData
from placewise.packs.writer import write_pack as _write_pack

from . import lockfile

__all__ = ["LayerData", "created_for", "write_pack"]
SOURCE_DATE_EPOCH = "SOURCE_DATE_EPOCH"


def created_for(version):
    """The `created` of a pack at `version`: $SOURCE_DATE_EPOCH, else the version's first day."""
    if epoch := os.environ.get(SOURCE_DATE_EPOCH):
        when = dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc)
    else:
        year, month = (int(part) for part in str(version).split(".")[:2])
        when = dt.datetime(year, month, 1, tzinfo=dt.timezone.utc)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def write_pack(out_dir, name, version, layers, **kwargs):
    """placewise.packs.writer.write_pack, with `created` fixed (created_for) unless given, then the
    pack's inputs record (lockfile.inputs_path); returns the pack's path."""
    if kwargs.get("created") is None:
        kwargs["created"] = created_for(version)
    path = _write_pack(out_dir, name, version, layers, **kwargs)
    lockfile.write_inputs(path)
    return path
