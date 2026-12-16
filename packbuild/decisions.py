"""placewise-data's decision register, as the release gate reads it: `decisions/index.json`.

The register (placewise-data's decisions/README.md) holds one Pkl record per contested name or
assignment. Each record pins the inputs it depends on (sources.lock.json entries and dataset files,
by SHA-256) and the decisions it applies; an approval snapshots those hashes. index.json, which
placewise-data generates from the records, carries for every record its pins, its approval
snapshot (`approved` per dependency, and the `fingerprint`) and the status Pkl computed.

The gate does not trust that computed status: index.json may be stale. `statuses` recomputes every
record's status from the snapshot against the lockfile and the dataset files the release is built
from. An approved record is **expired** when an input's or dataset file's hash differs from its
snapshot, or a decision it depends on is not approved (expired included) or was approved again
since; expiry so runs down `depends_on`. Where index.json's own hashes disagree with what the gate
computes, the index is stale and the release is refused.

A pack carries strings a record decides when its inputs record (packbuild.lockfile, `.inputs/`)
names a lockfile entry the record depends on: Natural Earth's disputed areas, for one, carry every
contested assignment. `release_problems` refuses such a pack unless every live record (proposed,
approved, expired; not rejected or superseded) depending on its inputs is approved and unexpired.
A schema-3 pack's names tables cite their curated rows' decisions (the manifest's
`names.decisions`, docs/pack-format.md "Names tables"): `names_problems` refuses a pack citing one
that is not approved now. Local builds are not checked.

Worldview tables (docs/pack-format.md) name, in their manifest's `decisions`, every record an entry
of theirs applies. `table_problems` refuses tables naming a record that is not approved (or is
expired, or unknown to the register), and tables compiled from other dataset files than the
register's checkout (the manifest's `datasets` hashes, which the built-in tables record): a
schema-3 pack's in a pack release (`check_release`, `pw`), and the copy compiled into the engine
(crates/placewise-engine/data/worldviews.pw) in a package release (`check_builtin`, run by
`python -m packbuild.worldviews gate` before the wheels are published).
"""

import hashlib
import json
import os
from pathlib import Path

from . import datasets

ENV_DECISIONS = "PACKBUILD_DECISIONS"  # the register's index.json, when not beside the datasets
NAME = "index.json"
SCHEMA = 2
LIVE = ("proposed", "approved", "expired")  # rejected and superseded records decide nothing


def default_path():
    """$PACKBUILD_DECISIONS, else decisions/index.json beside the datasets folder (placewise-data)."""
    env = os.environ.get(ENV_DECISIONS)
    return Path(env).expanduser() if env else datasets.root().parent / "decisions" / NAME


def load(path):
    """The register's index.json; ValueError when it is not one this gate reads."""
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema_version") != SCHEMA:
        raise ValueError(
            f"{path}: schema_version {doc.get('schema_version')!r}, expected {SCHEMA} (the Pkl register; "
            "update placewise-data, or run python3 scripts/decisions.py build there)"
        )
    return doc


def fingerprint(entry):
    """The SHA-256 of an approval's snapshot: its sorted `<key> <hash>` lines (placewise-data's
    decisions/schema/Decision.pkl)."""
    lines = sorted(f"{d['key']} {d['approved']}" for d in entry["dependencies"])
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def statuses(doc, lock_entries, data_root):
    """({id: (status, [reason, ...])}, [stale, ...]) for every record of `doc`, recomputed from its
    snapshot against `lock_entries` (sources.lock.json's) and the dataset files under `data_root`
    (the placewise-data checkout). `stale` lists where index.json's hashes are not the current ones."""
    locked = {(e["source"], e["file"]): e.get("sha256") for e in lock_entries}
    by_id = {e["id"]: e for e in doc["decisions"]}
    hashes, stale = {}, []

    def current(dep):
        key = (dep["kind"], dep["ref"])
        if key not in hashes:
            if dep["kind"] == "input":
                source, _, file = dep["ref"].partition("/")
                hashes[key] = locked.get((source, file))
            else:
                path = Path(data_root) / dep["ref"]
                hashes[key] = _sha256(path) if path.is_file() else None
        return hashes[key]

    for entry in doc["decisions"]:
        for dep in entry["dependencies"]:
            if dep["kind"] != "decision" and dep["current"] != current(dep):
                now = current(dep) or "missing"
                stale.append(f"{entry['id']}: {dep['key']} is {now} now, index.json says {dep['current']}")
        if entry["approval"] and entry["approval"]["fingerprint"] != fingerprint(entry):
            stale.append(f"{entry['id']}: the approval fingerprint does not match its snapshot")

    done = {}

    def effective(id_, path=()):
        if id_ in done:
            return done[id_]
        if id_ in path:
            raise ValueError(f"decision register: depends_on cycle {' -> '.join((*path, id_))}")
        entry = by_id.get(id_)
        if entry is None:
            raise ValueError(f"decision register: {path[-1]} depends on {id_}, which is not in it")
        recorded, reasons = entry["recorded_status"], []
        if recorded == "approved":
            for dep in entry["dependencies"]:
                if dep["kind"] == "decision":
                    status, _ = effective(dep["ref"], (*path, id_))
                    if status != "approved":
                        reasons.append(f"decision {dep['ref']} is {status}")
                    elif by_id[dep["ref"]]["approval"]["fingerprint"] != dep["approved"]:
                        reasons.append(f"decision {dep['ref']} was approved again since")
                elif current(dep) != dep["approved"]:
                    reasons.append(f"{dep['key']} changed since approval")
        done[id_] = ("expired" if reasons else recorded, reasons)
        return done[id_]

    return {id_: effective(id_) for id_ in by_id}, stale


