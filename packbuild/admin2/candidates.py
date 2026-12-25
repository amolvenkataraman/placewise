"""The admin 2 candidates: COD-AB's per-country class, the national and geoBoundaries layers, their
readers, and the choice of a source per country."""

import csv
import json
import re
from dataclasses import dataclass

NATIONAL, CODAB, GEOBOUNDARIES, BLOCKED, REFUSED = "national", "codab", "geoboundaries", "blocked", "refused"
CLASSES = {
    NATIONAL: "national portal under an analysed attribution-only licence",
    CODAB: "OCHA COD-AB global admin 2 (CC BY 3.0 IGO), national, IGO or NGO upstream, or FAO's signed off",
    GEOBOUNDARIES: "geoBoundaries gbOpen ADM2 under an accepted licence with a credible upstream",
    BLOCKED: "OCHA COD-AB of no named origin, from FAO GAUL or with a limited use, not signed off",
    REFUSED: "OCHA COD-AB from GADM, UN SALB, OpenStreetMap or geoBoundaries; geoBoundaries CHN ADM2",
}
CHOICE = (NATIONAL, CODAB, GEOBOUNDARIES, BLOCKED)  # a country's source: the first class it has
UNIONS = {
    NATIONAL: ("attr", "attr+blocked", "all"),
    CODAB: ("attr", "attr+blocked", "all"),
    GEOBOUNDARIES: ("attr", "attr+blocked", "all"),
    BLOCKED: ("attr+blocked", "all"),
    REFUSED: ("all",),
}
KEYS = (*CLASSES, "attr", "attr+blocked", "all")

# What COD-AB's metadata says of a country's origin, as the gate reads it: not the `source` column
# alone, since Malaysia's says "UNHCR" and only the methodology adds "from www.gadm.org"
ORIGIN_COLUMNS = ("source", "contributor", "methodology_dataset")
# OpenStreetMap however the table spells it: Hungary's row says "OSM", Kazakhstan's "UNHCR from Open
# Street Map", and both shipped as CC BY up to 2026.12.1, as did Malaysia
REFUSED_NAMES = (
    r"GADM|Global Administrative Areas|SALB|Second Administrative Level Boundaries"
    r"|Open[\s_-]*Street[\s_-]*Map|(?<![A-Za-z])OSM(?![A-Za-z])"
)
REFUSED_UPSTREAM = re.compile(rf"{REFUSED_NAMES}|geo\s*Boundaries", re.I)
# The countries whose COD-AB metadata names such an origin (HDX, 2026-12-25), for the hand-written
# records, whose `upstream` may say less than the metadata does
_GADM = "ALB ATG BES BHS BLM BRB CUW CYM ESH GNQ KNA MAF MSR MYS NIC RUS SLV STP SUR TCA TTO VCT VGB VIR"
_OSM = "AND BMU CMR DZA HUN IRN KAZ MCO MNE SMR"
_SALB = "ASM BEN BRN CPV EGY GEO GNB JOR MNP NZL PRI TKM UMI"
COD_REFUSED = {
    **dict.fromkeys(_GADM.split(), "GADM (non-commercial)"),
    **dict.fromkeys(_OSM.split(), "OpenStreetMap (share-alike)"),
    **dict.fromkeys(_SALB.split(), "UN SALB (non-commercial)"),
    "BLZ": "geoBoundaries (its own source is not named)",
}
FAO_UNATTESTED = "HDX COD-AB (OCHA)"
# FAO's unattested contributions the maintainer signed off on 2026-12-16: they ship on OCHA's
# CC BY 3.0 IGO licence with the provenance caveat of the `ocha-cod-ab` source record, which every
# pack holding them carries in its manifest (`caveats`). GHA, JPN and UZB carry the same upstream
# line but were not named, and stay BLOCKED (each has another source). placewise-data
# research/sources/ocha-cod-ab.md.
SIGNED_OFF = frozenset(("CHN", "CUB", "MAR", "TJK"))
# Held until the maintainer decides: a use the owner limits or terms nobody confirmed, whatever OCHA's
# label (Türkiye, Mozambique, the Central African Republic; Oman), EuroGeographics as the publisher (it
# sells its borders, and HDX doesn't say OCHA took an open product), and FAO GAUL as the origin
# (Azerbaijan, Belarus, Congo, Togo), whose terms were non-commercial before 2024. Every file is
# "edge-matched to the FAO GAUL admin 0 layer": that sentence is about its outer edge and is left out first.
LIMITED_USE = re.compile(
    r"humanitarian (?:use|purposes?) only|non-?\s?commercial|terms (?:are|is) (?:unconfirmed|unknown)", re.I
)
EUROGEOGRAPHICS = re.compile(r"Euro\s*Geographics|Euro\s*Boundary\s*Map", re.I)
# Cameroon's caveats: its units carry OpenStreetMap's feature ids, and half its vertices are OSM's
OSM_IDS = re.compile(r"(?:OSM|Open\s?Street\s?Map) feature ids?\b", re.I)
GAUL = re.compile(r"\bGAUL\b|Global Administrative Unit Layers", re.I)
_EDGE = re.compile(r"edge-matched to the FAO GAUL admin 0 layer", re.I)
_LIMITED = "CAF MOZ TUR"
_EURO = (
    "ALA AUT BEL BIH CHE CYP CZE DEU DNK ESP EST FIN FRA FRO GBR GLP GRC GRL GUF HRV IRL ISL ITA LTU LUX LVA "
    "MDA MKD MLT MTQ MYT NLD NOR POL PRT REU ROU SJM SPM SRB SVK SVN SWE"
)
COD_HELD = {
    **dict.fromkeys(_LIMITED.split(), "shared for a limited use only"),
    **dict.fromkeys(_EURO.split(), "published by EuroGeographics, which sells its borders"),
    **dict.fromkeys(
        ["AIA", "AZE", "BLR", "COG", "GGY", "IMN", "ISR", "JEY", "TGO"],
        "FAO GAUL, not shown to be its CC BY edition",
    ),
    "BGR": "only UNICEF is named, and some of its vertices are OpenStreetMap's",
    "OMN": "the owner's reuse terms are unconfirmed",
}


