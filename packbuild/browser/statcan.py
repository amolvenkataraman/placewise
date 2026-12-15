"""Statistics Canada's boundary files (www12.statcan.gc.ca, catalogues 92-160-X and 92-179-X).

The host sits behind Cloudflare and answers scripts with a browser check (HTTP 403). The recipe
opens the boundary files' download page first, as a person would, then follows the file's link
from it. On 2026-12-15 the check was Cloudflare Turnstile's "Verify you are human" box, a human
challenge: the recipe stops there (HumanChallengeError) and the zips stay a download by hand.
"""

PAGE = "https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/boundary-limites/index2021-eng.cfm?year=21"


def download(session, url, dest, page=PAGE):
    session.visit(page)
    return session.download(url, dest)
