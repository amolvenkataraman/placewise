"""Checks on the candidate table (packbuild.localnames.pipeline runs them last): names a feature
took through a link or a code that is evidently another place's are dropped (docs/naming.md,
"Where names come from")."""

import difflib
import re
import unicodedata
from collections import defaultdict

from . import tags
from .candidates import LOCAL, OFFICIAL

_LETTERS = str.maketrans(
    {"ə": "e", "ǝ": "e", "ı": "i", "ø": "o", "đ": "d", "ł": "l", "æ": "ae", "ß": "ss", "œ": "oe"}
)


def resemble_key(name):
    """A name for telling whether two sources name one place: case, marks and punctuation gone."""
    s = unicodedata.normalize("NFKD", name.casefold().translate(_LETTERS))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(t for t in re.split(r"[\W_]+", s) if t)


def resembles(names, others, words=True):
    """Whether one of `names` resembles one of `others` (keys of _resemble_key): equal, a word in
    common (of 3 letters or more, or in another script), one inside the other (whole words: Au and
    Au (Breisgau)), or nearly the same spelling (difflib ratio 0.8: Tokoza and Thokoza; not
    Bisingen and Balingen). `words=False`: a word in common is not enough (East Darfur and Central
    Darfur)."""
    words_count = words
    for a in names:
        mine = set(a.split())
        for b in others:
            theirs = set(b.split())
            if a == b or (min(len(a), len(b)) >= 3 and (a in b or b in a)):
                return True
            if mine and theirs and (mine <= theirs or theirs <= mine):
                return True
            if words_count and any(len(w) >= 3 or not w.isascii() for w in mine & theirs):
                return True
            if difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.8:
                return True
    return False


def _stored_key(feats, r):
    """The feature's first stored name, for comparing features."""
    return resemble_key(feats.stored[r][0][1]) if feats.stored[r] else ""


def other_items(joiner):
    """Drop the Wikidata names a feature took through another source's link to an item (GeoNames'
    own link or P1566, an airport or FIPS code, a place found by name) when none of them, in any
    language, resembles one of the feature's names from its other sources: the item is another
    place's, or no place's (GeoNames links Blagoveshchensk, Bashkortostan, to Nizhnekamsk, and
    Philippine towns to government agencies). A feature that is the item itself (its stored
    id, method `qid`) keeps them. Returns the number of features dropped."""
    t = joiner.T
    rows = zip(t.row, t.source, t.method, strict=True)
    linked = {r for r, s, m in rows if s == "wikidata" and m != "qid"}
    theirs, ours = defaultdict(set), defaultdict(set)
    for i, r in enumerate(t.row):
        if r in linked:
            if t.source[i] == "wikidata":
                if t.method[i] != "qid":
                    theirs[r].add(resemble_key(t.name[i]))
            else:
                ours[r].add(resemble_key(t.name[i]))
    wrong = {r for r in linked if ours[r] and not resembles(theirs[r], ours[r])}
    # an item several features of a layer reach, with names of their own that differ, is at
    # most the one it names exactly: East and West Tobago both reach Tobago's, the Leeward
    # Islands the Windward Islands', Malabon Caloocan's
    feats, shared = joiner.feats, defaultdict(list)
    for r in linked - wrong:
        q = joiner.lnk.qid.get(feats.fid[r])
        if q:
            shared[(feats.layer[r], q[0])].append(r)
    for rows in shared.values():
        if len(rows) > 1 and len({_stored_key(feats, r) for r in rows}) > 1:
            # by the pack's own name: the other sources may share the wrong link (Natural Earth
            # gives the Leeward Islands the Windward Islands' GeoNames id too)
            wrong |= {r for r in rows if not resembles(theirs[r], {_stored_key(feats, r)}, words=False)}
    t.drop(
        i for i, (r, s, m) in enumerate(zip(t.row, t.source, t.method, strict=True))
        if r in wrong and s == "wikidata" and m != "qid"
    )  # fmt: skip
    return len(wrong)


OTHER_ITEM_LANGUAGES = 3  # at least this many languages in common
OTHER_ITEM_SHARE = 0.25  # a lower share of them agreeing is another place's item


