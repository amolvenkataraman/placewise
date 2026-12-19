"""Archive mode: a local copy of every raw input, kept for good, from which packs can be rebuilt.

Set `$PACKBUILD_ARCHIVE` to a folder (the maintainer's is /var/mnt/scratch/dev/placewise-work/raw) and
every download of a build goes there first, laid out as

    <archive>/<source-id>/<retrieved YYYY-MM-DD>/<download>/<file>
    <archive>/<source-id>/<retrieved YYYY-MM-DD>/<download>/<file>.json    (sidecar)

where `<source-id>` and `<download>` are the registry's (src/placewise/sources/*.json) and `<file>`
is the URL's file name (a download that is a URL prefix, CLDR's `dates`, keeps the rest of the URL
as a path). The sidecar is fetch()'s (url, sha256, size, retrieved) plus source, download, file and
licence. Page folders of ArcGIS services (packbuild.arcgis, sources.parks._rest) are one input
each: `<download>/<name>/page-0000.json ...` with a `<download>/<name>.json` sidecar whose sha256
covers the pages in order.

The build then reads a hard link (or a copy, across file systems) of the archived file placed in
its cache, so `delete_downloads` removes the link and never the archived bytes; it also refuses to
delete anything inside the archive. Archived files are made read-only. An input is downloaded again
only with `refresh`, into the folder of that day, beside the older copies. Which copy a build reads:
the one `sources.lock.json` pins (packbuild.lockfile), else the newest.

Nothing here uploads anything: the archive is local only, and raw inputs are never published.
"""

import datetime as dt
import hashlib
import json
import os
import shutil
import stat
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

ENV_ARCHIVE = "PACKBUILD_ARCHIVE"  # not PLACEWISE_*: placewise's config loader rejects unknown ones
PAGES = "pages"  # kind of an input that is a folder of service pages
FILE = "file"
_DATE_LEN = len("YYYY-MM-DD")
_CHUNK = 1 << 20


def root():
    """The archive folder from $PACKBUILD_ARCHIVE, or None: archive mode is off."""
    env = os.environ.get(ENV_ARCHIVE)
    return Path(env).expanduser() if env else None


def today():
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


@dataclass(frozen=True)
class Located:
    """Where an input sits in the archive, below `<source>/<retrieved>/`."""

    source: str
    download: str
    file: str  # "<download>/<name>", a relative path
    licence_id: str | None = None  # default: the registry's

    @property
    def licence(self):
        from .sources import SOURCES

        return self.licence_id or SOURCES[self.source].licence


def locate(url, source=None, name=None):
    """The registry's source and download for `url` (an exact download URL, or one below a download
    that ends in "/"), and the input's file path. `source` settles a URL two sources list (StatCan's
    map service); `name` replaces the URL's file name (a service layer's page folder). A URL the
    registry doesn't list is a ValueError: every archived input must be registered."""
    from .sources import SOURCES

    found = []
    for sid, s in SOURCES.items():
        if source is not None and sid != source:
            continue
        for key, link in s.downloads.items():
            if link == url:
                found.append((sid, key, ""))
            elif link.endswith("/") and url.startswith(link):
                found.append((sid, key, url[len(link) :]))
    exact = [f for f in found if not f[2]]
    found = exact or found
    if not found:
        raise ValueError(
            f"{url} is not a download of {'source ' + repr(source) if source else 'any source'} in the "
            "registry (src/placewise/sources/*.json); archive mode keeps registered inputs only"
        )
    if len({(sid, key) for sid, key, _ in found}) > 1:
        names = ", ".join(sorted(f"{sid}.{key}" for sid, key, _ in found))
        raise ValueError(f"{url} is listed by several sources ({names}); pass source=")
    sid, key, rest = found[0]
    if name is None:
        name = rest or Path(urllib.parse.urlparse(url).path).name or key
    return Located(sid, key, f"{key}/{name}")


def path(archive, source, retrieved, file):
    return Path(archive) / source / retrieved / file


def sidecar(path_):
    path_ = Path(path_)
    return path_.with_name(path_.name + ".json")


def copies(archive, source, file):
    """{retrieved: path} of the complete archived copies of an input (its sidecar exists)."""
    out = {}
    base = Path(archive) / source
    if not base.is_dir():
        return out
    for day in sorted(base.iterdir()):
        candidate = day / file
        if len(day.name) == _DATE_LEN and candidate.exists() and sidecar(candidate).exists():
            out[day.name] = candidate
    return out


def find(archive, located):
    """The archived copy a build should read: the lockfile's, if archived, else the newest; or None."""
    from . import lockfile

    have = copies(archive, located.source, located.file)
    if not have:
        return None
    pinned = lockfile.pinned(located.source, located.file)
    return have.get(pinned) or have[max(have)]


