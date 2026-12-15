"""Headless-browser downloads for hosts that refuse scripts, into the raw archive.

Some hosts serve their files only to a browser: a page whose JavaScript sets a cookie, a form, a
link that only works from its own page. This package drives a headless Chromium (Playwright) to
get those files with no clicking by hand, and stores each one exactly as packbuild.archive stores
an HTTP download: `<archive>/<source>/<retrieved>/<file>` with its sidecar, read-only, so
`python -m packbuild.sources fetch` checks its hash against sources.lock.json and `lock` records it
like any other input.

What to fetch is metadata, kept apart from how: the source registry
(src/placewise/sources/*.json) gives the URL and licence, and the lockfile entry gives the file,
its hash and the recipe it needs, as `"fetch": {"method": "browser", "recipe": "<name>", ...}` (the
other keys are the recipe's arguments). How to get past one site's pages is a recipe: a module of
this package with `download(session, url, dest, **args)` (RECIPES).

Manners: the browser's own user agent with `placewise-build` appended, at least DELAY seconds
between requests to a host, and no attempt at a human check. A CAPTCHA or "verify you are human"
widget stops the download with HumanChallengeError, a refusal (HTTP 4xx/5xx) with RefusedError; either way
`fetch` reports the input as failed and a person downloads it by hand (`sources add`).

Playwright is not a dependency of placewise: it is the optional `browser` dependency group.
Install it, and the browser, without root:

    uv sync --group browser
    uv run playwright install chromium     # into ~/.cache/ms-playwright
"""

import contextlib
import hashlib
import importlib
import logging
import os
import time
import urllib.parse
from pathlib import Path

from .. import archive
from ..fetch import USER_AGENT

METHOD = "browser"
RECIPES = {  # recipe name -> module (one per site)
    "datagovin": "packbuild.browser.datagovin",
    "statcan": "packbuild.browser.statcan",
    "tgos": "packbuild.browser.tgos",
}
DELAY = 5.0  # seconds between two requests to one host
TIMEOUT = 120  # seconds for a page to load or a download to start
INSTALL = "uv sync --group browser && uv run playwright install chromium"
# frames of human checks: never clicked, never solved
CHALLENGE_FRAMES = ("challenges.cloudflare.com", "hcaptcha.com", "google.com/recaptcha", "recaptcha.net")
_CHUNK = 1 << 20
log = logging.getLogger(__name__)


class HumanChallengeError(RuntimeError):
    """The host asks a human to prove they are one; the recipe stops there."""


class RefusedError(RuntimeError):
    """The host answered with an error, or started no download."""