def codab_class(source, alpha3=None, contributor="", methodology="", caveats=""):
    """The class of a COD-AB country from what its metadata says (and its ISO alpha-3 code, which
    decides whether FAO's unattested contribution was signed off, and keeps out a country already
    refused or held here should the metadata be reworded). `caveats` counts only for limits
    of use and OpenStreetMap's ids: Bangladesh's names OpenStreetMap as a map it differs from."""
    origin = " | ".join(_EDGE.sub("", t or "") for t in (source, contributor, methodology))
    if alpha3 in COD_REFUSED or REFUSED_UPSTREAM.search(origin) or OSM_IDS.search(caveats or ""):
        return REFUSED
    if (
        alpha3 in COD_HELD
        or not (source or "").strip()
        or GAUL.search(origin)
        or EUROGEOGRAPHICS.search(origin)
    ):
        return BLOCKED
    if LIMITED_USE.search(f"{origin} | {caveats or ''}"):
        return BLOCKED
    if source.strip() == FAO_UNATTESTED:
        return CODAB if alpha3 in SIGNED_OFF else BLOCKED
    return CODAB


def codab_classes(metadata_csv):
    """{alpha3: (class, source)} from COD-AB's global metadata table; ValueError when the table lacks
    a column the gate reads, so that a renamed one can't let a country through."""
    with open(metadata_csv, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        if missing := {*ORIGIN_COLUMNS, "caveats"} - set(rows.fieldnames or ()):
            raise ValueError(f"{metadata_csv}: no column {', '.join(sorted(missing))}")
        return {
            r["country_iso3"]: (
                codab_class(
                    r["source"], r["country_iso3"], r["contributor"], r["methodology_dataset"], r["caveats"]
                ),
                r["source"],
            )
            for r in rows
        }


def caveats(source, alpha3s):
    """{source id: caveat} for a pack holding the countries `alpha3s` from `source`: the registry's
    caveat of COD-AB where the pack holds one of the SIGNED_OFF countries, else {}."""
    if source != "ocha-cod-ab" or not SIGNED_OFF & set(alpha3s):
        return {}
    from placewise import attribution

    caveat = attribution.source(source).caveat
    if not caveat:
        raise ValueError(f"{source}: the registry has no caveat for its signed-off countries")
    return {source: caveat}


@dataclass(frozen=True)
class Layer:
    alpha3: str
    source: str  # registry source id
    download: str
    reader: str  # a READERS key in packbuild.admin2.study
    args: tuple = ()
    names: tuple = ()  # (field, language tag), the first one the layer's `name`


# national portals: the shipped layers (by pack/layer name) and the study layers read from the archive
SHIPPED = {"usa/counties": "USA", "can/cd": "CAN", "ind/districts": "IND"}
NATIONAL_LAYERS = (
    Layer("JPN", "mlit-ksj-n03", "n03", "n03"),
    Layer("DEU", "bkg-vg250", "vg250", "vg250", ("vg250_krs",)),
    Layer("FRA", "ign-admin-express", "admin_express", "admin_express", ("departement",)),
    Layer("GBR", "ons-lad", "lad", "ogr", ("LAD25CD",), (("LAD25NM", "en"), ("LAD25NMW", "cy"))),
    Layer("AUS", "abs-asgs", "lga", "ogr", ("LGA_CODE25",), (("LGA_NAME25", "en"),)),
    Layer(
        "TWN", "nlsc-taiwan-boundaries", "town", "ogr", ("TOWNCODE",), (("TOWNNAME", "zh"), ("TOWNENG", "en"))
    ),
)
GB_NAMES = (("shapeName", "und"),)
GEOBOUNDARIES_LAYERS = tuple(
    Layer(a, source, f"{a.lower()}_adm2", "ogr", ("shapeID",), GB_NAMES)
    for source, countries in (
        ("geoboundaries", ("GHA", "NZL", "GNQ", "TUV")),
        ("geoboundaries-igo", ("EGY", "UZB", "CPV")),
        ("geoboundaries-pd", ("BEN", "PRI", "GUM", "MNP")),
    )
    for a in countries
)
REFUSED_LAYERS = (Layer("CHN", "geoboundaries-chn", "chn_adm2", "ogr", ("shapeID",), GB_NAMES),)

SOURCE_LICENCES = {  # the licence each chosen source is under (the registry's)
    "ocha-cod-ab": "CC-BY-3.0-IGO",
    "geoboundaries": "CC-BY-4.0",
    "geoboundaries-igo": "CC-BY-3.0-IGO",
    "geoboundaries-pd": "LicenseRef-public-domain",
    "uscensus": "LicenseRef-public-domain",
    "statcan-boundaries-2021": "LicenseRef-StatCan-Open-Licence",
    "indiapost-pincode-directory": "LicenseRef-GODL-India",
    "mlit-ksj-n03": "CC-BY-4.0",
    "bkg-vg250": "DL-DE-BY-2.0",
    "ign-admin-express": "etalab-2.0",
    "ons-lad": "OGL-UK-3.0",
    "abs-asgs": "CC-BY-4.0",
    "nlsc-taiwan-boundaries": "OGDL-Taiwan-1.0",
}
SHIPPED_SOURCES = {"USA": "uscensus", "CAN": "statcan-boundaries-2021", "IND": "indiapost-pincode-directory"}


def members(codab):
    """{class: {alpha3: source id}}: which countries each class has a source for."""
    out = {c: {} for c in CLASSES}
    for a in SHIPPED.values():
        out[NATIONAL][a] = SHIPPED_SOURCES[a]
    for layer in NATIONAL_LAYERS:
        out[NATIONAL][layer.alpha3] = layer.source
    for layer in GEOBOUNDARIES_LAYERS:
        out[GEOBOUNDARIES][layer.alpha3] = layer.source
    for a, (cls, _) in codab.items():
        out[cls].setdefault(a, "ocha-cod-ab")
    for layer in REFUSED_LAYERS:
        out[REFUSED].setdefault(layer.alpha3, layer.source)
    return out


def choose(alpha3, membership):
    """(class, source id) of a country's admin 2: the first class in CHOICE that has it, else
    (None, None)."""
    for cls in CHOICE:
        if alpha3 in membership[cls]:
            return cls, membership[cls][alpha3]
    return None, None


def dumps(doc):
    """JSON with one line per share pair ([population, land])."""
    text = json.dumps(doc, indent=1, ensure_ascii=False)
    return re.sub(r"\[\n\s*([-0-9.e]+|null),\n\s*([-0-9.e]+|null)\n\s*\]", r"[\1, \2]", text) + "\n"
