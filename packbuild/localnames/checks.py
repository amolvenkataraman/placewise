"""Checks on the candidate table (packbuild.localnames.pipeline runs them last): names a feature
took through a link or a code that is evidently another place's are dropped (docs/naming.md,
"Where names come from")."""

import difflib
import re
import unicodedata
from collections import defaultdict

from .candidates import LOCAL

_LETTERS = str.maketrans({"ə": "e", "ı": "i", "ø": "o", "đ": "d", "ł": "l", "æ": "ae", "ß": "ss", "œ": "oe"})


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
