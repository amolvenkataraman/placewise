"""sources.lock.json: every raw input of the packs, with the SHA-256 of the bytes accepted.

It lives in placewise-data (beside `datasets/`, or wherever $PACKBUILD_LOCKFILE points) and changes
only by a reviewed commit. One entry per input:

    {"source": "naturalearth", "download": "countries",
     "file": "countries/ne_10m_admin_0_countries.zip", "kind": "file",
     "url": "<the registry download URL>", "sha256": "...", "size": 4801304,
     "retrieved": "2026-12-15", "licence": "LicenseRef-public-domain", "archived": true}

`kind` is "file" (one HTTP GET), "pages" (a folder of ArcGIS service pages, whose `fetch` holds the
recipe to ask for them again) or "extract" (made here from a publisher's larger files or from several
answers of a service, as `fetch` and `note` say: no single download gives it again); `archived` false
means no copy was taken (`note` says why), and then `sha256`, `size` and `retrieved` are null. The archive
copy of an entry is `<archive>/<source>/<retrieved>/<file>` (packbuild.archive).

**Builds read only locked bytes.** Every input a build reads (packbuild.fetch, the ArcGIS page
fetchers, HydroLAKES) goes through `verify`, which refuses it unless sources.lock.json has an entry
for it whose SHA-256 is that of the bytes: an input the lockfile lacks, one it lists without bytes
(`archived` false), and changed bytes all stop the build with a message saying how to accept them.
The only way to accept new bytes is an explicit refresh plus a reviewed lockfile change:
`python -m packbuild.sources fetch SOURCE` (or a builder's --refresh) puts them in the archive,
`python -m packbuild.sources lock --refresh SOURCE` moves the entry to them, and the lockfile
change is committed in placewise-data.

**Release blocks.** An entry may carry

    "publish": {"status": "blocked", "reason": "...", "decision": "...", "parts": ["CHN", ...]}

which keeps packs built from it out of every release until the maintainer signs off (by removing
it): local builds and coverage still read it. `parts` (ISO 3166-1 alpha-3 codes) narrows the block
to those countries of a multi-country input; without it the whole input is blocked. `verify`
records what this process read (`read`), each builder's pack gets that record in its output folder
(`.inputs/<name>-<version>.json`, packbuild.layer.write_pack), and packbuild.release refuses a pack
whose record is missing or empty, names an input the lockfile no longer accepts, or meets a block
(`release_problems`). A builder that takes only some countries of a multi-country input says so
with `narrow`, so the record does not claim the whole file.
"""

import json
import os
import re
from pathlib import Path

from . import datasets

ENV_LOCKFILE = "PACKBUILD_LOCKFILE"
NAME = "sources.lock.json"
SCHEMA = 1
FIELDS = ("source", "download", "file", "kind", "url", "sha256", "size", "retrieved", "licence", "archived")
BLOCKED = "blocked"  # the one publish status: absent means the input may be published
# the inputs a built pack was built from: <out>/.inputs/<name>-<version>.json, hidden so that a glob
# for packs (out/world-*, out/*) never picks it up
INPUTS_DIR = ".inputs"
ENFORCE = True  # verify refuses unlocked bytes; only tests of other things turn it off
_ALPHA3 = re.compile(r"[A-Z]{3}")
_READ = {}  # (source, file) -> {"source", "file", "sha256", "parts"}: what this process built from
_DIGESTS = {}  # (path, size, mtime_ns) -> sha256, so an input read twice is hashed once


class LockError(ValueError):
    """An input whose bytes sources.lock.json does not accept."""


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
        if "publish" in e:
            _check_publish(e["publish"], f"{path}: {e['source']} {e['file']}")
    return entries


def _check_publish(publish, where):
    if not isinstance(publish, dict) or publish.get("status") != BLOCKED:
        raise ValueError(f'{where}: publish must be {{"status": "{BLOCKED}", ...}}, not {publish!r}')
    for key in ("reason", "decision"):
        if not isinstance(publish.get(key), str) or not publish[key].strip():
            raise ValueError(f"{where}: a publish block needs a {key}")
    parts = publish.get("parts")
    if parts is not None and (
        not isinstance(parts, list)
        or not parts
        or not all(isinstance(p, str) and _ALPHA3.fullmatch(p) for p in parts)
    ):
        raise ValueError(f"{where}: publish parts must be a non-empty list of ISO 3166-1 alpha-3 codes")
    if unknown := sorted(set(publish) - {"status", "reason", "decision", "parts"}):
        raise ValueError(f"{where}: unknown publish keys {unknown}")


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


