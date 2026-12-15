"""Checking pack directories against their pack.json: the files on disk must be exactly the ones it
lists, byte for byte. The check is placewise-store's (crates/placewise-store, verify.rs), the same
one an install runs on an unpacked archive before it moves into place."""

from placewise import _core


def check_pack_dir(root, name, version, expected_from):
    """Problems with the pack directory `root` (empty if it's intact): pack.json must name this pack
    and a supported schema, and the files on disk must be exactly the ones it lists, byte for byte.
    An error reading a listed file is raised (OSError), the first in file order."""
    return _core.check_pack_dir(root, name, version, expected_from)
