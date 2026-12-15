"""sources.lock.json: every raw input of the packs, with the SHA-256 of the bytes accepted.

It lives in placewise-data (beside `datasets/`, or wherever $PACKBUILD_LOCKFILE points) and changes
only by a reviewed commit. One entry per input:

    {"source": "naturalearth", "download": "countries",
     "file": "countries/ne_10m_admin_0_countries.zip", "kind": "file",
     "url": "<the registry download URL>", "sha256": "...", "size": 4801304,
     "retrieved": "2026-12-15", "licence": "LicenseRef-public-domain", "archived": true}

`kind` is "file" (one HTTP GET) or "pages" (a folder of ArcGIS service pages, whose `fetch` holds
the recipe to ask for them again); `archived` false means no copy was taken (`note` says why), and
then `sha256`, `size` and `retrieved` are null. The archive copy of an entry is
`<archive>/<source>/<retrieved>/<file>` (packbuild.archive).
"""

import json
import os
from pathlib import Path

from . import datasets

ENV_LOCKFILE = "PACKBUILD_LOCKFILE"
NAME = "sources.lock.json"
SCHEMA = 1
FIELDS = ("source", "download", "file", "kind", "url", "sha256", "size", "retrieved", "licence", "archived")


def default_path():
    """$PACKBUILD_LOCKFILE, else sources.lock.json beside the datasets folder (placewise-data)."""
    env = os.environ.get(ENV_LOCKFILE)
    return Path(env).expanduser() if env else datasets.root().parent / NAME


def load(path=None):
    """[entry, ...] of a lockfile; [] when there is none."""
    path = Path(path) if path is not None else default_path()
    if not path.exists():
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != SCHEMA:
        raise ValueError(f"{path}: schema {doc.get('schema')!r}, expected {SCHEMA}")
    entries = doc.get("inputs", [])
    for i, e in enumerate(entries):
        if missing := [f for f in FIELDS if f not in e]:
            raise ValueError(f"{path}: input {i} lacks {', '.join(missing)}")
    return entries


def dump(entries, path):
    """Write the lockfile: inputs sorted by source and file, stable key order."""
    rows = sorted(entries, key=lambda e: (e["source"], e["file"]))
    doc = {"schema": SCHEMA, "inputs": [_ordered(e) for e in rows]}
    Path(path).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _ordered(entry):
    keys = [*FIELDS, *sorted(k for k in entry if k not in FIELDS)]
    return {k: entry[k] for k in keys if k in entry}


def pinned(source, file, path=None):
    """The retrieval date the lockfile accepts for an archived input, or None (no lockfile, or no
    entry)."""
    for e in load(path):
        if e["source"] == source and e["file"] == file and e["archived"]:
            return e["retrieved"]
    return None
