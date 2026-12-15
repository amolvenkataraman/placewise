"""Links from features to the ids sources key names by: the Wikidata item and GeoNames id of each
feature, with how the link was found (the match method every candidate carries).

Methods, most direct first:

- `qid`, `gn`, `iso2`, `iso2_sub`: the feature stores the key itself;
- `qid<-gn`: GeoNames' "wkdt" alternate name of the feature's GeoNames id;
- `qid<-ne`: Natural Earth's WIKIDATAID of the unit with the feature's ISO code (countries, admin1),
  or of the populated place with the feature's GeoNames id;
- `qid<-iata`, `qid<-icao`: the notable layer's airport item with the same code;
- `qid<-P1566`: the Wikidata item whose GeoNames id (P1566) is the feature's;
- `qid<-P882`, `qid<-P12746` ...: the item with the feature's national code (wikidata.CODE_PROPERTIES);
- `gn<-iso2`: GeoNames' countryInfo geonameid of the country.
"""

import re

from . import features as feat
from .sources import readers

QID = re.compile(r"Q\d+")


class Links:
    """{fid: (value, method)} per key kind ("qid", "gn")."""

    def __init__(self):
        self.qid = {}
        self.gn = {}

    def set(self, kind, fid, value, method):
        table = getattr(self, kind)
        if fid not in table and value:
            table[fid] = (value, method)

    def qids(self):
        return {v for v, _ in self.qid.values()}


def build(feats, gn_wkdt, ne_countries, ne_admin1, ne_places, country_gn, gn_items=None, codes=None):
    """Links of every feature. `gn_wkdt` {gn: qid}; `ne_countries` {iso2: qid}; `ne_admin1`
    {iso 3166-2: qid}; `ne_places` {gn: qid}; `country_gn` {iso2: gn}; `gn_items` {gn: qid} (the
    Wikidata items whose P1566 is the id); `codes` {"<property> <code>": qid}."""
    from .sources.wikidata import CODE_PROPERTIES

    gn_items, codes = gn_items or {}, codes or {}
    lnk = Links()
    airports = {}
    for group, keys in zip(feats.group, feats.keys, strict=True):
        if group == feat.POI and "qid" in keys:
            for code in ("iata", "icao"):
                if keys.get(code):
                    airports.setdefault((code, keys[code]), keys["qid"])
    for fid, group, keys in zip(feats.fid, feats.group, feats.keys, strict=True):
        if keys.get("qid") and QID.fullmatch(keys["qid"]):
            lnk.set("qid", fid, keys["qid"], "qid")
        gn = keys.get("gn")
        if gn:
            lnk.set("gn", fid, gn, "gn")
            lnk.set("qid", fid, gn_wkdt.get(gn), "qid<-gn")
            lnk.set("qid", fid, ne_places.get(gn), "qid<-ne")
            lnk.set("qid", fid, gn_items.get(gn), "qid<-P1566")
        for kind, prop in CODE_PROPERTIES.items():
            if keys.get(kind):
                lnk.set("qid", fid, codes.get(f"{prop} {keys[kind]}"), f"qid<-{prop}")
        if group == feat.COUNTRY and keys.get("iso2"):
            lnk.set("qid", fid, ne_countries.get(keys["iso2"]), "qid<-ne")
            g = country_gn.get(keys["iso2"])
            lnk.set("gn", fid, g, "gn<-iso2")
            lnk.set("qid", fid, gn_wkdt.get(g), "qid<-gn")
        if keys.get("iso2_sub"):
            lnk.set("qid", fid, ne_admin1.get(keys["iso2_sub"]), "qid<-ne")
        if group == feat.AIRPORT:
            for code in ("iata", "icao"):
                if keys.get(code):
                    lnk.set("qid", fid, airports.get((code, keys[code])), f"qid<-{code}")
    return lnk


def natural_earth_qids(countries_zip, admin1_zip, places_zip):
    """({iso2: qid}, {iso 3166-2: qid}, {gn: qid}) from Natural Earth's WIKIDATAID columns."""
    countries = {}
    for r in readers.dbf_rows(countries_zip):
        iso, q = readers.ne_text(r, "ISO_A2_EH"), readers.ne_text(r, "WIKIDATAID")
        if iso and q and QID.fullmatch(q):
            countries.setdefault(iso, q)
    admin1 = {}
    for r in readers.dbf_rows(admin1_zip):
        iso, q = readers.ne_text(r, "iso_3166_2"), readers.ne_text(r, "wikidataid")
        if iso and q and QID.fullmatch(q) and "~" not in iso:
            admin1.setdefault(iso, q)
    places = {}
    for r in readers.dbf_rows(places_zip):
        gn, q = readers.ne_text(r, "GEONAMESID"), readers.ne_text(r, "WIKIDATAID")
        if gn and q and QID.fullmatch(q):
            places.setdefault(gn, q)
    return countries, admin1, places


def country_geonames(country_info_path):
    """{iso2: geonameid} from GeoNames' countryInfo.txt (column 17)."""
    out = {}
    with open(country_info_path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("#"):
                continue
            row = line.rstrip("\n").split("\t")
            if len(row) > 16 and row[16].strip():
                out[row[0]] = row[16].strip()
    return out
