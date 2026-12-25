"""Which Overture datasets may be drawn from, by the licence each row states (its `sources`).

Three verdicts, on the licence and on who the data comes from, not on the label alone:

- `usable`: public domain or attribution, with an accepted analysis in placewise-data's
  research/licences (placewise.constants.licences);
- `analysis`: terms that may pass but have no analysis yet, or a label its upstream may contradict;
- `refused`: share-alike, field-of-use limits, indemnities, no stated licence.

Only `usable` rows are read. `python -m packbuild.drawn licences` writes the table of every dataset with
its verdict and reason, from the counts of the release.
"""

import csv
from dataclasses import dataclass

from placewise.constants import licences as gate

USABLE, ANALYSIS, REFUSED = "usable", "analysis", "refused"


@dataclass(frozen=True)
class Verdict:
    status: str
    licence: str  # the id in placewise.constants.licences, or what the source calls it
    why: str


CDLA = Verdict(
    USABLE, "CDLA-Permissive-2.0", "accepted analysis; the agreement's text must travel with the pack"
)
FOURSQUARE = Verdict(
    ANALYSIS, "Apache-2.0",
    "Apache 2.0 with Foursquare's NOTICE.txt: section 4 asks for the licence's text, the notice, a mark of "
    "changed files; attribution-like, but research/licences has no analysis",
)  # fmt: skip
SCRAPED = Verdict(
    ANALYSIS, "CC0-1.0",
    "AllThePlaces says CC0, but its own locations/licenses.py gives single spiders CC BY-SA 4.0, a "
    "non-commercial INSPIRE licence, CC BY and others; Overture's rows label them all CC0-1.0",
)  # fmt: skip
OSM = Verdict(REFUSED, "ODbL-1.0", "share-alike")

PLACES = {
    "meta": CDLA,
    "microsoft": CDLA,
    "brightquery": CDLA,
    "uberall": CDLA,
    "pinmeto": CDLA,
    "dac": CDLA,
    "krick": CDLA,
    "birdeye": CDLA,
    "renderseo": CDLA,
    "opentravel": CDLA,
    "overture": CDLA,
    "overture-signals": CDLA,
    "foursquare": FOURSQUARE,
    "alltheplaces": SCRAPED,
}
SHARE_ALIKE_MARKS = ("openstreetmap", "osm", "odbl", "-sa", "sharealike")


def judge(theme, dataset, licence, resource="", country=None):
    """The Verdict on a row's source entry."""
    text = f"{dataset} {licence}".casefold()
    if any(mark in text for mark in SHARE_ALIKE_MARKS):
        return OSM
    if theme == "places":
        known = PLACES.get(dataset.casefold())
        if known is None:
            return Verdict(REFUSED, licence or "none", "a dataset Overture's attribution page doesn't list")
        if known.licence.casefold() != (licence or "").casefold():
            return Verdict(
                REFUSED, licence or "none", f"states {licence or 'no licence'}, not {known.licence}"
            )
        return known
    from .address_licences import judge_address

    return judge_address(dataset, licence, resource)


def usable(theme, dataset, licence, resource="", also=frozenset()):
    """Whether rows of this source may be drawn from. `also`: dataset names (casefolded) in `analysis` to
    take too, once their analysis is accepted; the licence gate still has to know the licence, so naming
    one before that is an error, and a refused one stays refused."""
    verdict = judge(theme, dataset, licence, resource)
    if verdict.status == REFUSED or (verdict.status == ANALYSIS and dataset.casefold() not in also):
        return False
    gate.check(verdict.licence, dataset)  # never usable here and refused there
    return True


FIELDS = ("theme", "country", "dataset", "resource", "stated_licence", "rows", "status", "licence", "why")


def write_table(path, counts):
    """The CSV of every (theme, country, dataset, licence, resource) in `counts` {key: rows}, main
    source entries only, most rows first within each theme and country."""
    rows = []
    for (theme, country, dataset, licence, resource), n in counts.items():
        v = judge(theme, dataset, licence, resource)
        rows.append((theme, country, dataset, resource, licence, n, v.status, v.licence, v.why))
    rows.sort(key=lambda r: (r[0], r[1], -r[5], r[2:5]))
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(rows)
    return rows
