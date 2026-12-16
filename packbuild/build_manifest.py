"""build-manifest.json: what a data release was built from and what it publishes (#15).

One per release, written by packbuild.release beside the outputs and uploaded with them:

    {
      "schema": 1,
      "release": "2026.12",
      "code": {"repo": "amolvenkataraman/placewise", "commit": "<40 hex>", "dirty": false},
      "data": {"repo": "amolvenkataraman/placewise-data", "commit": "<40 hex>", "dirty": false,
               "lockfile": {"path": "sources.lock.json", "sha256": "...", "size": 123456},
               "datasets": "datasets"},
      "inputs": [{"source": "naturalearth", "file": "countries/ne_10m_admin_0_countries.zip",
                  "url": "...", "sha256": "...", "size": 4801304, "retrieved": "2026-12-15",
                  "licence": "...", "packs": ["world"]}, ...],
      "outputs": [{"name": "world-2026.12.pw", "sha256": "...", "size": 123}, ...]
    }

`code` is the placewise checkout that built the packs; `data` the placewise-data checkout holding
sources.lock.json, the curated `datasets/` (inputs too: the commit pins them) and the decision
register. A commit is null where the folder is not a git checkout; `dirty` is true when tracked
files differ from the commit (for `data`: sources.lock.json, datasets/ or decisions/). `datasets`
is the datasets folder (packbuild.datasets.root) relative to that checkout, null when it is
elsewhere ($PACKBUILD_DATASETS pointing at another copy). packbuild.release refuses to publish a
release whose manifest has a null commit, a dirty checkout or datasets from elsewhere. These are
read when the release is prepared: prepare it from the checkouts that built the packs.

`inputs`: every raw input any pack of the release was built from (each pack's
`.inputs/<name>-<version>.json`, packbuild.lockfile), with the lockfile's record of it, sorted by
source and file. `outputs`: every other asset of the release (the `.pw` packs, index-v3.json,
ATTRIBUTION.md, DISCLAIMER.md), sorted by name; SHA256SUMS and the manifest itself are not listed
(SHA256SUMS lists the manifest). Nothing in it depends on when or where it was written: no
timestamps, no absolute paths, keys in a fixed order, so preparing the same release twice gives
the same bytes.
"""

import hashlib
import json
import subprocess
from pathlib import Path

from placewise.constants import packs as consts

from . import datasets, lockfile

NAME = "build-manifest.json"
SCHEMA = 1
CODE_REPO = "amolvenkataraman/placewise"
DATA_REPO = "amolvenkataraman/placewise-data"
CODE_ROOT = Path(__file__).resolve().parents[1]
_INPUT_KEYS = ("source", "file", "url", "sha256", "size", "retrieved", "licence")


def git_state(folder, paths=()):
    """{"commit", "dirty"} of the git checkout holding `folder`: dirty when tracked files (only
    `paths`, if given) differ from HEAD. {"commit": None, "dirty": None} outside a checkout."""
    try:
        commit = _git(folder, "rev-parse", "HEAD")
        status = _git(folder, "status", "--porcelain", "--untracked-files=no", "--", *paths)
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}
    return {"commit": commit, "dirty": bool(status)}


def _git(folder, *args):
    done = subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def provenance(lock):
    """The `code` and `data` parts of a manifest for this checkout and the lockfile at `lock`."""
    lock = Path(lock).resolve()
    data = git_state(lock.parent, (lock.name, "datasets", "decisions"))
    folder = datasets.root().resolve()
    inside = folder.is_relative_to(lock.parent)
    return {
        "code": {"repo": CODE_REPO, **git_state(CODE_ROOT)},
        "data": {
            "repo": DATA_REPO,
            **data,
            "lockfile": {"path": lock.name, "sha256": sha256(lock), "size": lock.stat().st_size},
            "datasets": folder.relative_to(lock.parent).as_posix() if inside else None,
        },
    }


def inputs(pack_dirs, entries):
    """The manifest's `inputs`: each pack's inputs record joined with the lockfile `entries`."""
    locked = {(e["source"], e["file"]): e for e in entries}
    rows = {}
    for path in pack_dirs:
        record = lockfile.inputs_path(path)
        name = json.loads((Path(path) / consts.PACK_JSON).read_text(encoding="utf-8"))["name"]
        for item in json.loads(record.read_text(encoding="utf-8")).get("inputs", []):
            key = (item["source"], item["file"])
            known = locked.get(key, item)
            row = rows.setdefault(key, {**{k: known.get(k) for k in _INPUT_KEYS}, "packs": []})
            if row["sha256"] != item["sha256"]:
                raise ValueError(f"{name}: input {key[0]} {key[1]}: not the bytes the lockfile accepts")
            row["packs"].append(name)
    return [{**row, "packs": sorted(set(row["packs"]))} for _, row in sorted(rows.items())]


def outputs(paths):
    """The manifest's `outputs`: name, sha256 and size of each file, sorted by name."""
    return [
        {"name": p.name, "sha256": sha256(p), "size": p.stat().st_size}
        for p in sorted(map(Path, paths), key=lambda p: p.name)
    ]


def build(version, prov, input_rows, output_rows):
    return {"schema": SCHEMA, "release": version, **prov, "inputs": input_rows, "outputs": output_rows}


def write(out_dir, doc):
    target = Path(out_dir) / NAME
    target.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def publish_problems(doc):
    """Why the release this manifest describes may not be published ([] if it may): a checkout
    that is not git, or has uncommitted changes, can't be traced to a commit."""
    problems = []
    for part in ("code", "data"):
        state = doc.get(part, {})
        if not state.get("commit"):
            problems.append(f"{NAME}: the {part} checkout ({state.get('repo')}) is not a git checkout")
        elif state.get("dirty"):
            problems.append(f"{NAME}: the {part} checkout ({state.get('repo')}) has uncommitted changes")
    if doc.get("data", {}).get("datasets") is None:
        problems.append(f"{NAME}: the datasets folder is not the one in the {DATA_REPO} checkout")
    return problems


def check_files(doc, folder):
    """Problems with the files in `folder` against the manifest `doc`'s outputs ([] if every
    output is there with its size and sha256)."""
    problems = []
    for out in doc["outputs"]:
        path = Path(folder) / out["name"]
        if not path.is_file():
            problems.append(f"{out['name']}: missing")
        elif path.stat().st_size != out["size"] or sha256(path) != out["sha256"]:
            problems.append(f"{out['name']}: not the bytes the manifest names")
    return problems


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while chunk := fh.read(consts.HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv=None):
    """python -m packbuild.build_manifest check MANIFEST [DIR]: check DIR's files (default: the
    manifest's folder) against the manifest's outputs; exit 1 on any problem."""
    import argparse

    parser = argparse.ArgumentParser(prog="python -m packbuild.build_manifest", description=main.__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("manifest", type=Path)
    c.add_argument("folder", type=Path, nargs="?")
    args = parser.parse_args(argv)
    doc = json.loads(args.manifest.read_text(encoding="utf-8"))
    problems = check_files(doc, args.folder or args.manifest.parent)
    for p in problems:
        print(p)
    if not problems:
        print(f"{len(doc['outputs'])} outputs match {args.manifest.name} (release {doc['release']})")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
