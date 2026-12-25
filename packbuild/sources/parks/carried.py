"""Parks carried over from a pack placewise already published, for an upstream that is down.

`eur-parks` of data 2026.11.1 was built from the EEA file the registry names, which its server has not
served since (placewise-data#13). The release asset is a locked input like any other: only the bytes
sources.lock.json accepts are read, and every file in it is checked against its pack.json.

The rows are the published ones, with garbled names repaired (packbuild.garbled). Two things the pack
doesn't hold: a site's country (`covers` comes from its pack.json) and which names are Wikidata's (a
layer that credits Wikidata goes on crediting it).
"""

import tarfile
import tempfile
from pathlib import Path

from placewise.packs import open_pack

from ... import lockfile
from ...garbled import repair
from .. import url
from ._common import LAYER_NAMES, ParkRow
from .eea import SOURCE

DOWNLOAD = "published_pack"  # the registry's download of the release asset


def read(asset, name):
    """(ParkRows, `covers`) of the release asset at `asset` (`<name>-<version>.tar.xz`), the pack `name`."""
    asset = lockfile.verify(Path(asset), url(SOURCE, DOWNLOAD), SOURCE)
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(asset) as tar:
            tar.extractall(folder, filter="data")
        (path,) = Path(folder).iterdir()
        pack = open_pack(path, verify=True)
        if pack.name != name:
            raise ValueError(f"{asset}: the pack is {pack.name}, not {name}")
        rows = [r for layer in LAYER_NAMES.values() if layer in pack for r in _rows(pack[layer])]
        return rows, list(pack.manifest["covers"])


def _rows(layer):
    """The layer's features as ParkRows, in their order; the area is measured again."""
    source, *names = layer.sources
    out = []
    for i in range(len(layer)):
        row = layer.row(i)
        out.append(
            ParkRow(
                park=row["park"],
                name=repair(row["name"]),
                tier=int(row["tier"]),
                designation=row["designation"],
                feature=layer.feature(i),
                source=source,
                aliases=tuple(repair(row["aliases"]).split("|")) if row["aliases"] else (),
                code=row["code"] or "",
                name_source=names[0] if names else "",
            )
        )
    return out
