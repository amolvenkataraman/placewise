"""Where copies of a data release are: the `mirrors` list of its index-v3.json, which beside each
pack's sha256 makes the index the release's mirror list (docs/self-hosting.md)."""

from urllib.parse import urlsplit

from placewise.constants.store import RELEASE_URL

from .build_manifest import DATA_REPO


def release_mirrors(version, extra=(), repo=DATA_REPO):
    """The `mirrors` of release `version`'s index: its own page on GitHub (unlike the `latest` URL
    clients read the index from, it still serves these files after the next release), then `extra`,
    base URLs in which {version} stands for the version."""
    urls = [RELEASE_URL.format(repo=repo, tag=version)]
    for url in extra:
        url = url.replace("{version}", version)
        if urlsplit(url).scheme not in ("https", "http"):
            raise ValueError(f"mirror {url!r} must be an http(s) URL: the index is published")
        urls.append(url if url.endswith("/") else f"{url}/")
    return tuple(dict.fromkeys(urls))