def other_labels(joiner):
    """Drop the Wikidata names a feature took through another source's link to an item whose labels
    are another place's name: its English label resembles no English, unmarked or stored display
    name of the feature (an alias says little: GeoNames gives Kolkata "Sealdah" too), and
    of the languages in which both Wikidata and another source name the
    feature (OTHER_ITEM_LANGUAGES or more) fewer than OTHER_ITEM_SHARE agree. GeoNames links
    Kolkata to its neighbourhood Sealdah, Trento to the Roman Tridentum, and Santos to its
    metropolitan region; `other_items` keeps those, as one language or another shares a name. A
    place renamed (Mysore, Mysuru) or with an English name of its own (Cologne, Köln) agrees in
    the other languages. Returns [(fid, Wikidata's English name, another name)] of the features
    dropped."""
    t, feats = joiner.T, joiner.feats
    linked = {r for r, s, m in zip(t.row, t.source, t.method, strict=True) if s == "wikidata" and m != "qid"}
    labels, theirs = defaultdict(lambda: defaultdict(set)), defaultdict(set)
    ours, english = defaultdict(lambda: defaultdict(set)), defaultdict(set)
    for i, r in enumerate(t.row):
        if r not in linked:
            continue
        language, key = tags.language(t.tag[i]), resemble_key(t.name[i])
        if t.source[i] == "wikidata":
            if t.method[i] != "qid" and t.kind[i] == LOCAL:
                labels[r][language].add(key)
                if language == "en":
                    theirs[r].add(key)
        else:
            ours[r][language].add(key)
            if language in ("en", tags.UND) and t.kind[i] in (LOCAL, OFFICIAL):
                english[r].add(key)
    wrong = set()
    for r in linked:
        if not theirs[r]:
            continue
        own = english[r] | {resemble_key(n) for _, n, kind in feats.stored[r] if kind in (LOCAL, OFFICIAL)}
        if not own or resembles(theirs[r], own):
            continue
        both = [lang for lang in labels[r] if lang in ours[r] and lang not in (tags.UND, tags.MUL)]
        agree = sum(resembles(labels[r][lang], ours[r][lang], words=False) for lang in both)
        if len(both) >= OTHER_ITEM_LANGUAGES and agree < OTHER_ITEM_SHARE * len(both):
            wrong.add(r)
    t.drop(
        i for i, (r, s, m) in enumerate(zip(t.row, t.source, t.method, strict=True))
        if r in wrong and s == "wikidata" and m != "qid"
    )  # fmt: skip
    return sorted((feats.fid[r], min(theirs[r]), _stored_key(feats, r)) for r in wrong)


def other_codes(joiner):
    """Drop CLDR's names of a subdivision code (`iso2_sub`) from a feature none of whose other
    names, in any language, is CLDR's English one, or nearly (a word in common is not enough):
    the code the feature carries is another unit's. Natural Earth codes Central Darfur SD-DE
    (East Darfur's), shifts some 30 Ugandan districts' codes by one (Mityana's polygon is
    UG-114, Lyantonde's code), and CLDR names UA-26 "Prykarpattia". The feature keeps Natural
    Earth's names (decision 0001 rule 3). Returns the number of features dropped."""
    t = joiner.T
    rows = zip(t.row, t.source, t.method, strict=True)
    cldr = {r for r, s, m in rows if s.startswith("cldr") and m == "iso2_sub"}
    en, ours = defaultdict(set), defaultdict(set)
    for i, r in enumerate(t.row):
        if r in cldr:
            if t.source[i].startswith("cldr"):
                if t.tag[i] == "en" and t.kind[i] == LOCAL:
                    en[r].add(resemble_key(t.name[i]))
            else:
                ours[r].add(resemble_key(t.name[i]))
    wrong = {r for r in cldr if en[r] and ours[r] and not resembles(en[r], ours[r], words=False)}
    t.drop(
        i for i, (r, s, m) in enumerate(zip(t.row, t.source, t.method, strict=True))
        if r in wrong and s.startswith("cldr") and m == "iso2_sub"
    )  # fmt: skip
    return len(wrong)


# how Natural Earth's populated places reach a feature (Joiner.naturalearth)
NE_PLACE_METHODS = ("gn", "qid", "name+near")


def _own_keys(name, tag, region):
    """A name's resemble keys: as written and, outside Latin script, as the English fallback's
    scheme for its language and region romanises it (pinyin, Cyrillic, Hangul, kana)."""
    from .english import schemes

    keys = {resemble_key(name)}
    if tags.detect_script(name) != "Latn":
        got = schemes.choose(name, tag, region)
        if got:
            keys.add(resemble_key(got[1]))
    return keys


def other_places_ne(joiner):
    """Drop the names a feature took from a Natural Earth populated place (through its GeoNames id,
    Wikidata item or a name nearby) when the place's English name resembles none of the feature's
    names from its other sources, in any language, as written or romanised: the populated place is
    another (Natural Earth's Veliko Tarnovo carries Gorna Oryahovitsa's GeoNames id, its Lalitpur
    Kirtipur's, its "Saudi Arabia" Ha'il's). Returns [(fid, stored name, Natural Earth's English
    name)] of the features dropped."""
    t, feats = joiner.T, joiner.feats
    ne_en = defaultdict(set)
    for i, r in enumerate(t.row):
        if (
            t.source[i] == "naturalearth"
            and t.method[i] in NE_PLACE_METHODS
            and tags.language(t.tag[i]) == "en"
        ):
            ne_en[r].add(t.name[i])
    ours = defaultdict(set)
    for i, r in enumerate(t.row):
        if r in ne_en and not t.source[i].startswith("naturalearth"):
            ours[r] |= _own_keys(t.name[i], t.tag[i], feats.admin1[r] or feats.country[r])
    wrong = {
        r
        for r, names in ne_en.items()
        if ours[r] and not resembles({resemble_key(n) for n in names}, ours[r])
    }
    t.drop(
        i for i, (r, s, m) in enumerate(zip(t.row, t.source, t.method, strict=True))
        if r in wrong and s == "naturalearth" and m in NE_PLACE_METHODS
    )  # fmt: skip
    stored = lambda r: feats.stored[r][0][1] if feats.stored[r] else ""  # noqa: E731
    return sorted((feats.fid[r], stored(r), sorted(ne_en[r])[0]) for r in wrong)
