"""Data licences, classified by family: the licence gate (placewise#28).

A source passes when its licence's only conditions are attribution, notices or non-endorsement,
and each licence id is admitted once, by a change that adds its written analysis to placewise-data
(`research/licences/<id>.md`, whose front matter gives the same family and `verdict: accepted`;
`python -m packbuild.sources check` holds the two together):

- `public-domain` and `attribution` licences are accepted in any pack;
- `share-alike` licences (ODbL, CC BY-SA) are accepted only in share-alike packs, named `<name>-sa`
  (`constants.packs.SHARE_ALIKE_SUFFIX`; packbuild.release refuses them elsewhere);
- `non-commercial`, `no-derivatives`, `restricted` (any other condition: no redistribution,
  registration, a field of use) and `none` (unlicensed) are always refused, analysis or not.

A licence id not listed in LICENCES is refused with a message naming the analysis it lacks. Ids
are SPDX identifiers, or `LicenseRef-` for ones SPDX lacks.

Each licence also lists what a source's credit line must contain under it (`credit`), from the
"Required notice" of its analysis, where that can be checked mechanically; `credit_gaps` names what
a credit lacks, and the tests hold every registry source to it.
"""

import re
from dataclasses import dataclass

PUBLIC_DOMAIN = "public-domain"
ATTRIBUTION = "attribution"
SHARE_ALIKE_FAMILY = "share-alike"
NON_COMMERCIAL = "non-commercial"
NO_DERIVATIVES = "no-derivatives"
RESTRICTED = "restricted"
NONE = "none"
FAMILIES = (PUBLIC_DOMAIN, ATTRIBUTION, SHARE_ALIKE_FAMILY, NON_COMMERCIAL, NO_DERIVATIVES, RESTRICTED, NONE)
ACCEPTED_FAMILIES = frozenset({PUBLIC_DOMAIN, ATTRIBUTION, SHARE_ALIKE_FAMILY})
ANALYSES = "research/licences"  # in the placewise-data repository
ANALYSES_URL = "https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences"

_CHANGES = (
    "placewise selected, reprojected, simplified and combined this data with other sources; the "
    "original is at each source's website. Provided without warranty: see the licence's disclaimer "
    "and DISCLAIMER.md."
)


@dataclass(frozen=True, slots=True)
class Licence:
    id: str
    family: str
    name: str
    url: str | None  # the licence text
    notice: str | None = None  # what ATTRIBUTION.md must carry beyond each source's credit line
    # what each source's credit line must contain: (the element the analysis requires, a regex)
    credit: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if self.family not in FAMILIES:
            raise ValueError(f"{self.id}: family {self.family!r} is not one of {FAMILIES}")

    @property
    def analysis(self):
        """The analysis in placewise-data this licence's admission rests on."""
        return f"{ANALYSES}/{self.id}.md"

    @property
    def accepted(self):
        return self.family in ACCEPTED_FAMILIES

    def credit_gaps(self, credit):
        """The elements of this licence's required notice a credit line lacks ([] when it has all)."""
        return [what for what, pattern in self.credit if not re.search(pattern, credit)]


# The licence text of CLDR 49 (names in the packs) and cldr-json 49.0.0 (currency codes), with each
# release's own copyright line; the year ranges move with the pins
UNICODE_NOTICE = """\
UNICODE LICENSE V3

COPYRIGHT AND PERMISSION NOTICE

Copyright © 2001-2026 Unicode, Inc. (CLDR 49)
Copyright © 2015-2024 Unicode, Inc. (cldr-json 49.0.0)

NOTICE TO USER: Carefully read the following legal agreement. BY DOWNLOADING, INSTALLING, COPYING
OR OTHERWISE USING DATA FILES, AND/OR SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND
BY, ALL OF THE TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT DOWNLOAD,
INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.

Permission is hereby granted, free of charge, to any person obtaining a copy of data files and any
associated documentation (the "Data Files") or software and any associated documentation (the
"Software") to deal in the Data Files or Software without restriction, including without
limitation the rights to use, copy, modify, merge, publish, distribute, and/or sell copies of the
Data Files or Software, and to permit persons to whom the Data Files or Software are furnished to
do so, provided that either (a) this copyright and permission notice appear with all copies of the
Data Files or Software, or (b) this copyright and permission notice appear in associated
Documentation.

THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
PURPOSE AND NONINFRINGEMENT OF THIRD PARTY RIGHTS.

IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE BE LIABLE FOR ANY CLAIM,
OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES, OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF
USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA FILES OR SOFTWARE.

Except as contained in this notice, the name of a copyright holder shall not be used in
advertising or otherwise to promote the sale, use or other dealings in these Data Files or
Software without prior written authorization of the copyright holder."""

