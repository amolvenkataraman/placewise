"""What packbuild.release checks before it writes anything (the plan, share-alike packs), of the
index it writes (complete and well formed), and of the files the index names, before it publishes
and once it has (each reachable at its path under the public base, with its entry's size and
sha256)."""

import hashlib
import json
import re
import urllib.request
from pathlib import Path

from placewise.constants.store import PACK_FILE_SUFFIX, PACK_VERSION_PATTERN

from . import excluded_names

# a pack's path under a mirror's base: what placewise-store's check_path accepts
_PATH = re.compile(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*")
_SHA256 = re.compile(r"[0-9a-f]{64}")
FETCH_CHUNK = 1 << 20
FETCH_TIMEOUT = 60  # seconds without a byte before a file counts as unreachable


def pack_path(name, version):
    """Where pack `name` `version` is under a mirror's base: its release's directory."""
    return f"{version}/{name}-{version}{PACK_FILE_SUFFIX}"


def version_key(version):
    """CalVer order: 2026.12.10 after 2026.12.2, 2026.12.1 after 2026.12."""
    return tuple(int(p) for p in version.split("."))


def check_plan(path, version, given, assets):
    """The plan's bytes, once its version and packs are the release's (`given`: every pack's name,
    those listed again from an earlier release too) and the release uploads no more assets than it
    counts (`assets`)."""
    data = Path(path).read_bytes()
    doc = json.loads(data)
    planned = set(doc["packs"])
    problems = []
    if doc.get("version") != version:
        problems.append(f"the plan is for {doc.get('version')}, the packs are {version}")
    if missing := sorted(planned - set(given)):
        problems.append(f"planned but not given: {', '.join(missing)}")
    if extra := sorted(set(given) - planned):
        problems.append(f"given but not planned: {', '.join(extra)}")
    if (count := doc.get("assets", {}).get("count")) is None or assets > count:
        problems.append(f"the plan counts {count} release assets, the release uploads {assets}")
    if problems:
        raise ValueError(f"the release is not its plan ({path}):\n" + "\n".join(f"- {p}" for p in problems))
    return data


def check_excluded_names(pw, data_root, required):
    """What packs `pw` carry of the names placewise-data (at `data_root`) excludes; `required`: a
    checkout without the dataset is refused."""
    path = Path(data_root).joinpath("datasets", *excluded_names.FILE)
    if not path.is_file():
        if required:
            raise ValueError(f"no {path}: a release checks its packs for the names it excludes")
        return []
    excluded = excluded_names.load(path)
    return [p for pack in pw for p in excluded_names.problems(pack, excluded)]


SHARE_ALIKE_NOTICES = ("share_alike", "licence", "licence_url", "attribution", "notice")


def check_share_alike(path, m, known):
    """A -sa pack holds share-alike data only (OSM never shares a file with other data: the ODbL's
    Collective Database carve-out) and carries its licence and notices in its manifest."""
    if other := [s for s in m["sources"] if not known[s].share_alike]:
        raise ValueError(
            f"{path}: share-alike pack {m['name']!r} also holds {', '.join(other)}; a -sa pack holds "
            "share-alike data only (placewise-data research/licences/ODbL-1.0.md)"
        )
    if missing := [k for k in SHARE_ALIKE_NOTICES if not m.get(k)]:
        raise ValueError(f"{path}: share-alike pack {m['name']!r} lacks {', '.join(missing)} in pack.json")
    if m.get("fallback"):
        raise ValueError(f"{path}: share-alike pack {m['name']!r} may not name a fallback")


def index_problems(doc):
    """What makes an index-v3 document incomplete or malformed for clients that read packs by path
    (docs/pack-format.md, "index-v3.json"): each pack needs its path (its release's directory and
    file), the release it was published in (this one or an earlier one), its size, its sha256, its
    kind, and every pack it requires or falls back to listed beside it."""
    problems = []
    version = doc.get("version")
    if doc.get("schema") != 3:
        problems.append(f"schema {doc.get('schema')!r}, not 3")
    if not isinstance(version, str) or not re.fullmatch(PACK_VERSION_PATTERN, version):
        return [*problems, f"version {version!r} is not a data version"]
    packs = doc.get("packs")
    if not isinstance(packs, dict) or not packs:
        return [*problems, "no packs"]
    for name, e in sorted(packs.items()):
        if not isinstance(e, dict):
            problems.append(f"{name}: not an object")
            continue
        v = e.get("version", version)
        if not isinstance(v, str) or not re.fullmatch(PACK_VERSION_PATTERN, v):
            problems.append(f"{name}: version {v!r} is not a data version")
            continue
        if version_key(v) > version_key(version):
            problems.append(f"{name}: version {v} is after the release's {version}")
        if (path := e.get("path")) != pack_path(name, v) or not _PATH.fullmatch(str(path)):
            problems.append(f"{name}: path {path!r}, not {pack_path(name, v)!r}")
        if "url" in e:
            problems.append(f"{name}: a url beside its path; a pack is found by path under a mirror's base")
        if not isinstance(e.get("sha256"), str) or not _SHA256.fullmatch(e["sha256"]):
            problems.append(f"{name}: sha256 {e.get('sha256')!r} is not 64 lowercase hex digits")
        size = e.get("size_bytes")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            problems.append(f"{name}: size_bytes {size!r} is not a positive whole number")
        if not isinstance(e.get("kind"), str):
            problems.append(f"{name}: no kind")
        if missing := [n for n in (*e.get("requires", ()), *e.get("fallback", ())) if n not in packs]:
            problems.append(f"{name}: needs pack(s) the index lacks: {', '.join(missing)}")
    return problems


def fetch_url(url):
    """`url`'s body as a binary stream (urllib: https and file URLs)."""
    return urllib.request.urlopen(url, timeout=FETCH_TIMEOUT)


def file_problems(entries, base, fetch=None):
    """What of `entries` (name -> index entry) isn't at its path under `base` with its size and
    sha256: unreachable, or other bytes. Every file is read whole; one too long is cut off at its
    size plus a byte."""
    fetch = fetch or fetch_url
    problems = []
    for name, e in sorted(entries.items()):
        url = base + e["path"]
        digest, size = hashlib.sha256(), 0
        try:
            with fetch(url) as body:
                while size <= e["size_bytes"] and (chunk := body.read(FETCH_CHUNK)):
                    digest.update(chunk)
                    size += len(chunk)
        except OSError as err:  # urllib's URLError and HTTPError are OSErrors
            problems.append(f"{name}: {url} is not reachable ({err})")
            continue
        if size != e["size_bytes"] or digest.hexdigest() != e["sha256"]:
            problems.append(
                f"{name}: {url} is {size:,} bytes with sha256 {digest.hexdigest()}, not the index's "
                f"{e['size_bytes']:,} bytes and {e['sha256']}"
            )
    return problems