# --- builds read only locked bytes ---


def _entries(lock, url, source, name):
    return [
        e
        for e in load(lock)
        if (url is None or url in (e["url"], (e.get("fetch") or {}).get("service")))  # pages: the service
        and (source is None or e["source"] == source)
        and (name is None or e["file"].rsplit("/", 1)[-1] == name)
    ]


def lists(url, source=None, name=None, lock=None):
    """Whether sources.lock.json has an entry for the input (verify's matching); True when locking
    is off."""
    if not ENFORCE:
        return True
    lock = Path(lock) if lock is not None else default_path()
    return lock.exists() and bool(_entries(lock, url, source, name))


def verify(path, url, source=None, name=None, parts=None, lock=None):
    """Check that the input at `path` (a file, or a folder of service pages), fetched from `url`, has
    the SHA-256 sources.lock.json accepts for it, record it as read by this build (`read`), and
    return `path`. `source` settles a URL two sources list; `name` is a page folder's name (several
    layers of one service share its URL); `parts` the countries a build takes from a multi-country
    input (default: all of it). `url` None (a file given by hand) matches any input of `source`.
    Raises LockError, saying how to accept the bytes, otherwise."""
    path = Path(path)
    if not ENFORCE:
        return path
    lock = Path(lock) if lock is not None else default_path()
    if not lock.exists():
        raise LockError(
            f"no {NAME} at {lock}: packbuild builds only from the inputs it locks. Check out "
            f"placewise-data beside placewise, or set ${ENV_LOCKFILE}"
        )
    entries = _entries(lock, url, source, name)
    what = f"{source or 'input'} {url or path}" + (f" ({name})" if name else "")
    if not entries:
        raise LockError(
            f"{what} is not in {lock}: packbuild builds only from locked inputs. Fetch it into the "
            f"archive (${_ARCHIVE_ENV}=... python -m packbuild.sources fetch, or add a hand download with "
            "python -m packbuild.sources add), run python -m packbuild.sources lock, review the new "
            "entry and commit the lockfile in placewise-data"
        )
    locked = [e for e in entries if e.get("archived") and e.get("sha256")]
    if not locked:
        e = entries[0]
        raise LockError(
            f"{e['source']} {e['file']}: {lock} lists it without accepted bytes (archived false: "
            f"{e.get('note') or 'no copy yet'}). Archive a copy (python -m packbuild.sources fetch "
            f"{e['source']}, or add), then python -m packbuild.sources lock and commit the lockfile"
        )
    sha = _digest(path)
    match = next((e for e in locked if e["sha256"] == sha), None)
    if match is None:
        e = locked[0]
        raise LockError(
            f"{e['source']} {e['file']}: the bytes at {path} have SHA-256 {sha}, but {lock} accepts "
            f"only {e['sha256']} (retrieved {e['retrieved']}). packbuild never builds from bytes the "
            "lockfile does not accept. If the upstream changed and the new bytes are wanted: "
            f"python -m packbuild.sources fetch {e['source']} (keeps them in the archive), review "
            f"them, python -m packbuild.sources lock --refresh {e['source']}, and commit the lockfile "
            f"change in placewise-data. Otherwise remove the stale copy at {path} and build in archive "
            f"mode (${_ARCHIVE_ENV}), which reads the locked copy"
        )
    _record(match, parts)
    return path


_ARCHIVE_ENV = "PACKBUILD_ARCHIVE"  # packbuild.archive.ENV_ARCHIVE (not imported: archive imports this)


def _record(entry, parts):
    key = (entry["source"], entry["file"])
    prev = _READ.get(key)
    parts = None if parts is None else set(parts)
    if prev is not None and (prev["parts"] is None or parts is None):
        parts = None  # read whole once: the whole input counts
    elif prev is not None:
        parts = prev["parts"] | parts
    _READ[key] = {"source": entry["source"], "file": entry["file"], "sha256": entry["sha256"], "parts": parts}


