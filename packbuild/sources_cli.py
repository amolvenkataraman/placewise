"""`python -m packbuild.sources`: fill the raw archive from the lockfile, and lock what it holds.

    fetch --all | SOURCE ...       every lockfile input (or those of the sources named) into the
                                   archive, each checked against the lockfile's SHA-256
    lock [--refresh] [SOURCE ...]  write sources.lock.json from the archive: new inputs are added,
                                   locked ones keep their copy unless --refresh (all, or the
                                   sources named) moves them to the newest; registry downloads with
                                   no copy are listed with archived false
    add SOURCE DOWNLOAD FILE       put a file downloaded by hand into the archive with its sidecar
                                   (hosts whose human check stops packbuild.browser too)
    check                          placewise-data's research records against the registry, the
                                   licence gate and the lockfile (packbuild.research); no archive

The archive is $PACKBUILD_ARCHIVE or --archive (packbuild.archive); the lockfile is placewise-data's
sources.lock.json, $PACKBUILD_LOCKFILE or --lockfile (packbuild.lockfile). Nothing is uploaded:
the archive stays on this machine.
"""

import argparse
import logging
import os
import shutil
import sys
import urllib.error
from pathlib import Path

from . import archive, lockfile

OK, FETCHED, NEW = "ok", "fetched", "new"
CHANGED, CORRUPT, FAILED = "changed", "corrupt", "failed"
ERRORS = (CHANGED, CORRUPT, FAILED)
NOT_ARCHIVED = (
    "not archived: no copy yet (python -m packbuild.sources fetch, or download it by hand and "
    "python -m packbuild.sources add)"
)
MARK_BEGIN, MARK_END = "<!-- lock:begin -->", "<!-- lock:end -->"
log = logging.getLogger(__name__)


# --- fetch ---


def fetch_all(entries, root, only=None):
    """[(entry, status, detail)] for each lockfile entry (of the sources in `only`), fetching into
    the archive at `root` what it lacks. Statuses: ok (an archived copy has the locked hash),
    fetched (downloaded now, the locked hash; with a headless browser when the entry's `fetch`
    names a packbuild.browser recipe), new (downloaded now, nothing locked to compare),
    changed (downloaded now, another hash: kept beside the others for review), corrupt (the locked
    copy's bytes no longer match), failed (the download failed)."""
    out = []
    for e in entries:
        if only and e["source"] not in only:
            continue
        out.append((e, *_fetch_one(e, root)))
    return out


def _fetch_one(e, root):
    have = archive.copies(root, e["source"], e["file"])
    want = e.get("sha256")
    if want:
        locked = have.get(e["retrieved"])
        if locked is not None and archive.digest(locked)[0] != want:
            return CORRUPT, f"{locked}: SHA-256 differs from the lockfile"
        for _, copy in sorted(have.items(), reverse=True):
            if copy == locked or archive.digest(copy)[0] == want:
                return OK, str(copy)
    try:
        got = _download(e, root)
    except (OSError, ValueError, RuntimeError, urllib.error.URLError) as err:
        return FAILED, f"{type(err).__name__}: {err}"
    sha, _ = archive.digest(got)
    if not want:
        return NEW, f"{got} (nothing locked; review it and run lock)"
    return (FETCHED, str(got)) if sha == want else (CHANGED, f"{got}: SHA-256 {sha}, locked {want}")


def _download(e, root):
    os.environ[archive.ENV_ARCHIVE] = str(root)
    if (e.get("fetch") or {}).get("method") == "browser":  # a host that refuses scripts
        from . import browser

        return browser.store(e, root)
    if e["kind"] == archive.FILE:
        located = archive.Located(e["source"], e["download"], e["file"], e["licence"])
        return archive.store(e["url"], refresh=True, timeout=900, located=located)
    recipe = dict(e.get("fetch") or {})
    method = recipe.pop("method", None)
    if method == "arcgis-layer":
        from . import arcgis

        service, layer = recipe.pop("service"), recipe.pop("layer")
        return arcgis.fetch_layer(service, layer, root, refresh=True, source=e["source"], **recipe)
    if method == "arcgis-query":
        from .sources.parks import _rest

        layer_url, where, name = recipe.pop("url"), recipe.pop("where"), recipe.pop("name")
        return _rest.fetch_query(layer_url, where, root, name, refresh=True, source=e["source"], **recipe)
    if method == "wikidata-values":  # items named one by one (packbuild.localnames.sources.wikidata)
        from .localnames.sources import wikidata

        return wikidata.refetch(e, root)
    raise ValueError(f"{e['source']} {e['file']}: no way to fetch kind {e['kind']!r} (fetch: {method!r})")


# --- lock ---


