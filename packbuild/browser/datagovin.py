"""The Open Government Data Platform India (www.data.gov.in): resource files under GODL-India.

A resource page (https://www.data.gov.in/resource/<slug>, the lockfile's `page` argument) links
its file; the recipe opens the page and follows that link, as a person would (browser.follow).
data.gov.in may ask for a name, an e-mail address and a purpose before a download: the recipe
fills in nothing, so no download starts and it stops with RefusedError, and a person downloads
the file and archives it with `python -m packbuild.sources add`.

On 2026-12-15 the build machine (a Canadian address) could not reach the site at all: Akamai, in
front of www.data.gov.in, answered "Access Denied" (HTTP 403) to every page in this browser as to
curl, and data.gov.in and api.data.gov.in refused the connection. The Internet Archive's own
crawler got the same 403 for the LGD files (2025-06-09) and resource pages (2026-05-28).
placewise-data research/sources/lgd-directory.md, "Channels tried", has the details.
"""

from . import follow


def download(session, url, dest, page):
    return follow(session, url, dest, page)