def release_problems(pack_dir, doc, computed):
    """Why the pack at `pack_dir` may not be published under the register `doc` (with `computed`
    from `statuses`): each live record it carries strings of that is not approved, or expired."""
    from .lockfile import inputs_path

    record = inputs_path(pack_dir)
    if not record.is_file():
        return []  # packbuild.lockfile.release_problems refuses it already
    used = {
        f"{i['source']}/{i['file']}" for i in json.loads(record.read_text(encoding="utf-8")).get("inputs", [])
    }
    problems = []
    for entry in doc["decisions"]:
        status, reasons = computed[entry["id"]]
        if status not in LIVE or status == "approved":
            continue
        hit = sorted(d["ref"] for d in entry["dependencies"] if d["kind"] == "input" and d["ref"] in used)
        if not hit:
            continue
        why = f" ({'; '.join(reasons)})" if reasons else ""
        problems.append(
            f"{Path(pack_dir).name}: built from {', '.join(hit)}, whose contested strings decision "
            f"{entry['id']} ({entry['title']}) decides, and {entry['id']} is {status}{why}. A release "
            "needs it approved in placewise-data (decisions/README.md)"
        )
    return problems


def table_problems(name, manifest, doc, computed, data_root):
    """Why the worldview tables of `manifest` (a schema-3 pack's, or the built-in tables', called
    `name`) may not be released under the register `doc`: a record they apply that is not
    approved, and dataset files they were compiled from that differ from `data_root`'s."""
    titles = {e["id"]: e["title"] for e in doc["decisions"]}
    problems = []
    for id_ in manifest.get("decisions", []):
        if id_ not in computed:
            problems.append(f"{name}: its worldview tables apply decision {id_}, which the register lacks")
            continue
        status, reasons = computed[id_]
        if status != "approved":
            why = f" ({'; '.join(reasons)})" if reasons else ""
            problems.append(
                f"{name}: its worldview tables apply decision {id_} ({titles[id_]}), which is {status}{why}. "
                "A release needs it approved in placewise-data (decisions/README.md)"
            )
    for ref, sha in sorted(manifest.get("datasets", {}).items()):
        path = Path(data_root) / ref
        now = _sha256(path) if path.is_file() else None
        if now != sha:
            problems.append(
                f"{name}: its worldview tables were compiled from another {ref} than the register's "
                f"checkout ({sha[:12]}, now {now[:12] if now else 'missing'}): regenerate them"
            )
    return problems


def _register(path, lock_entries):
    """(doc, computed, problems) of the register at `path` (default: default_path())."""
    path = Path(path) if path is not None else default_path()
    if not path.is_file():
        return (
            None,
            None,
            [
                f"no decision register at {path}: a release checks every pack's contested strings against "
                f"it; check out placewise-data beside placewise or set ${ENV_DECISIONS}"
            ],
        )
    doc = load(path)
    computed, stale = statuses(doc, lock_entries, path.parent.parent)
    if stale:
        rebuild = "run python3 scripts/decisions.py build in placewise-data"
        return doc, computed, [f"{path} is stale ({rebuild}): {s}" for s in stale]
    return doc, computed, []


def check_release(pack_dirs, lock_entries, path=None, pw=()):
    """Every problem the register raises against releasing `pack_dirs` (and the schema-3 packs
    `pw`): no register, a stale one, a pack carrying strings of a record that is not approved (or
    expired), or worldview tables applying one."""
    doc, computed, problems = _register(path, lock_entries)
    if problems:
        return problems
    root = (Path(path) if path is not None else default_path()).parent.parent
    out = [p for pack in pack_dirs for p in release_problems(pack, doc, computed)]
    for p in pw:
        out += table_problems(Path(p).name, _pw_manifest(p), doc, computed, root)
    return out


def check_builtin(lock_entries, path=None, builtin=None):
    """Every problem the register raises against releasing placewise with its built-in worldview
    tables (`builtin`, default crates/placewise-engine/data/worldviews.pw)."""
    from .worldviews.tables import BUILTIN

    doc, computed, problems = _register(path, lock_entries)
    if problems:
        return problems
    root = (Path(path) if path is not None else default_path()).parent.parent
    builtin = Path(builtin) if builtin is not None else datasets.REPO / BUILTIN
    return table_problems("the built-in worldview tables", _pw_manifest(builtin), doc, computed, root)


def _pw_manifest(path):
    from placewise import _core

    return json.loads(_core.Pack(str(path)).manifest)


def names_problems(name, manifest, computed):
    """Why the `.pw` pack `name` (its `manifest`) may not be published: each decision its names
    tables cite that is not approved under the register (`computed` from `statuses`)."""
    problems = []
    for id_ in (manifest.get("names") or {}).get("decisions", {}):
        status, reasons = computed.get(id_, ("missing", []))
        if status == "approved":
            continue
        why = f" ({'; '.join(reasons)})" if reasons else ""
        problems.append(
            f"{name}: its names tables carry curated names citing decision {id_}, which is {status}{why}. "
            "A release needs it approved in placewise-data (decisions/README.md)"
        )
    return problems


def check_names(pw_manifests, lock_entries, path=None):
    """Every names-tables problem of the `.pw` packs ({path: manifest}) under the register."""
    cited = {p: m for p, m in pw_manifests.items() if (m.get("names") or {}).get("decisions")}
    if not cited:
        return []
    path = Path(path) if path is not None else default_path()
    if not path.is_file():
        return [f"no decision register at {path}: names tables cite decisions (set ${ENV_DECISIONS})"]
    computed, _ = statuses(load(path), lock_entries, path.parent.parent)
    return [p for pw, m in cited.items() for p in names_problems(Path(pw).name, m, computed)]