# section 2.1 asks for the text itself with the shared data, so ATTRIBUTION.md carries it whole
CDLA_PERMISSIVE_TEXT = """\
Community Data License Agreement - Permissive - Version 2.0

This is the Community Data License Agreement - Permissive, Version 2.0 (the "agreement"). Data
Provider(s) and Data Recipient(s) agree as follows:

1. Provision of the Data

1.1. A Data Recipient may use, modify, and share the Data made available by Data Provider(s) under
this agreement if that Data Recipient follows the terms of this agreement.

1.2. This agreement does not impose any restriction on a Data Recipient's use, modification, or
sharing of any portions of the Data that are in the public domain or that may be used, modified, or
shared under any other legal exception or limitation.

2. Conditions for Sharing Data

2.1. A Data Recipient may share Data, with or without modifications, so long as the Data Recipient
makes available the text of this agreement with the shared Data.

3. No Restrictions on Results

3.1. This agreement does not impose any restriction or obligations with respect to the use,
modification, or sharing of Results.

4. No Warranty; Limitation of Liability

4.1. All Data Recipients receive the Data subject to the following terms:

THE DATA IS PROVIDED ON AN "AS IS" BASIS, WITHOUT REPRESENTATIONS, WARRANTIES OR CONDITIONS OF ANY
KIND, EITHER EXPRESS OR IMPLIED INCLUDING, WITHOUT LIMITATION, ANY WARRANTIES OR CONDITIONS OF
TITLE, NON-INFRINGEMENT, MERCHANTABILITY OR FITNESS FOR A PARTICULAR PURPOSE.

NO DATA PROVIDER SHALL HAVE ANY LIABILITY FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY,
OR CONSEQUENTIAL DAMAGES (INCLUDING WITHOUT LIMITATION LOST PROFITS), HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR
OTHERWISE) ARISING IN ANY WAY OUT OF THE DATA OR RESULTS, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH
DAMAGES.

5. Definitions

5.1. "Data" means the material received by a Data Recipient under this agreement.

5.2. "Data Provider" means any person who is the source of Data provided under this agreement and in
reliance on a Data Recipient's agreement to its terms.

5.3. "Data Recipient" means any person who receives Data directly or indirectly from a Data Provider
and agrees to the terms of this agreement.

5.4. "Results" means any outcome obtained by computational analysis of Data, including for example
machine learning models and models' insights."""

_URL = r"https?://\S+"

