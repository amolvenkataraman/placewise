"""index-v3.json: the schema-3 packs of a release (docs/pack-format.md, "index-v3.json";
placewise-data#3).

Released clients read `index.json`, which keeps listing schema-2 archives; schema-3 packs are
listed only here, so a client that knows no schema 3 never sees one. Every entry comes from the
`.pw` file itself: its manifest (kind, covers, requires, fallback, layers, sources), its
directory (head_bytes, dir_sha256) and its bytes (sha256, size_bytes, and installed_bytes, the
size of its inflated form, measured by inflating it).
"""

import hashlib
import json
import os
import tempfile
from pathlib import Path

from placewise.constants import packs as consts
from placewise.constants.store import PACK_FILE_SUFFIX

INDEX_V3_JSON = "index-v3.json"
INDEX_V3_SCHEMA = 3
HASH_CHUNK = 1 << 20
# a share-alike (-sa) pack's manifest keys the index republishes (packbuild.osm.sa.ABOUT)
SHARE_ALIKE_KEYS = ("share_alike", "licence", "licence_url", "attribution", "copyright", "notice", "offer")


def entry(path):
    """The index-v3 entry of the `.pw` at `path`, and its manifest."""
    from placewise import _core

    path = Path(path)
    pack = _core.Pack(str(path))
    if pack.schema != 3:
        raise ValueError(f"{path}: schema {pack.schema}, not a schema-3 pack")
    manifest = json.loads(pack.manifest)
    name, version = manifest["name"], manifest["version"]
    if path.name != f"{name}-{version}{PACK_FILE_SUFFIX}":
        raise ValueError(f"{path}: pack {name} {version} must be named {name}-{version}{PACK_FILE_SUFFIX}")
    sha = _sha256(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        # as the store installs it inflated: with the per-feature indexes the pack leaves out
        installed = pack.inflate(str(Path(tmp) / path.name), sha, prebuilt=True)
    out = {
        "url": path.name,
        "sha256": sha,
        "size_bytes": path.stat().st_size,
        "installed_bytes": int(installed),
        "head_bytes": int(pack.head_bytes),
        "dir_sha256": pack.dir_sha256,
        "kind": manifest["kind"],
        "covers": list(manifest.get("covers", [])),
        "layers": {n: int(m["count"]) for n, m in manifest["layers"].items()},
        "languages": dict(manifest.get("languages", {})),
        "worldviews": list(manifest.get("worldviews", [])),
        "requires": list(manifest.get("requires", [])),
        "fallback": list(manifest.get("fallback", [])),
        "sources": list(manifest.get("sources", [])),
    }
    for key in ("bbox", "targets", "caveats"):  # caveats: {source id: text} users must see
        if key in manifest:
            out[key] = manifest[key]
    for key in SHARE_ALIKE_KEYS:  # a -sa pack's licence and notices (ODbL 4.2), for the index's readers
        if key in manifest:
            out[key] = manifest[key]
    return out, manifest


def build(paths, *, budget, assets, mirrors=(), created=None):
    """The index-v3 document listing the `.pw` files at `paths` (one release: one version)."""
    entries, versions = {}, set()
    for path in paths:
        e, manifest = entry(path)
        if manifest["name"] in entries:
            raise ValueError(f"index-v3 lists pack {manifest['name']!r} more than once")
        entries[manifest["name"]] = e
        versions.add(manifest["version"])
    if len(versions) != 1:
        raise ValueError(
            f"a release is one version (lockstep); these packs are at {', '.join(sorted(versions))}"
        )
    for name, e in entries.items():
        if missing := [n for n in (*e["requires"], *e["fallback"]) if n not in entries]:
            raise ValueError(f"pack {name!r} needs pack(s) the release lacks: {', '.join(missing)}")
    if assets > budget:
        raise ValueError(f"{assets} release assets over the budget of {budget}")
    doc = {"schema": INDEX_V3_SCHEMA, "version": versions.pop()}
    if created:
        doc["created"] = created
    if mirrors:
        doc["mirrors"] = list(mirrors)
    doc["assets"] = {"count": assets, "budget": budget}
    doc["packs"] = dict(sorted(entries.items()))
    return doc


def write(out_dir, paths, **kw):
    """Write `<out_dir>/index-v3.json` (see build) and return its path."""
    return write_doc(out_dir, build(paths, **kw))


def write_doc(out_dir, doc):
    """Write the index-v3 document `doc` (build) as `<out_dir>/index-v3.json`; returns its path."""
    target = Path(out_dir) / INDEX_V3_JSON
    data = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode()
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    return target


def check_v2_index(doc):
    """Problems with a schema-2 index.json: any schema-3 entry leaking into it (released clients
    would try to install it). An empty list when there are none."""
    problems = []
    if doc.get("schema") != consts.INDEX_SCHEMA:
        problems.append(f"index.json has schema {doc.get('schema')}, not {consts.INDEX_SCHEMA}")
    for name, e in doc.get("packs", {}).items():
        if e.get("schema") not in consts.DIRECTORY_SCHEMAS or not str(e.get("url", "")).endswith(
            consts.ARCHIVE_SUFFIX
        ):
            problems.append(f"index.json lists {name} as schema {e.get('schema')} at {e.get('url')}")
    return problems


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while chunk := fh.read(HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
