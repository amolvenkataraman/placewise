"""Links from features to the ids sources key names by: the Wikidata item and GeoNames id of each
feature, with how the link was found (the match method every candidate carries).

Methods, most direct first:

- `qid`, `gn`, `iso2`, `iso2_sub`: the feature stores the key itself;
- `qid<-gn`: GeoNames' "wkdt" alternate name of the feature's GeoNames id;
- `qid<-ne`: Natural Earth's WIKIDATAID of the unit with the feature's ISO code (countries, admin1),
  or of the populated place with the feature's GeoNames id. Where GeoNames' own link names another
  item, Natural Earth's wins when its place is the feature (in its country, within NE_KM, and
  named as the feature, accents aside: Natural Earth gives some places a neighbour's GeoNames id)
  and so is its item. The archived Wikidata carries no country (P17) or coordinates (P625), so an
  item is placed by the GeoNames places that name it (their "wkdt", or its P1566): one must lie
  in the feature's country within NE_KM (Natural Earth's Busia, Uganda carries Busia, Kenya's
  item). An item no GeoNames place locates must have a label, in one of the feature's local
  languages, that GeoNames also gives the feature (Natural Earth's Aldama is Maclovio Herrera's
  item). GeoNames links Delhi to Old Delhi, Manchester to its city centre and Arlon to the Roman
  Orolaunum;
- `qid<-iata`, `qid<-icao`: the notable layer's airport item with the same code;
- `qid<-P1566`: the Wikidata item whose GeoNames id (P1566) is the feature's;
- `qid<-P882`, `qid<-P12746` ...: the item with the feature's national code (wikidata.CODE_PROPERTIES);
- `gn<-iso2`: GeoNames' countryInfo geonameid of the country;
- `qid<-name+near`, `gn<-name+near`: a national pack's municipality or locality (StatCan's
  subdivisions and CGNDB's places, India's cities, Census places) that stores no key of its own
  takes the links of the one world city or town of the same name, in the same country, within
  NEAR_KM (`same_places`). Without this, Montréal (statcan:2466023) had no English name and
  Lucknow and Bengaluru (India's cities layer) no Hindi or Kannada one, although world/cities
  has all three.
"""

import re
import unicodedata
from collections import defaultdict

from . import features as feat
from .sources import readers

QID = re.compile(r"Q\d+")
NEAR_KM = 25.0
NE_KM = 10.0  # a Natural Earth place this close to a feature with its GeoNames id is that place
# a national pack's own places that are the world packs' cities and towns under another id
SAME_PLACE_GROUPS = frozenset({feat.ADMIN3, feat.CITY, feat.TOWN, feat.LOCALITY})
ANCHOR_LAYERS = frozenset({"world/cities", "world-towns/towns"})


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


def build(
    feats, gn_wkdt, ne_countries, ne_admin1, ne_places, country_gn, gn_items=None, codes=None,
    ne_points=None, item_places=None, item_labels=None, local_names=None,
):  # fmt: skip
    """Links of every feature. `gn_wkdt` {gn: qid}; `ne_countries` {iso2: qid}; `ne_admin1`
    {iso 3166-2: qid}; `ne_places` {gn: qid}; `country_gn` {iso2: gn}; `gn_items` {gn: qid} (the
    Wikidata items whose P1566 is the id); `codes` {"<property> <code>": qid}; `ne_points` {gn:
    (lat, lon, names, iso2)} of Natural Earth's places; `item_places` {qid: [(iso2, lat, lon)]}
    the GeoNames places that name an item (their "wkdt" or its P1566); `item_labels` {qid:
    {(language, match key)}} of Natural Earth's items (None: no check); `local_names` {fid:
    {(language, match key)}}, a feature's names in its local languages."""
    from .sources.wikidata import CODE_PROPERTIES

    gn_items, codes = gn_items or {}, codes or {}
    lnk = Links()
    airports = {}
    for group, keys in zip(feats.group, feats.keys, strict=True):
        if group == feat.POI and "qid" in keys:
            for code in ("iata", "icao"):
                if keys.get(code):
                    airports.setdefault((code, keys[code]), keys["qid"])
    from .candidates import _km

    ne_points, item_places, local_names = ne_points or {}, item_places or {}, local_names or {}
    for r, (fid, group, keys) in enumerate(zip(feats.fid, feats.group, feats.keys, strict=True)):
        if keys.get("qid") and QID.fullmatch(keys["qid"]):
            lnk.set("qid", fid, keys["qid"], "qid")
        gn = keys.get("gn")
        if gn:
            lnk.set("gn", fid, gn, "gn")
            ne, place = ne_places.get(gn), ne_points.get(gn)
            if (
                ne
                and gn_wkdt.get(gn, ne) != ne
                and place is not None
                and place[3] == feats.country[r]
                and _km(feats.lat[r], feats.lon[r], place[0], place[1]) <= NE_KM
                and _named(feats.stored[r], place[2])
                and _item_here(feats, r, ne, item_places, item_labels, local_names)
            ):
                lnk.set("qid", fid, ne, "qid<-ne")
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
    same_places(feats, lnk)
    return lnk


