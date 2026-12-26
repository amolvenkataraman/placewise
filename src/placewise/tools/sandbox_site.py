"""python -m placewise.tools.sandbox_site: a public Sandbox's files, for a host that serves files and
nothing else (docs/deploy-cloudflare.md). The page's public build (`pnpm build:static` in
web/sandbox) reads these in place of the local server's answers; it asks nothing of a server, so
there is nothing to fetch, delete or write there.

    python -m placewise.tools.sandbox_site --packs DIR_OR_PW ... --out SITE [--web BUILD]
        [--decisions DIR] [--coverage FILE] [--packs-url URL] [--share-alike]

Under SITE:

    index.html, assets/      the page's public build, copied from --web
    sandbox/state.json       every pack ready to read (mode "static"); a share-alike pack refused
                             unless --share-alike
    sandbox/catalog.json     every pack: kind, covers, requires, size, layers, sources; and the
                             sources' registry entries (as GET /sandbox/catalog)
    packs/index.json         as GET /packs/index.json, each pack's `url` under --packs-url, with its
                             SHA-256 (the Worker serves only the files listed here)
    coverage/report.json     the coverage report: --coverage, else the newest beside the packs
    decisions/               the decision register's index.json and markdown, with --decisions
    ATTRIBUTION.md           the credit, licence and notices of every source the packs cite
    _headers                 the headers every file goes out with (Cloudflare's format): the page's
                             Content-Security-Policy, as the local server sends it

Beside SITE, `uploads.json` lists each pack file to publish: its key under the packs' base URL
(`packs/<name>/<file>`), its path here, size and SHA-256. The packs are not copied into SITE: they
are larger than a static asset may be, and go to the bucket (web/deploy/cloudflare/scripts/
upload.mjs). Only schema-3 `.pw` packs: a public site reads each pack as one file, by range. A pack
in a folder that holds the release's `index-v3.json` must be the file that index lists (size and
SHA-256), so a damaged or altered copy is never published.
"""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

from placewise.service.sandbox.coverage import check_coverage, default_coverage
from placewise.service.sandbox.decisions import check_decisions, served_name
from placewise.service.sandbox.files import page_csp
from placewise.service.sandbox.library import READY, LocalLibrary
from placewise.service.sandbox.mounts import Packs, pack_mounts, source_info

DEFAULT_PACKS_URL = "/packs/"
UPLOADS = "uploads.json"
INDEX_V3 = "index-v3.json"
_CHUNK = 1 << 20
_MARK = Path("sandbox") / "state.json"  # a folder this tool wrote, which it may write again


class SiteError(Exception):
    """What stops the site being written, said for the person running the tool."""


def pack_files(given):
    """The `.pw` files `given` names: files, and the `.pw` files directly in folders, in order."""
    out = []
    for path in map(Path, given):
        if path.is_dir():
            found = sorted(p for p in path.iterdir() if p.suffix == ".pw" and p.is_file())
            if not found:
                raise SiteError(f"no .pw pack in {path}")
            out += found
        elif path.suffix == ".pw" and path.is_file():
            out.append(path)
        else:
            raise SiteError(f"{path} is not a .pw pack or a folder of them (a public site reads schema 3)")
    return list(dict.fromkeys(out))


def check_against_index(paths, digests):
    """Raise SiteError for a pack whose folder holds an index-v3.json that lists it otherwise (its
    size or SHA-256); `digests`: {path: sha256}. A pack its folder's index doesn't list is a
    SiteError too: it isn't that release's."""
    indexes = {}
    for path in paths:
        index_file = path.parent / INDEX_V3
        if not index_file.is_file():
            continue
        if index_file not in indexes:
            doc = json.loads(index_file.read_text(encoding="utf-8"))
            indexes[index_file] = {e.get("url"): e for e in (doc.get("packs") or {}).values()}
        entry = indexes[index_file].get(path.name)
        if entry is None:
            raise SiteError(f"{path.name} isn't in {index_file}: not that release's pack")
        if entry.get("size_bytes") != path.stat().st_size or entry.get("sha256") != digests[path]:
            raise SiteError(f"{path} isn't the file {index_file} lists (its size or SHA-256 differs)")


def packs_base(url):
    """--packs-url as the prefix of a pack's URL: a path on this site (`/packs/`), or an http(s)
    address on another; always ending in `/`."""
    parts = urlsplit(url)
    if parts.scheme and parts.scheme not in ("http", "https"):
        raise SiteError(f"--packs-url must be a path or an http(s) address, not {url!r}")
    if parts.scheme and not parts.netloc:
        raise SiteError(f"--packs-url {url!r} has no host")
    if not parts.scheme and not url.startswith("/"):
        raise SiteError(f"--packs-url {url!r} must start with / (a path on this site) or https://")
    if parts.query or parts.fragment:
        raise SiteError(f"--packs-url {url!r} can't have a query or a fragment")
    return url if url.endswith("/") else url + "/"


def other_origin(base):
    """The origin of a packs base on another host, which the page's policy must let it read; None
    for a path on this site."""
    parts = urlsplit(base)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme else None


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb", buffering=0) as f:
        while chunk := f.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def headers_file(csp):
    """`_headers`: what every file goes out with, and the long cache of the build's hashed files."""
    lines = [
        "/*",
        f"  Content-Security-Policy: {csp}",
        "  X-Content-Type-Options: nosniff",
        "  Referrer-Policy: no-referrer",
        "  Cross-Origin-Opener-Policy: same-origin",
        "  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        "  Strict-Transport-Security: max-age=31536000",
        "/assets/*",
        "  Cache-Control: public, max-age=31536000, immutable",
        "/ATTRIBUTION.md",
        "  Content-Type: text/markdown; charset=utf-8",
    ]
    return "\n".join(lines) + "\n"


