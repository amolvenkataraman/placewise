"""LayerData and write_pack, re-exported so source loaders depend on one place.

packbuild's write_pack is placewise's, plus the record of what the pack was built from: the inputs
this process read, each checked against sources.lock.json (packbuild.lockfile.verify), written
beside the pack as `<name>-<version>.inputs.json`. packbuild.release reads it to keep packs with
blocked inputs out of releases. A process that builds several packs records every input it read
in each, which errs on the side of blocking.
"""

from placewise.packs.writer import LayerData
from placewise.packs.writer import write_pack as _write_pack

from . import lockfile

__all__ = ["LayerData", "write_pack"]


def write_pack(out_dir, name, version, layers, **kwargs):
    """placewise.packs.writer.write_pack, then the pack's inputs record beside it; returns the
    pack's path."""
    path = _write_pack(out_dir, name, version, layers, **kwargs)
    lockfile.write_inputs(path)
    return path