# every licence with an accepted analysis in placewise-data's research/licences/
LICENCES = {
    licence.id: licence
    for licence in (
        Licence(
            "LicenseRef-public-domain", PUBLIC_DOMAIN, "Public domain (no copyright conditions)", None,
            "No conditions. Each source's record in placewise-data (research/sources/) cites its "
            "basis: a statute (17 U.S.C. 105 for US federal works) or the publisher's dedication.",
        ),
        Licence("CC0-1.0", PUBLIC_DOMAIN, "CC0 1.0 Universal", "https://creativecommons.org/publicdomain/zero/1.0/"),
        Licence(
            "PDDL-1.0", PUBLIC_DOMAIN, "Open Data Commons Public Domain Dedication and License 1.0",
            "https://opendatacommons.org/licenses/pddl/1-0/",
        ),
        Licence(
            "CC-BY-4.0", ATTRIBUTION, "Creative Commons Attribution 4.0 International",
            "https://creativecommons.org/licenses/by/4.0/", f"Changes: {_CHANGES}",
            credit=(("the licence, CC BY 4.0", r"CC BY 4\.0"),),
        ),
        Licence(
            "CC-BY-3.0-IGO", ATTRIBUTION, "Creative Commons Attribution 3.0 IGO",
            "https://creativecommons.org/licenses/by/3.0/igo/legalcode", f"Changes: {_CHANGES}",
            credit=(("the licence, CC BY 3.0 IGO", r"CC BY 3\.0 IGO"), ("the URI of the work", _URL)),
        ),
        Licence(
            "LicenseRef-CC-BY-2.5-IN", ATTRIBUTION, "Creative Commons Attribution 2.5 India",
            "https://creativecommons.org/licenses/by/2.5/in/legalcode", f"Changes: {_CHANGES}",
            credit=(("the licence, CC BY 2.5 IN", r"CC BY 2\.5 IN"),),
        ),
        Licence(
            "ODC-By-1.0", ATTRIBUTION, "Open Data Commons Attribution License 1.0",
            "https://opendatacommons.org/licenses/by/1-0/",
            "Each source's credit names the database and its URL and keeps its copyright notice.",
            credit=(("the URL of the database", _URL),),
        ),
        Licence(
            "Unicode-3.0", ATTRIBUTION, "Unicode License v3", "https://www.unicode.org/license.txt",
            UNICODE_NOTICE,
            credit=(("the release's copyright line", r"Copyright © \d{4}(-\d{4})? Unicode, Inc\."),),
        ),
        Licence(
            "OGL-UK-3.0", ATTRIBUTION, "Open Government Licence v3.0",
            "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
            "Contains public sector information licensed under the Open Government Licence v3.0 (or "
            "the attribution statement each provider specifies).",
            credit=(("the licence, Open Government Licence v3.0", r"Open Government Licence v\.?3\.0"),),
        ),
        Licence(
            "OGL-Canada-2.0", ATTRIBUTION, "Open Government Licence - Canada 2.0",
            "https://open.canada.ca/en/open-government-licence-canada",
            credit=(
                (
                    "the licence's attribution statement",
                    r"Contains information licensed under the Open Government Licence – Canada",
                ),
            ),
        ),
        Licence(
            "LicenseRef-StatCan-Open-Licence", ATTRIBUTION, "Statistics Canada Open Licence",
            "https://www.statcan.gc.ca/en/terms-conditions/open-licence",
            "Each source's credit is the licence's notice for value-added products: \"Adapted from "
            "Statistics Canada, <product>, <reference date>. This does not constitute an endorsement "
            "by Statistics Canada of this product.\"",
            credit=(
                (
                    "the Value-added Product notice",
                    r"^Adapted from Statistics Canada, .+, reference date .+\. This does not constitute an "
                    r"endorsement by Statistics Canada of this product\.",
                ),
            ),
        ),
        Licence(
            "etalab-2.0", ATTRIBUTION, "Licence Ouverte / Open Licence 2.0 (Etalab)",
            "https://www.data.gouv.fr/pages/legal/licences/etalab-2-0",
            "Each source's credit names the producer, the dataset, its URL and the date of its last "
            "update.",
            credit=(("the date of the last update", r"\b\d{4}-\d{2}-\d{2}\b"), ("the source link", _URL)),
        ),
        Licence(
            "DL-DE-BY-2.0", ATTRIBUTION, "Datenlizenz Deutschland - Namensnennung - Version 2.0",
            "https://www.govdata.de/dl-de/by-2-0",
            "Each source's credit is the provider's source note, the dataset and its URI; "
            "Daten geändert (data changed by placewise).",
            credit=(
                ("the provider's source note", r"©"),
                ("the licence mark, dl-de/by-2-0", r"dl-de/by-2-0"),
                ("the reference to the licence text", r"www\.govdata\.de/dl-de/by-2-0"),
                ("the dataset URI", r"https?://(?!www\.govdata\.de)\S+"),
                ("the note that the data was changed", r"Daten geändert"),
            ),
        ),
        Licence(
            "NLOD-2.0", ATTRIBUTION, "Norwegian Licence for Open Government Data 2.0",
            "https://data.norge.no/nlod/en/2.0", f"Changes: {_CHANGES}",
            credit=(("the licence, NLOD", r"NLOD|Norwegian [Ll]icence for Open Government [Dd]ata"),),
        ),
        Licence(
            "OGDL-Taiwan-1.0", ATTRIBUTION, "Open Government Data License, version 1.0 (Taiwan)",
            "https://data.gov.tw/license",
            "The Open Data is made available to the public under the Open Government Data License, "
            "User can make use of it when complying to the condition and obligation of its terms. "
            "(此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，"
            "使用者於遵守本條款各項規定之前提下，得利用之。)",
            credit=(
                ("the year of the release", r"\b(19|20)\d{2}\b"),
                ("the licence statement", r"Open Government Data License"),
                ("the licence URL", r"https://data\.gov\.tw/license"),
            ),
        ),
        Licence(
            "LicenseRef-GODL-India", ATTRIBUTION, "Government Open Data License - India",
            "https://www.data.gov.in/Godl",
            "Each source's credit is the licence's section 5 statement: \"<Name of Data Provider>, <Year "
            "of Publication>, <Name of Data>, <Name of Data Repository/Website>, <Version Number and/or "
            "Date of Publication (dd/mm)>, <DOI / URL / URI>. Published under Government Open Data "
            "License - India: https://www.data.gov.in/Godl\"",
            credit=(
                ("the year of publication", r", (19|20)\d{2}, "),
                ("the date of publication (dd/mm)", r"\b\d{2}/\d{2}\b"),
                ("the URL of the data", r"https?://(?!www\.data\.gov\.in/Godl)\S+/\S+"),
                (
                    "the licence's name and URL",
                    r"Published under Government Open Data License - India: https://www\.data\.gov\.in/Godl$",
                ),
            ),
        ),
        Licence(
            "LicenseRef-KOGL-Type-1", ATTRIBUTION,
            "Korea Open Government License, Type 1: Source Indication (KOGL Type 1)",
            "https://www.kogl.or.kr/info/licenseType1.do",
            "Each source's credit names the institution and the work, as KOGL's example: \"This work uses "
            "'<title>' (<year>), created by <institution> and released under KOGL Type 1\".",
            credit=(("the licence, KOGL Type 1", r"KOGL Type 1"), ("the source page", _URL)),
        ),
        Licence(
            "LicenseRef-INEGI-Terminos-de-Libre-Uso", ATTRIBUTION,
            "Términos de Libre Uso de la Información del INEGI (Mexico)",
            "https://www.inegi.org.mx/inegi/terminos.html",
            "Each source's credit is INEGI's \"Fuente: INEGI, <product>, <date>\" and says the data was "
            "transformed by placewise, not by INEGI.",
            credit=(
                ("INEGI's source line", r"Fuente: INEGI, .+, .+"),
                ("the note that placewise, not INEGI, transformed it", r"not (made )?by INEGI"),
            ),
        ),
        Licence(
            "CDLA-Permissive-2.0", ATTRIBUTION, "Community Data License Agreement - Permissive - Version 2.0",
            "https://cdla.dev/permissive-2-0/", CDLA_PERMISSIVE_TEXT,
        ),
        Licence(
            "ODbL-1.0", SHARE_ALIKE_FAMILY, "Open Database License 1.0",
            "https://opendatacommons.org/licenses/odbl/1-0/",
            "The share-alike pack is a Derivative Database offered under the ODbL; the recipe that "
            "makes it (packbuild and sources.lock.json) is published.",
            credit=(("the licence, ODbL", r"Open Database License|ODbL"),),
        ),
        Licence(
            "CC-BY-SA-4.0", SHARE_ALIKE_FAMILY, "Creative Commons Attribution-ShareAlike 4.0 International",
            "https://creativecommons.org/licenses/by-sa/4.0/",
            f"Changes: {_CHANGES} The share-alike pack, as adapted material, is licensed CC BY-SA 4.0.",
            credit=(("the licence, CC BY-SA 4.0", r"CC BY-SA 4\.0"),),
        ),
    )
}  # fmt: skip