def attribution(source_ids):
    """ATTRIBUTION.md for the sources the site's packs cite that the registry knows."""
    from placewise import attribution as registry

    known = set(registry.load_sources())
    only = sorted(set(source_ids) & known)
    return registry.render_markdown(only=only, subject="the data packs this site serves")


def _write_json(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def _fresh(out):
    """Empty `out` for writing: a folder that doesn't exist, is empty, or was written by this tool."""
    if out.exists():
        if not out.is_dir():
            raise SiteError(f"{out} is a file")
        if any(out.iterdir()) and not (out / _MARK).is_file():
            raise SiteError(f"{out} holds files this tool didn't write; give an empty or new folder")
        shutil.rmtree(out)
    out.mkdir(parents=True)


def _release(mounts):
    """The release the packs are: the world pack's version, else the newest among them."""
    for name in ("world", "world-admin"):
        if name in mounts:
            return mounts[name][1]
    versions = sorted({version for _, version, _ in mounts.values()})
    return versions[-1] if versions else None


def build_site(
    packs, out, *, web=None, decisions=None, coverage=None, packs_url=DEFAULT_PACKS_URL, share_alike=False
):
    """Write the site to `out` (see the module's doc) and `uploads.json` beside it; returns the
    uploads document. `packs`: `.pw` files or folders of them."""
    out = Path(out)
    paths = pack_files(packs)
    base = packs_base(packs_url)
    digests = {path: sha256(path) for path in paths}
    check_against_index(paths, digests)
    mounts = pack_mounts(paths, share_alike)
    if not mounts:
        raise SiteError("no pack to serve (share-alike packs need --share-alike)")
    if web is not None and not (Path(web) / "index.html").is_file():
        raise SiteError(f"{web} has no index.html: run `pnpm build:static` in web/sandbox")
    decisions = check_decisions(decisions) if decisions is not None else None
    coverage = coverage if coverage is not None else default_coverage(paths)
    coverage = check_coverage(coverage) if coverage is not None else None
    _fresh(out)
    if web is not None:
        shutil.copytree(web, out, dirs_exist_ok=True)

    library = LocalLibrary(mounts, paths)
    catalog = library.catalog()
    state = library.state() | {"mode": "static", "release": _release(mounts)}
    for name, entry in state["packs"].items():
        entry["size"] = catalog[name]["size"]
    _write_json(out / "sandbox" / "state.json", state)
    sources = source_info(set().union(*(p["sources"] for p in catalog.values())))
    _write_json(out / "sandbox" / "catalog.json", {"packs": catalog, "sources": sources})

    index = Packs(mounts).index()
    uploads = []
    for entry in index["packs"]:
        path = mounts[entry["name"]][0]
        digest = digests[path]
        entry["url"] = f"{base}{entry['name']}/"
        entry["sha256"] = digest
        key = f"packs/{entry['name']}/{entry['file']}"
        uploads.append({"key": key, "path": str(path.resolve()), "size": entry["size"], "sha256": digest})
    _write_json(out / "packs" / "index.json", index)

    if coverage is not None:
        (out / "coverage").mkdir()
        shutil.copyfile(coverage, out / "coverage" / "report.json")
    if decisions is not None:
        (out / "decisions").mkdir()
        for path in sorted(decisions.iterdir()):
            if path.is_file() and not path.is_symlink() and served_name(path.name):
                shutil.copyfile(path, out / "decisions" / path.name)
    (out / "ATTRIBUTION.md").write_text(attribution(index["sources"]), encoding="utf-8")
    origin = other_origin(base)
    (out / "_headers").write_text(headers_file(page_csp([origin] if origin else [])), encoding="utf-8")

    doc = {
        "release": state["release"],
        "packs_url": base,
        "ready": sorted(n for n, s in state["packs"].items() if s["state"] == READY),
        "files": uploads,
    }
    _write_json(out.parent / UPLOADS, doc)
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m placewise.tools.sandbox_site", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("--packs", nargs="+", required=True, metavar="PATH", help=".pw packs or folders")
    parser.add_argument("--out", required=True, type=Path, help="the site's folder (emptied first)")
    parser.add_argument("--web", type=Path, help="the page's public build (web/sandbox/dist/static)")
    parser.add_argument("--decisions", type=Path, help="placewise-data's decisions/ folder")
    parser.add_argument("--coverage", type=Path, help="the coverage report (default: the newest beside them)")
    parser.add_argument(
        "--packs-url",
        default=DEFAULT_PACKS_URL,
        help="where the pack files are published: a path on this site (default /packs/) or an https:// base",
    )
    parser.add_argument(
        "--share-alike",
        action="store_true",
        help="publish the share-alike (-sa, ODbL) packs too: read docs/share-alike.md first",
    )
    args = parser.parse_args(argv)
    try:
        doc = build_site(
            args.packs,
            args.out,
            web=args.web,
            decisions=args.decisions,
            coverage=args.coverage,
            packs_url=args.packs_url,
            share_alike=args.share_alike,
        )
    except (SiteError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    size = sum(f["size"] for f in doc["files"])
    print(f"{args.out}: release {doc['release']}, {len(doc['files'])} packs ({size / 1e6:.1f} MB) to publish")
    print(f"{args.out.parent / UPLOADS}: what to upload under {doc['packs_url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
