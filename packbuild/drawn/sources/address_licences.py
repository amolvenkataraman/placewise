"""The licence verdict on each of Overture's address datasets (packbuild.drawn.licences).

Overture names a dataset by its region ("de/nw/statewide", most from OpenAddresses) and gives a licence id;
"LicenseRef-Proprietary" covers everything from a plain attribution licence to a field-of-use limit, so
those are listed one by one with the publisher's terms as Overture's attribution page and the publishers
state them. A dataset not listed is judged by its licence alone, and an unknown licence is never usable.
"""

from .licences import ANALYSIS, REFUSED, USABLE, Verdict

# licences stated by id whose analysis is accepted
ACCEPTED = {
    "CC0-1.0": "CC0 1.0: accepted analysis",
    "CC-BY-4.0": "CC BY 4.0: accepted analysis; credit the publisher named by Overture's attribution page",
    "DL-DE-BY-2.0": "accepted analysis; credit the state's survey office as it asks",
    "etalab-2.0": "accepted analysis; credit the producer and the date of the last update",
    "PDDL-1.0": "accepted analysis",
}
BY_LICENCE = {
    "DL-DE-ZERO-2.0": Verdict(
        ANALYSIS, "DL-DE-ZERO-2.0", "a dedication without conditions; no analysis in research/licences yet"
    ),
    "LicenseRef-Public-Domain-PL-Geodesy-Law": Verdict(
        ANALYSIS, "LicenseRef-Public-Domain-PL-Geodesy-Law",
        "Polish geodesy law: no conditions on access and use; no analysis of the statute yet",
    ),
    "LicenseRef-Public-Domain-US": Verdict(
        ANALYSIS, "LicenseRef-Public-Domain-US",
        "National Address Database: its own usage licence, and state data under each state's terms",
    ),
    "LicenseRef-Public-Domain-US-CA-Law": Verdict(
        ANALYSIS, "LicenseRef-Public-Domain-US-CA-Law",
        "public domain by judicial interpretation of the Public Records Act; no analysis yet",
    ),
    "LicenseRef-Public-Domain-US-FL-Law": Verdict(
        ANALYSIS, "LicenseRef-Public-Domain-US-FL-Law", "public domain by judicial decision; no analysis yet"
    ),
}  # fmt: skip


def _terms(why):
    return Verdict(ANALYSIS, "LicenseRef-Proprietary", why)


def _refused(why):
    return Verdict(REFUSED, "LicenseRef-Proprietary", why)


# by the dataset's prefix, longest first; these win over the stated licence
BY_DATASET = {
    "ca/countrywide": Verdict(
        USABLE, "LicenseRef-StatCan-Open-Licence", "National Address Register: accepted analysis"
    ),
    "ca/yt": _terms("Open Government Licence - Yukon: not the federal licence that was analysed"),
    "au/": _terms("G-NAF end user licence: attribution, and a condition on using it for mailing"),
    "br/": _refused("Overture's page says CC0, its rows say proprietary; the distributor's record says the "
                    "licence is only implied"),
    "mx/": _terms("INEGI's free-use terms are accepted, the edition is unconfirmed: a newer one is tagged "
                  "non-commercial by its distributor"),
    "hk/": _refused("HKSAR open data terms: indemnity, refused before"),
    "sg/": _refused("Singapore Open Data Licence: indemnity, refused before"),
    "ch/": _terms("swisstopo's terms for free geodata: source must be named; no analysis yet"),
    "li/": _terms("Liechtenstein OGD v2; no analysis yet"),
    "dk/": _terms("Danish terms of use for free geographic data: credit with date; no analysis yet"),
    "ee/": _terms("Overture's page says CC0, its rows say proprietary: settle at the Land Board"),
    "fo/": _terms("Umhvørvisstovan's terms and conditions; no analysis yet"),
    "gl/": _terms("Asiaq's terms of use for geodata; no analysis yet"),
    "hr/": _terms("Croatian open licence; no analysis yet"),
    "rs/": _terms("Serbian geodetic authority's terms of use; no analysis yet"),
    "uy/": _terms("Licencia de Datos Abiertos - Uruguay; no analysis yet"),
    "pt/": Verdict(ANALYSIS, "CC-BY-4.0", "the rows say CC BY 4.0, Overture's page names INE and no licence"),
    "tw/": Verdict(USABLE, "OGDL-Taiwan-1.0", "the page links to data.gov.tw/license, Taiwan's Open "
                   "Government Data License 1.0: accepted analysis"),
    "stadfangaskr": _terms("Icelandic guidelines on reuse of public information; no analysis yet"),
    "us/mi/allegan": _refused("Allegan County's licence: limited, revocable, with field-of-use terms"),
    "us/mi/kent": _refused("the county's own licence agreement, not an open licence"),
    "us/mi/muskegon": _refused("the county's own licence agreement, not an open licence"),
    "es/": Verdict(
        ANALYSIS, "CC-BY-4.0",
        "scne.es under CC BY 4.0, but its postcodes may come from Correos, which reserves its rights in "
        "postal geography: no input until settled",
    ),
}  # fmt: skip


def judge_address(dataset, licence, resource=""):
    """The Verdict on an address dataset."""
    name = (dataset or "").casefold()
    for prefix in sorted(BY_DATASET, key=len, reverse=True):
        if name.startswith(prefix):
            return BY_DATASET[prefix]
    if licence in ACCEPTED:
        return Verdict(USABLE, licence, ACCEPTED[licence])
    if licence in BY_LICENCE:
        return BY_LICENCE[licence]
    if not licence:
        return Verdict(REFUSED, "none", "states no licence")
    return Verdict(ANALYSIS, licence, "the publisher's own terms, not read yet")