# derived views the build reads
KNOWN = frozenset(i for i, lic in LICENCES.items() if lic.accepted)
# allowed only in the separate share-alike pack
SHARE_ALIKE = frozenset(i for i, lic in LICENCES.items() if lic.family == SHARE_ALIKE_FAMILY)
# ODbL makes whoever distributes a derived database offer it (and its recipe) somewhere
NEEDS_DERIVED_DATABASE = frozenset({"ODbL-1.0"})
# what `placewise attribution` adds when share-alike (-sa) packs are installed and data.share_alike
# is on: the OpenStreetMap credit, the licence and the Produced Work notice of ODbL 4.3
# (placewise-data research/licences/ODbL-1.0.md, "How ODbL applies to placewise")
ODBL_NOTICE = (
    "## Share-alike packs (OpenStreetMap, ODbL)\n\n"
    "{packs} hold OpenStreetMap data: © OpenStreetMap contributors, "
    "https://www.openstreetmap.org/copyright. Each is a database licensed under the Open Database "
    "License 1.0 (ODbL), https://opendatacommons.org/licenses/odbl/1-0/.\n\n"
    "Anyone who publicly shows answers from them (an app, a server, a map) must show: "
    '"Contains information from OpenStreetMap, which is made available here under the Open '
    'Database License (ODbL)", linking OpenStreetMap to https://www.openstreetmap.org/copyright. '
    "Redistributing a -sa pack means shipping the ODbL with it and offering the pack (its release "
    "download is the offer); docs/share-alike.md lists your duties.\n"
)
# sources whose terms forbid redistribution or commercial use: never shipped, never used to clean others
DENIED_SOURCES = frozenset(
    {
        "gadm",
        "hydrorivers",  # HydroSHEDS v1 licence: no stand-alone redistribution (constants.water)
        "marineregions-iho",  # IHO Sea Areas: CC BY-NC-SA 4.0 (constants.water)
        "wdpa",
        "wikivoyage",
    }
)


