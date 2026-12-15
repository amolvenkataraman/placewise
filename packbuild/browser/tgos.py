"""Taiwan's open data files on TGOS (www.tgos.tw), listed by data.gov.tw.

data.gov.tw's dataset page links each file on TGOS; the recipe opens that page (`page`, the
lockfile's recipe argument, e.g. https://data.gov.tw/dataset/7441) and clicks the link to the
file's URL, so the request carries the page as its referrer, as a person's would. On 2026-12-15
TGOS answered HTTP 403 to every request from the build machine, its home page included and in this
browser too (a refusal of the network, not a browser check): RefusedError, and a download by hand from a
network TGOS serves.
"""

from urllib.parse import unquote


def download(session, url, dest, page):
    session.visit(page)
    links = session.page.locator("a[href]")
    for i in range(links.count()):
        href = links.nth(i).get_attribute("href") or ""
        if unquote(href) == unquote(url):
            return session.download(url, dest, link=f"a[href={_quote(href)}]")
    return session.download(url, dest)  # no longer linked there: asked for from the page anyway


def _quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