def store(entry, root, timeout=TIMEOUT):
    """Download a lockfile entry whose `fetch` names a browser recipe into today's folder of the
    archive at `root`, with its sidecar (the recipe in `fetch`); returns the archived path."""
    recipe = dict(entry.get("fetch") or {})
    if recipe.pop("method", None) != METHOD:
        raise ValueError(f"{entry['source']} {entry['file']}: not a browser download")
    name = recipe.pop("recipe")
    module = recipe_module(name)
    located = archive.Located(entry["source"], entry["download"], entry["file"], entry.get("licence"))
    target = archive.path(root, located.source, archive.today(), located.file)
    target.parent.mkdir(parents=True, exist_ok=True)
    for f in (target, archive.sidecar(target)):  # downloaded again on the same day: replaced
        if f.exists():
            archive._writable(f)
    partial = target.with_name(target.name + ".part")
    try:
        with Session(timeout=timeout) as session:
            try:
                module.download(session, entry["url"], partial, **recipe)
            except (HumanChallengeError, RefusedError):
                raise
            except Exception as err:  # Playwright's own errors: a page that never loaded, a timeout
                raise RefusedError(f"{type(err).__name__}: {str(err).splitlines()[0]}") from err
        sha, size = _digest(partial)
        os.replace(partial, target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    meta = {
        "url": entry["url"],
        "sha256": sha,
        "size": size,
        "retrieved": archive.today(),
        "fetch": {"method": METHOD, "recipe": name, **recipe},
    }
    archive.annotate(target, located, meta)
    return target


def follow(session, url, dest, page):
    """Open `page` and download `url` by clicking the page's link to it, so the request carries
    the page as its referrer, as a person's would; asked for from the page if no link names it."""
    session.visit(page)
    links = session.page.locator("a[href]")
    for i in range(links.count()):
        href = links.nth(i).get_attribute("href") or ""
        if urllib.parse.unquote(urllib.parse.urljoin(session.page.url, href)) == urllib.parse.unquote(url):
            return session.download(url, dest, link=f"a[href={_quote(href)}]")
    return session.download(url, dest)


def _quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def recipe_module(name):
    try:
        return importlib.import_module(RECIPES[name])
    except KeyError:
        known = sorted(RECIPES)
        raise ValueError(f"no browser recipe {name!r} (packbuild.browser.RECIPES: {known})") from None


def _digest(path):
    h, size = hashlib.sha256(), 0
    with Path(path).open("rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


class Session:
    """One headless Chromium with one page, polite to every host; use as a context manager."""

    def __init__(self, timeout=TIMEOUT, delay=DELAY):
        self.timeout, self.delay = timeout, delay
        self._last = {}  # host -> monotonic time of the last request

    def __enter__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError(f"browser downloads need Playwright and Chromium: {INSTALL}") from None
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=True)
        except Exception as err:  # the browser binary is missing
            self._pw.stop()
            raise RuntimeError(f"cannot start Chromium ({err}): {INSTALL}") from None
        probe = self._browser.new_page()
        native = probe.evaluate("navigator.userAgent")
        probe.close()
        self.user_agent = f"{native} {USER_AGENT}"  # honest: what the browser is, and who drives it
        self._context = self._browser.new_context(user_agent=self.user_agent, accept_downloads=True)
        self._context.set_default_timeout(self.timeout * 1000)
        self.page = self._context.new_page()
        return self

    def __exit__(self, *exc):
        self._context.close()
        self._browser.close()
        self._pw.stop()

    def _wait(self, url):
        host = urllib.parse.urlsplit(url).netloc
        if host in self._last:
            pause = self.delay - (time.monotonic() - self._last[host])
            if pause > 0:
                time.sleep(pause)
        self._last[host] = time.monotonic()

    def visit(self, url):
        """Open a page (and let its scripts run); HumanChallengeError or RefusedError if it is not served."""
        self._wait(url)
        log.info("browser: open %s", url)
        response = self.page.goto(url, wait_until="load")
        self._settle()
        self.check(response)
        return self.page

    def _settle(self):
        with contextlib.suppress(Exception):  # pages that keep polling never go idle
            self.page.wait_for_load_state("networkidle", timeout=15000)

    def check(self, response=None):
        """HumanChallengeError when the page shows a human check, RefusedError when it was an error."""
        frames = [f.url for f in self.page.frames]
        mitigated = response is not None and response.headers.get("cf-mitigated") == "challenge"
        # a check widget on a page served normally (a feedback form's reCAPTCHA) gates nothing
        refused = response is None or response.status >= 400
        if mitigated or (refused and any(c in f for f in frames for c in CHALLENGE_FRAMES)):
            raise HumanChallengeError(
                f"{_host(self.page.url)} shows a human check ({self.page.title()!r}); not solved by "
                "design: download it in a browser and archive it with python -m packbuild.sources add"
            )
        if response is not None and response.status >= 400:
            raise RefusedError(f"{_host(response.url)} answered HTTP {response.status} to {response.url}")

    def download(self, url, dest, link=None):
        """Save the file `url` to `dest` as the current page would download it: by clicking `link`
        (a selector on the page), else a link to `url` added to the page. Waits for the download to
        start, or raises RefusedError (an error answer, or nothing) or HumanChallengeError."""
        self._wait(url)
        started, answers = [], []
        want = _same_url(url)

        def on_response(r):
            if _same_url(r.url) == want:
                answers.append(r)

        def on_page(page):  # a link that opens a new tab
            page.on("download", started.append)

        self.page.on("download", started.append)
        self._context.on("page", on_page)
        self._context.on("response", on_response)
        try:
            if link:
                self.page.click(link)
            else:
                self.page.evaluate(_CLICK, url)
            deadline = time.monotonic() + self.timeout
            while not started and time.monotonic() < deadline:
                if any(r.status >= 400 for r in answers):
                    break
                self.page.wait_for_timeout(500)
        finally:
            self.page.remove_listener("download", started.append)
            self._context.remove_listener("page", on_page)
            self._context.remove_listener("response", on_response)
        for page in self._context.pages:  # a link may open the error in a new tab
            if page is not self.page:
                page.close()
        bad = [r for r in answers if r.status >= 400]  # an error page is "downloaded" too
        if bad and bad[-1].headers.get("cf-mitigated") == "challenge":
            raise HumanChallengeError(f"{_host(url)} answers {url} with a human check")
        if bad:
            for d in started:
                d.cancel()
            raise RefusedError(f"{_host(url)} answered HTTP {bad[-1].status} to {url} (in a browser)")
        if not started:
            raise RefusedError(f"no download of {url} started within {self.timeout} s")
        download = started[0]
        log.info("browser: downloading %s", download.url)
        if failure := download.failure():
            raise RefusedError(f"download of {url} failed: {failure}")
        download.save_as(dest)
        return Path(dest)


# a navigation, not <a download>: an error answer then shows as a response instead of a canceled
# download, and a file (an attachment, or anything a browser can't show) still downloads
_CLICK = """url => {
    const a = document.createElement('a');
    a.href = url;
    document.body.appendChild(a);
    a.click();
    a.remove();
}"""


def _same_url(url):
    return urllib.parse.unquote(url)


def _host(url):
    return urllib.parse.urlsplit(url).netloc