def family_of(licence_id):
    """The family of a licence id: its entry's, else what the id says (an SPDX "-NC" or "-ND"
    licence, an "-SA" one or ODbL), else None (unknown until analysed)."""
    if licence_id in LICENCES:
        return LICENCES[licence_id].family
    parts = licence_id.upper().split("-")
    if "NC" in parts:
        return NON_COMMERCIAL
    if "ND" in parts:
        return NO_DERIVATIVES
    if "SA" in parts or licence_id.upper().startswith("ODBL"):
        return SHARE_ALIKE_FAMILY
    return None


def check(licence_id, source="a source"):
    """The Licence a source may use, or ValueError saying why the gate refuses it: a refused family
    (even with an analysis), or no accepted analysis yet."""
    family = family_of(licence_id)
    if family is not None and family not in ACCEPTED_FAMILIES:
        raise ValueError(
            f"licence {licence_id!r} of {source} is refused: {family} licences never pass the gate "
            "(placewise#28)"
        )
    if licence_id not in LICENCES:
        raise ValueError(
            f"licence {licence_id!r} of {source} has no accepted analysis: add {ANALYSES}/{licence_id}.md to "
            "placewise-data and list the licence in placewise.constants.licences.LICENCES (placewise#28)"
        )
    return LICENCES[licence_id]
