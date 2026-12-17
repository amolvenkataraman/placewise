"""Linking by name and place: the Wikidata item of a feature that has no English name, found by
one of its names and guarded by where the item is and what it is.

A feature is looked up when the candidate table gives it no English display name (`english_rows`),
it is not linked to an item yet (a linked item without an English label has none to give) and its
group has a type guard (`ROOTS`). Its keys are its display and stored names, each in the
Wikidata languages its tag stands for (`wiki_languages`: zh-Hans is "zh", "zh-hans" and "zh-cn";
an `und` name is tried in the country's local languages), plus `mul` and `en`. The `nearby`
lookup (packbuild.localnames.sources.wikidata) returns the items carrying a key as a label, an
alias, an official name (P1448), a name (P2561) or a native label (P1705), with their point,
countries (P17), classes (P31) and English and `mul` labels.

An item is the feature's when (`match`):

- it lies in the feature's country (P17's ISO code);
- it is within `RADIUS_KM` of the feature's point, by group (10 km for a city or town);
- one of its classes is a subclass of the group's roots (`ROOTS`: a human settlement for a city,
  town, locality or metro, so a city does not take its district's item; that or an administrative
  or human-geographic territorial entity for an admin area; a protected area or park);
- for a city, town, locality or metro, its English label does not end in an administrative word
  the feature's names lack (`ADMIN_WORDS`: "Cursino District" is a district of São Paulo, not the
  place Cursino);
- it is the only item that passes for the feature, and no other feature of the layer takes it or
  is already linked to it.

Its English label becomes the feature's English name when written in Latin script (a `mul`
label is no English name: it is often a local romanisation, such as "Çüy" for Chuy): tag `en`,
kind `local`, source `wikidata`, method `qid<-name+coord`. Nothing else is taken from the item:
the feature's names in other languages stay as they were.
"""

from collections import defaultdict

from .. import features as feat
from .. import tags

METHOD = "qid<-name+coord"
SETTLEMENT_ROOTS = ("Q486972",)  # human settlement
PLACE_ROOTS = (
    *SETTLEMENT_ROOTS,
    "Q56061",
    "Q15642541",
)  # and administrative, human-geographic territorial entity
ADMIN_WORDS = frozenset({
    "district", "subdistrict", "municipality", "county", "township", "prefecture", "province",
    "region", "department", "commune", "governorate", "parish", "raion", "rayon", "hromada",
})  # fmt: skip
PARK_ROOTS = ("Q473972", "Q22698")  # protected area; park
ROOTS = {
    feat.CITY: SETTLEMENT_ROOTS, feat.TOWN: SETTLEMENT_ROOTS, feat.LOCALITY: SETTLEMENT_ROOTS,
    feat.METRO: SETTLEMENT_ROOTS, feat.ADMIN3: PLACE_ROOTS, feat.ADMIN2: PLACE_ROOTS,
    feat.ADMIN1: PLACE_ROOTS, feat.PARK: PARK_ROOTS,
}  # fmt: skip
RADIUS_KM = {
    feat.CITY: 10.0, feat.TOWN: 10.0, feat.LOCALITY: 10.0, feat.ADMIN3: 15.0, feat.ADMIN2: 30.0,
    feat.ADMIN1: 60.0, feat.METRO: 30.0, feat.PARK: 10.0,
}  # fmt: skip
CHINESE = {"Hans": ("zh", "zh-hans", "zh-cn"), "Hant": ("zh", "zh-hant", "zh-tw", "zh-hk")}
DISPLAY = ("official", "local")


def is_english(tag):
    return tags.language(tag) == "en"


def english_rows(table):
    """The rows of the candidate table's features with an English display candidate."""
    return {
        r
        for r, tag, kind in zip(table.row, table.tag, table.kind, strict=True)
        if kind in DISPLAY and is_english(tag)
    }


def wiki_languages(tag, local_tags):
    """The Wikidata language codes a name tagged `tag` may carry there; an `und` name the local
    languages' (`local_tags`)."""
    if tag == tags.UND:
        out = []
        for t in local_tags:
            out.extend(c for c in wiki_languages(t, ()) if c not in out)
        return out
    language, script, _, _ = tags.split(tag)
    if language == "zh":
        return list(CHINESE.get(script or "Hans", ("zh",)))
    return [language.lower()] if language else []


