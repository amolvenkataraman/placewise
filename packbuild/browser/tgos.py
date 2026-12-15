"""Taiwan's open data files on TGOS (www.tgos.tw), listed by data.gov.tw.

data.gov.tw's dataset page links each file on TGOS; the recipe opens that page (`page`, the
lockfile's recipe argument, e.g. https://data.gov.tw/dataset/7441) and clicks the link to the
file's URL, so the request carries the page as its referrer, as a person's would. On 2026-12-15
TGOS answered HTTP 403 to every request from the build machine, its home page included and in this
browser too (a refusal of the network, not a browser check): RefusedError, and a download by hand from a
network TGOS serves.
"""

from . import follow


def download(session, url, dest, page):
    return follow(session, url, dest, page)