def store(url, source=None, refresh=False, timeout=60, located=None):
    """The archived copy of `url`, downloading it into today's folder first if there is none (or
    with `refresh`). `located` (a lockfile entry's) replaces the registry lookup."""
    from .fetch import download

    archive = root()
    if archive is None:
        raise RuntimeError(f"archive mode is off: set ${ENV_ARCHIVE}")
    located = located or locate(url, source)
    if not refresh and (found := find(archive, located)) is not None:
        return found
    target = path(archive, located.source, today(), located.file)
    for f in (target, sidecar(target)):  # downloaded again on the same day: the new bytes replace it
        if f.exists():
            _writable(f)
    meta = download(url, target, timeout=timeout)
    annotate(target, located, meta)
    return target


def page_folder(url, name, source=None, refresh=False):
    """For a service input (a folder of pages named `name`, from the service or layer `url`):
    (its archived folder, or None if it must be downloaded; the folder to download it into, today's;
    its Located)."""
    archive = root()
    located = locate(url, source, name=name)
    if not refresh and (found := find(archive, located)) is not None:
        return found, found.parent, located
    target = path(archive, located.source, today(), located.file)
    for f in (target, sidecar(target)):
        if f.exists():
            _writable(f)
    return None, target.parent, located


def annotate(target, located, meta=None):
    """Add source, download, file and licence to an archived input's sidecar, and make the input
    read-only."""
    side = sidecar(target)
    meta = dict(meta if meta is not None else json.loads(side.read_text()))
    kind = PAGES if Path(target).is_dir() else FILE
    meta.update(source=located.source, download=located.download, file=located.file, kind=kind)
    meta["licence"] = located.licence
    if side.exists():
        _writable(side)
    side.write_text(json.dumps(meta, indent=2) + "\n")
    protect(target)
    protect(side)
    return meta


def link(archived, dest):
    """Place `archived` at `dest` (a hard link, else a copy) with a copy of its sidecar; returns
    dest. Deleting dest leaves the archived bytes alone."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    for src, dst in ((archived, dest), (sidecar(archived), sidecar(dest))):
        if dst.exists() or dst.is_symlink():
            if dst.exists() and os.path.samefile(src, dst):
                continue
            dst.unlink()
        try:
            os.link(src, dst)
        except OSError:  # another file system, or no hard links there
            shutil.copyfile(src, dst)
    return dest


def contains(path_):
    """Whether `path_` is the archive or inside it (archive mode on)."""
    archive = root()
    if archive is None:
        return False
    archive, full = Path(archive).resolve(), Path(path_).resolve()
    return full == archive or archive in full.parents


def digest(path_):
    """(sha256, size) of an archived input: a file's bytes, or a page folder's pages in order (what
    packbuild.arcgis, sources.parks._rest and localnames.sources.wikidata record)."""
    path_ = Path(path_)
    h, size = hashlib.sha256(), 0
    # pages are ArcGIS JSON answers, or QLever TSV answers (packbuild.localnames.sources.wikidata)
    files = sorted([*path_.glob("page-*.json"), *path_.glob("page-*.tsv")]) if path_.is_dir() else [path_]
    for f in files:
        with f.open("rb") as fh:
            while chunk := fh.read(_CHUNK):
                h.update(chunk)
                size += len(chunk)
    return h.hexdigest(), size


def inputs(archive):
    """Every archived input: [(source, retrieved, file, sidecar dict)], sorted."""
    out = []
    archive = Path(archive)
    if not archive.is_dir():
        return out
    for side in sorted(archive.glob("*/*/**/*.json")):
        source, retrieved = side.relative_to(archive).parts[:2]
        # a sidecar sits beside its input (a data file or a page folder); pages have none
        if len(retrieved) != _DATE_LEN or not side.with_name(side.name.removesuffix(".json")).exists():
            continue
        meta = _meta(side)
        if meta is None or meta.get("source") != source or "sha256" not in meta or "file" not in meta:
            continue
        out.append((source, retrieved, meta["file"], meta))
    return out


def _meta(side):
    try:
        meta = json.loads(side.read_text())
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def protect(path_):
    """Make an archived file, or a page folder's pages, read-only, and the folder one that others
    can read (a fetch gathers pages in a `mkdtemp` folder, which is private to its user)."""
    path_ = Path(path_)
    if path_.is_dir():
        path_.chmod(path_.stat().st_mode | 0o055)
    for f in [*path_.rglob("*")] if path_.is_dir() else [path_]:
        if f.is_file():
            f.chmod(f.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def _writable(path_):
    path_ = Path(path_)
    for f in [path_, *path_.rglob("*")] if path_.is_dir() else [path_]:
        if f.is_file():
            f.chmod(f.stat().st_mode | stat.S_IWUSR)