def narrow(source, file, parts):
    """Say that this build takes only the countries `parts` (ISO alpha-3) from an input it read in
    full, so the pack's record and the release check see only those."""
    key = (source, file)
    if key not in _READ:
        raise KeyError(f"{source} {file} has not been read by this build")
    _READ[key]["parts"] = set(parts)


def read():
    """[{source, file, sha256, parts?}] of the inputs this process has built from, sorted."""
    out = []
    for (_, _), r in sorted(_READ.items()):
        item = {"source": r["source"], "file": r["file"], "sha256": r["sha256"]}
        if r["parts"] is not None:
            item["parts"] = sorted(r["parts"])
        out.append(item)
    return out


def reset():
    """Forget what this process has read (tests; a process building several packs one by one)."""
    _READ.clear()


def _digest(path):
    from .archive import digest

    path = Path(path)
    st = path.stat()
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _DIGESTS:
        _DIGESTS[key] = digest(path)[0]
    return _DIGESTS[key]


# --- release blocks ---


def _blocked_scope(blocked, used):
    """What of an input a block catches, given the parts a pack took (None: all of it), or None."""
    if blocked is None:
        return "the whole input"
    hit = sorted(set(blocked) if used is None else set(blocked) & set(used))
    return ", ".join(hit) or None


def inputs_path(pack_dir):
    """Where a built pack's inputs record sits: in its output folder's .inputs/."""
    pack_dir = Path(pack_dir)
    return pack_dir.parent / INPUTS_DIR / f"{pack_dir.name}.json"


def copy_inputs(pack_dir, target):
    """Give the pack at `target`, a rewrite of the one at `pack_dir`, the same inputs record (if it
    has one), so packbuild.release can check what it was built from."""
    record = inputs_path(pack_dir)
    if record.is_file():
        dst = inputs_path(target)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(record.read_bytes())


def input_row(source, file, sha256, parts=None, lock=None):
    """A row of an inputs record for bytes a build checked itself: under the lockfile's name for them if
    it lists them (`source` and SHA-256 agree), else under `file`, which a release refuses."""
    named = [e["file"] for e in load(lock) if e["source"] == source and e.get("sha256") == sha256]
    return {
        "source": source,
        "file": named[0] if named else file,
        "sha256": sha256,
        "parts": None if parts is None else sorted(parts),
    }


def recorded(pack):
    """The inputs a pack was built from, if its record sits beside it (`inputs_path`), else None."""
    record = inputs_path(Path(pack).with_suffix("") if Path(pack).suffix == ".pw" else pack)
    return json.loads(record.read_text(encoding="utf-8"))["inputs"] if record.is_file() else None


def write_inputs(pack_dir, inputs=None):
    """Write the inputs record of the pack at `pack_dir` (default: what this process read)."""
    target = inputs_path(pack_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    doc = {"pack": Path(pack_dir).name, "inputs": read() if inputs is None else list(inputs)}
    target.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def release_problems(pack_dir, entries):
    """Why the pack at `pack_dir` may not be published, given the lockfile `entries` ([] if it may):
    no inputs record or an empty one, an input the lockfile does not accept (any more), or a publish block."""
    record = inputs_path(pack_dir)
    if not record.is_file():
        return [
            f"{pack_dir}: no inputs record ({record}), so what it was built from is unknown; rebuild it "
            "with this packbuild"
        ]
    inputs = json.loads(record.read_text(encoding="utf-8")).get("inputs", [])
    if not inputs:
        return [f"{pack_dir}: its inputs record is empty, so what it was built from is unknown"]
    locked = {(e["source"], e["file"]): e for e in entries}
    problems = []
    for item in inputs:
        where = f"{pack_dir.name}: input {item['source']} {item['file']}"
        e = locked.get((item["source"], item["file"]))
        if e is None or not e.get("archived") or e.get("sha256") != item["sha256"]:
            problems.append(f"{where}: built from bytes ({item['sha256']}) sources.lock.json does not accept")
            continue
        block = e.get("publish")
        if block is None:
            continue
        scope = _blocked_scope(block.get("parts"), item.get("parts"))
        if scope is None:
            continue
        problems.append(
            f"{where}: publishing is blocked ({scope}): {block['reason']} Decision: {block['decision']}. "
            "Local builds and coverage may use it; only the maintainer's sign-off, removing the block "
            "from sources.lock.json, lets it into a release"
        )
    return problems