def lock(entries, root, refresh=False, only=None, registry=None):
    """(new entries, report lines) from the archive at `root`. Inputs the lockfile lacks are added
    from their newest copy; a locked input keeps its copy (while it is archived) unless `refresh`
    (True: every source; or a set of source ids) moves it to the newest. Every registry download no
    input covers is listed with archived false. Entries of the archive's sources not in the
    registry are kept, and reported."""
    if registry is None:
        from .sources import SOURCES

        registry = SOURCES
    old = {(e["source"], e["file"]): e for e in entries}
    copies = {}
    for source, retrieved, file, meta in archive.inputs(root):
        copies.setdefault((source, file), {})[retrieved] = meta
    report, new = [], {}
    for key, dated in sorted(copies.items()):
        source, file = key
        prev = old.get(key)
        moving = refresh is True or (refresh and source in refresh)
        if prev and prev.get("archived") and prev["retrieved"] in dated and not moving:
            day = prev["retrieved"]
        else:
            day = max(dated)
        entry = _entry(source, day, dated[day], registry, prev)
        new[key] = entry
        if prev is None:
            report.append(f"added    {source} {file} ({day})")
        elif prev.get("sha256") != entry["sha256"]:
            report.append(f"changed  {source} {file}: {prev.get('sha256')} -> {entry['sha256']} ({day})")
        elif prev.get("retrieved") != day:
            report.append(f"same     {source} {file}: same bytes, retrieved {day}")
        newest = dated[max(dated)]
        if day != max(dated) and newest["sha256"] != entry["sha256"]:  # waits for --refresh
            report.append(f"newer    {source} {file}: {max(dated)} has other bytes (lock --refresh {source})")
    for key, prev in old.items():
        if key not in new:
            if prev.get("archived"):
                report.append(f"missing  {key[0]} {key[1]}: locked but not in this archive (kept)")
            new[key] = prev
    covered = {(e["source"], e["download"]) for e in new.values()}
    for sid, s in registry.items():
        for download, link in s.downloads.items():
            if (sid, download) in covered:
                continue
            name = link.rstrip("/").rsplit("/", 1)[-1].split("?", 1)[0] or download
            entry = {
                "source": sid, "download": download, "file": f"{download}/{name}",
                "kind": archive.PAGES if download == "service" else archive.FILE, "url": link,
                "sha256": None, "size": None, "retrieved": None, "licence": s.licence,
                "archived": False, "note": NOT_ARCHIVED,
            }  # fmt: skip
            new[(sid, entry["file"])] = entry
            report.append(f"unarchived {sid} {download}: {link}")
    for sid, file in new:
        if sid not in registry:
            report.append(f"unknown  {sid} {file}: source not in the registry")
    return sorted(new.values(), key=lambda e: (e["source"], e["file"])), report


def _entry(source, day, meta, registry, prev):
    entry = {
        "source": source,
        "download": meta["download"],
        "file": meta["file"],
        "kind": meta.get("kind", archive.FILE),
        "url": meta["url"],
        "sha256": meta["sha256"],
        "size": meta["size"],
        "retrieved": day,
        "licence": registry[source].licence if source in registry else meta.get("licence"),
        "archived": True,
    }
    if meta.get("fetch"):
        entry["fetch"] = meta["fetch"]
    elif (prev or {}).get("fetch", {}).get("method") == "browser":  # still how to fetch it again
        entry["fetch"] = prev["fetch"]
    if meta.get("manual"):
        entry["manual"] = True
    for k, v in (prev or {}).items():  # a reviewer's notes survive a refresh
        if k in entry or k in ("fetch", "manual") or (k == "note" and not prev.get("archived")):
            continue
        entry[k] = v
    return entry


def research_table(entries):
    """The Markdown table of a source's lockfile entries, for its research doc."""
    lines = [
        MARK_BEGIN,
        "Generated from `sources.lock.json` by `python -m packbuild.sources lock`; do not edit.",
        "",
        "| File | Retrieved | Size (bytes) | SHA-256 | Archived |",
        "|---|---|---|---|---|",
    ]
    for e in entries:
        size = f"{e['size']:,}" if e.get("size") is not None else "-"
        sha = f"`{e['sha256']}`" if e.get("sha256") else "-"
        archived = "yes" if e.get("archived") else "no"
        lines.append(f"| `{e['file']}` | {e.get('retrieved') or '-'} | {size} | {sha} | {archived} |")
    lines.append(MARK_END)
    return "\n".join(lines)