def same_places(feats, lnk):
    """Link a national pack's unlinked municipalities and localities to the world city or town
    they are: the same stored name (match key), the same country, within NEAR_KM, and one place
    (GeoNames id, else Wikidata item) only. A world place several features of one layer would take
    (a parish and a village of one name) is left to none of them. Returns the links added."""
    from .candidates import _km, match_key

    anchors = defaultdict(list)  # (country, key) -> [(row, identity)]
    for r, (fid, layer) in enumerate(zip(feats.fid, feats.layer, strict=True)):
        if layer not in ANCHOR_LAYERS or not feats.country[r]:
            continue
        got = lnk.gn.get(fid) or lnk.qid.get(fid)
        if got is None:
            continue
        for _, name, _ in feats.stored[r]:
            anchors[(feats.country[r], match_key(name))].append((r, got[0]))
    claims = defaultdict(list)  # (target layer, identity) -> [(target row, anchor row)]
    for r, (fid, layer, group) in enumerate(zip(feats.fid, feats.layer, feats.group, strict=True)):
        if (
            group not in SAME_PLACE_GROUPS
            or layer.split("/")[0] not in feat.NATIONAL_PACKS
            or fid in lnk.qid
            or fid in lnk.gn
        ):
            continue
        found = {}
        for _, name, _ in feats.stored[r]:
            for a, ident in anchors.get((feats.country[r], match_key(name)), ()):
                if _km(feats.lat[r], feats.lon[r], feats.lat[a], feats.lon[a]) <= NEAR_KM:
                    found.setdefault(ident, a)
        if len(found) == 1:
            ((ident, a),) = found.items()
            claims[(layer, ident)].append((r, a))
    added = 0
    for pairs in claims.values():
        if len(pairs) != 1:
            continue
        ((r, a),) = pairs
        fid, anchor = feats.fid[r], feats.fid[a]
        for kind in ("gn", "qid"):
            got = getattr(lnk, kind).get(anchor)
            if got is not None:
                lnk.set(kind, fid, got[0], f"{kind}<-name+near")
        added += 1
    return added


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


def natural_earth_points(places_zip):
    """{gn: (lat, lon, names, ISO_A2)} of Natural Earth's populated places (names: NAME, NAMEASCII,
    NAME_EN)."""
    out = {}
    for r in readers.dbf_rows(places_zip):
        gn = readers.ne_text(r, "GEONAMESID")
        try:
            lat, lon = float(readers.ne_text(r, "LATITUDE")), float(readers.ne_text(r, "LONGITUDE"))
        except (TypeError, ValueError):
            continue
        names = tuple(n for n in (readers.ne_text(r, k) for k in ("NAME", "NAMEASCII", "NAME_EN")) if n)
        if gn:
            out.setdefault(gn, (lat, lon, names, readers.ne_text(r, "ISO_A2") or ""))
    return out


def _item_here(feats, r, qid, item_places, item_labels, local_names):
    """Whether Wikidata item `qid` is feature r's place: where GeoNames places name the item, one
    of them lies in the feature's country within NE_KM; where none does (the archived Wikidata
    carries no country or coordinates), the item has a label, in one of the feature's local
    languages, that is one of the feature's own names in that language."""
    from .candidates import _km

    places = item_places.get(qid)
    if places:
        lat, lon, country = feats.lat[r], feats.lon[r], feats.country[r]
        return any(c == country and _km(lat, lon, a, b) <= NE_KM for c, a, b in places)
    if item_labels is None:
        return True
    return bool(item_labels.get(qid, set()) & local_names.get(feats.fid[r], set()))


def _named(stored, names):
    """Whether one of `names` is one of a feature's stored names, accents aside."""
    return bool({plain(n) for _, n, _ in stored} & {plain(n) for n in names})


def plain(name):
    """A name's match key without accents (Mayagüez is Mayaguez)."""
    from .candidates import match_key

    decomposed = unicodedata.normalize("NFKD", name)
    return match_key("".join(c for c in decomposed if not unicodedata.combining(c)))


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
