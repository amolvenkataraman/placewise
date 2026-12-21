"""Schema-3 packs with their prebuilt indexes (docs/pack-format.md, "Prebuilt indexes"): the k-d
trees of point layers and the border trees of polygon layers, and with `per_feature` every
feature's own border tree and point-in-polygon bands, computed from a pack's own points and
vertices by the reader's code (placewise._core.add_prebuilt) and stored raw; every other section
keeps its bytes, so the answers are the same. Published packs leave the per-feature indexes out
(UC2's install budget); the store adds them when it inflates a pack."""

import json
from pathlib import Path

from .convert import convert


def with_prebuilt(src, out_path, *, level=19, threads=1, compress=True, dictionaries=True, per_feature=False):
    """Write the schema-3 pack `src` again into `out_path` (a new file) with its prebuilt indexes
    (`per_feature`: the per-feature ones too). Returns the writer's report (a dict)."""
    from placewise import _core

    report = _core.add_prebuilt(
        str(src),
        str(out_path),
        level=level,
        compress=compress,
        dictionaries=dictionaries,
        threads=threads,
        per_feature=per_feature,
    )
    return json.loads(report)


def convert_prebuilt(src_dir, out_path, *, level=19, threads=1, compress=True, dictionaries=True, **options):
    """convert() (worldviews=, names=, retired=: `options`), then with_prebuilt, through an inflated
    first copy beside `out_path` that is removed after. Returns the writer's report (a dict)."""
    first = Path(out_path).with_name(Path(out_path).name + ".noindex")
    try:
        common = {"level": level, "threads": threads, "dictionaries": dictionaries}
        convert(src_dir, first, compress=False, **common, **options)
        return with_prebuilt(first, out_path, compress=compress, **common)
    finally:
        first.unlink(missing_ok=True)