def write_research_tables(entries, folder):
    """Rewrite the generated block of every research/sources/<id>.md that has the markers; returns
    the docs changed."""
    changed = []
    by_source = {}
    for e in entries:
        by_source.setdefault(e["source"], []).append(e)
    for source, rows in sorted(by_source.items()):
        doc = Path(folder) / f"{source}.md"
        if not doc.exists():
            continue
        text = doc.read_text(encoding="utf-8")
        if MARK_BEGIN not in text or MARK_END not in text:
            continue
        head, rest = text.split(MARK_BEGIN, 1)
        _, tail = rest.split(MARK_END, 1)
        updated = head + research_table(rows) + tail
        if updated != text:
            doc.write_text(updated, encoding="utf-8")
            changed.append(doc)
    return changed


# --- add ---


def add(source, download, file, root, url=None, name=None, registry=None):
    """Copy a file downloaded by hand into the archive (today's folder) with its sidecar; returns
    the archived path. `url` defaults to the registry's download URL (required for a download that
    is a URL prefix)."""
    if registry is None:
        from .sources import SOURCES

        registry = SOURCES
    file = Path(file)
    try:
        link = registry[source].downloads[download]
    except KeyError:
        raise KeyError(f"no download {download!r} of source {source!r} in the registry") from None
    if link.endswith("/") and url is None:
        raise ValueError(f"{source}.{download} is a URL prefix: pass the file's own --url")
    url = url or link
    located = archive.locate(url, source, name=name)
    target = archive.path(root, source, archive.today(), located.file)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        archive._writable(target)
    shutil.copyfile(file, target)
    sha, size = archive.digest(target)
    meta = {"url": url, "sha256": sha, "size": size, "retrieved": archive.today(), "manual": True}
    archive.annotate(target, located, meta)
    return target


# --- command line ---


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.sources", description=__doc__.split("\n\n")[0])
    parser.add_argument("--archive", type=Path, help=f"the raw archive (default ${archive.ENV_ARCHIVE})")
    parser.add_argument("--lockfile", type=Path, help="sources.lock.json (default: placewise-data's)")
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="fill the archive from the lockfile, checking every hash")
    f.add_argument("--all", action="store_true", help="every input of the lockfile")
    f.add_argument("sources", nargs="*", help="only these source ids")
    lk = sub.add_parser("lock", help="write the lockfile from the archive")
    lk.add_argument("--refresh", action="store_true", help="move locked inputs to their newest copy")
    lk.add_argument("sources", nargs="*", help="with --refresh: only these source ids")
    lk.add_argument("--research", type=Path, help="research/sources folder (default: beside the lockfile)")
    a = sub.add_parser("add", help="archive a file downloaded by hand")
    a.add_argument("source")
    a.add_argument("download")
    a.add_argument("file", type=Path)
    a.add_argument("--url", help="the URL it was downloaded from (default: the registry's)")
    sub.add_parser("check", help="check placewise-data's research records and licence analyses")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    path = args.lockfile or lockfile.default_path()
    if args.command == "check":
        from . import research

        problems = research.check(path.parent, entries=lockfile.load(path))
        print("\n".join(problems) or f"{path.parent}: research records agree with the registry and lockfile")
        return 1 if problems else 0
    root = args.archive or archive.root()
    if root is None:
        parser.error(f"no archive: pass --archive or set ${archive.ENV_ARCHIVE}")
    root = Path(root).expanduser()
    os.environ[archive.ENV_ARCHIVE] = str(root)
    if args.lockfile:
        os.environ[lockfile.ENV_LOCKFILE] = str(args.lockfile)
    if args.command == "fetch":
        if not args.all and not args.sources:
            parser.error("fetch: name sources, or --all")
        results = fetch_all(lockfile.load(path), root, only=set(args.sources) or None)
        return _print_fetch(results)
    if args.command == "lock":
        refresh = (set(args.sources) or True) if args.refresh else False
        entries, report = lock(lockfile.load(path), root, refresh=refresh)
        lockfile.dump(entries, path)
        research = args.research or path.parent / "research" / "sources"
        docs = write_research_tables(entries, research) if research.is_dir() else []
        print("\n".join(report) or "no changes")
        print(f"wrote {path} ({len(entries)} inputs, {sum(e['archived'] for e in entries)} archived)")
        for doc in docs:
            print(f"updated {doc}")
        return 0
    target = add(args.source, args.download, args.file, root, url=args.url)
    print(f"archived {target}; now run lock")
    return 0


def _print_fetch(results):
    counts = {}
    for e, status, detail in results:
        counts[status] = counts.get(status, 0) + 1
        print(f"{status:8} {e['source']} {e['file']}: {detail}")
        if status == FAILED:
            print(f"         download {e['url']} by hand, then: python -m packbuild.sources add "
                  f"{e['source']} {e['download']} <file>")  # fmt: skip
    print(", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "nothing to fetch")
    return 1 if any(s in ERRORS for _, s, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