def keys_for(feats, table, local, linked_rows=frozenset()):
    """{row: {key "<text>@<language>"}} of the features to look up: no English display name, not in
    `linked_rows`, a group `ROOTS` guards."""
    english = english_rows(table) | set(linked_rows)
    out = defaultdict(set)
    for r, tag, name, kind in zip(table.row, table.tag, table.name, table.kind, strict=True):
        if r in english or feats.group[r] not in ROOTS or kind not in DISPLAY or len(name) < 2:
            continue
        country = feats.country[r]
        if not country:
            continue
        locals_ = local.get(feats.admin1[r]) or local.get(country, ())
        for lang in (*wiki_languages(tag, locals_), tags.MUL, "en"):
            out[r].add(f"{name}@{lang}")
    return out


SETTLEMENTS = frozenset({feat.CITY, feat.TOWN, feat.LOCALITY, feat.METRO})


def _admin_label(label, keys):
    """Whether `label` ends in an administrative word none of the feature's names (`keys`, as
    "text@lang") has."""
    words = (label or "").lower().split()
    if not words or words[-1] not in ADMIN_WORDS:
        return False
    return not any(words[-1] in k.rsplit("@", 1)[0].lower().split() for k in keys)


def latin(text):
    return text if text and tags.detect_script(text) == "Latn" else None


def match(feats, keys, found, classes, linked=None):
    """{row: (qid, English name)}: each feature's item as the module docstring says. `keys` {row:
    {key}}; `found` {key: [(qid, (lat, lon), {iso2}, {class}, en, mul)]}; `classes` {root: {class}};
    `linked` {layer: {qid}} the items the layers' other features are already linked to."""
    from ..candidates import _km

    linked = linked or {}
    allowed = {g: set().union(*(classes.get(c, {c}) for c in roots)) for g, roots in ROOTS.items()}
    picks = {}
    for r, ks in keys.items():
        group, country = feats.group[r], feats.country[r]
        passing = {}
        for k in ks:
            for qid, (lat, lon), ccs, cls, en, _mul in found.get(k, ()):
                if country not in ccs or not cls & allowed[group]:
                    continue
                if _km(feats.lat[r], feats.lon[r], lat, lon) > RADIUS_KM[group]:
                    continue
                if group in SETTLEMENTS and _admin_label(en, ks):
                    continue
                passing[qid] = latin(en)
        if len(passing) == 1:
            ((qid, english),) = passing.items()
            if english and qid not in linked.get(feats.layer[r], ()):
                picks[r] = (qid, english)
    claims = defaultdict(list)
    for r, (qid, _) in picks.items():
        claims[(feats.layer[r], qid)].append(r)
    return {r: p for r, p in picks.items() if len(claims[(feats.layer[r], p[0])]) == 1}


def read_found(rows):
    """{key: [(qid, point, {iso2}, {class}, en, mul)]} from wikidata.read_nearby's rows."""
    out = defaultdict(list)
    for key, qid, point, ccs, cls, en, mul in rows:
        out[key].append((qid, point, ccs, cls, en, mul))
    return out


def linked_by_layer(feats, lnk):
    """{layer: {qid}} of the existing links."""
    index = feats.index()
    out = defaultdict(set)
    for fid, (qid, _) in lnk.qid.items():
        out[feats.layer[index[fid]]].add(qid)
    return out


def add(joiner, local, nearby_rows, classes):
    """Add the English names `match` finds to the joiner's table; returns how many."""
    feats = joiner.feats
    index = feats.index()
    keys = keys_for(feats, joiner.T, local, {index[fid] for fid in joiner.lnk.qid})
    picks = match(feats, keys, read_found(nearby_rows), classes, linked_by_layer(feats, joiner.lnk))
    for r in sorted(picks):
        joiner.T.add(r, "en", picks[r][1], "local", "wikidata", METHOD)
    return len(picks)
