"""Where copies of a data release are: the `mirrors` list of its index-v3.json, which beside each
pack's sha256 makes the index the release's mirror list, and `releases.json`, every release with
its schema and its index's path under a mirror's base (docs/pack-format.md, "releases.json";
docs/self-hosting.md). A mirror's base holds one directory per release, `<base>/<version>/`."""

import json
from urllib.parse import urlsplit

from placewise.constants.store import RELEASE_URL

from . import frozen
from .build_manifest import DATA_REPO
from .pack3.index import INDEX_V3_JSON
from .release_checks import version_key

RELEASES_JSON = "releases.json"
RELEASES_SCHEMA = 1
# on GitHub every release's files are under releases/download/<tag>/: that is the base
PUBLIC_BASE = "https://github.com/{repo}/releases/download/"


def releases_doc(version, previous_index=None, previous_releases=None):
    """`releases.json` for release `version`: `previous_releases` (the last release's, a document)
    with this release added; without it, the list starts from data 2026.11.1 (schema 2, its
    index.json) and the release of `previous_index` (an index-v3 document). Newest first."""
    if previous_releases is not None:
        if previous_releases.get("schema") != RELEASES_SCHEMA:
            raise ValueError(
                f"{RELEASES_JSON} of schema {previous_releases.get('schema')!r}, not {RELEASES_SCHEMA}"
            )
        listed = [dict(r) for r in previous_releases["releases"]]
    else:
        listed = [
            {"version": frozen.FROZEN_TAG, "schema": 2, "index": f"{frozen.FROZEN_TAG}/{frozen.FROZEN_INDEX}"}
        ]
        if previous_index is not None and previous_index["version"] != frozen.FROZEN_TAG:
            v = previous_index["version"]
            listed.append({"version": v, "schema": 3, "index": f"{v}/{INDEX_V3_JSON}"})
    if any(r["version"] == version for r in listed):
        raise ValueError(f"{RELEASES_JSON} already lists release {version}: a version is published once")
    listed.append({"version": version, "schema": 3, "index": f"{version}/{INDEX_V3_JSON}"})
    listed.sort(key=lambda r: version_key(r["version"]), reverse=True)
    return {"schema": RELEASES_SCHEMA, "releases": listed}


def write_releases(out_dir, doc):
    """Write `doc` as `<out_dir>/releases.json`; returns its path."""
    target = out_dir / RELEASES_JSON
    target.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return target


def release_mirrors(version, extra=(), repo=DATA_REPO):
    """The `mirrors` of release `version`'s index: its own page on GitHub (unlike the `latest` URL
    clients read the index from, it still serves these files after the next release), then `extra`,
    base URLs in which {version} stands for the version. Clients take a mirror named by a release's
    directory as the base above it, where every release's files are."""
    urls = [RELEASE_URL.format(repo=repo, tag=version)]
    for url in extra:
        url = url.replace("{version}", version)
        if urlsplit(url).scheme not in ("https", "http"):
            raise ValueError(f"mirror {url!r} must be an http(s) URL: the index is published")
        urls.append(url if url.endswith("/") else f"{url}/")
    return tuple(dict.fromkeys(urls))
