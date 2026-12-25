"""A place's name without what a source adds to tell it from its namesakes or to say what it is:

- a remark in brackets: Wikidata's "Bağcılar (şehir)", "Lima (Buenos Aires)", "صمصامی (کوهرنگ)";
- the wider place after a comma: "Cuenca, Ecuador", "बाड़ी, रायसेन";
- the word for the body that governs it: "Municipio de Zumpango", "Temamatla Municipality".

These are titles of articles and records, not what an address says, and data 2026.12.1 showed them (603
places in their own language, 1,400 more in English). `plain` gives the place its bare name instead;
the title stays an alias, so a search for it still finds the place. packbuild.quality's
`described-name` asks the finished release.

A title stays as it is where the place's own name (what the pack stores) has a bracket or a comma too
("Guayabal (Armero)", "Islamorada, Village of Islands"), and where an abbreviation follows the comma
("Washington, D.C."). An English title whose bare name is unlike every other name of the place
("Tehsil in Rajasthan, India" for Siwāna, "Sydney, New South Wales, Australia" for Glenhaven) is a
description or another place's, and one with the place itself in brackets ("Elexalde (Ibarrangelu)")
names a part of it: these are only searched.
"""

import re

from placewise.constants._keys import city_key

from .. import features as feat
from .. import tags
from ..analysis import language_key
from ..candidates import ALIAS, LOCAL, OFFICIAL

PLACES = frozenset({feat.CITY, feat.TOWN, feat.LOCALITY})
DISPLAY = frozenset({OFFICIAL, LOCAL})
_BRACKET = re.compile(r"[(\[（]")
_REMARK = re.compile(r"\s*[(\[（]([^()\[\]（）]*).*$", re.DOTALL)  # what follows it isn't the name either
_COMMA = re.compile(r"[,،，]\s+")
_INITIALS = re.compile(r"([A-Z]\.? ?)+")  # the "D.C." of Washington
# no place's name starts with these; `described` of packbuild.quality_names has them all
_BODY = re.compile(
    r"(municipios? de|munic[ií]pios? de|municipio|munic[ií]pio|municipality of|delegación|ayuntamiento de"
    r"|općina|municipal(ity)? seat of|gemeindeverwaltung (von|der gemeinde))\s+",
    re.IGNORECASE,
)
# these are also names (Ciudad de México, City of London): a title only of a place that has the rest
# as a name of its own
_BODY_OR_NAME = re.compile(r"(distrito( de)?|ciudad de|cidade de|city of)\s+", re.IGNORECASE)
_BODY_AFTER = re.compile(r"\s+municipality$", re.IGNORECASE)


def bare(text, own, others=frozenset()):
    """`text` without what makes it a title; `own` the pack's stored name and `others` the city_key
    of the place's other names. `text` itself where nothing does."""
    name = text
    if not _COMMA.search(own):
        head, *rest = _COMMA.split(name, maxsplit=1)
        if rest and not _INITIALS.fullmatch(rest[0]) and head.count("(") == head.count(")"):
            name = head
    if not _BRACKET.search(own):
        name = _REMARK.sub("", name)
    if not _BODY.match(own):
        name = _BODY.sub("", name, count=1)
    for pattern in (_BODY_OR_NAME, _BODY_AFTER):
        cut = pattern.sub("", name, count=1) if not pattern.search(own) else name
        if cut != name and city_key(cut) in others:
            name = cut
    name = name.strip(" ,")
    return name if any(c.isalpha() for c in name) else text


def plain(group, cands):
    """The candidates [[tag, text, kind, source, mul]] of a feature with every display name that is a
    title replaced by the bare name, and the title an alias. A single Latin letter is dropped where
    the stored name is longer (GeoNames has "v" for Útica)."""
    stored = [c[1] for c in cands if c[3].startswith("pack:")]
    if group not in PLACES or not stored:
        return cands
    own, out = stored[0], []
    for c in cands:
        tag, text, kind, source, mul = c
        if len(text) == 1 < len(own) and text.isascii():
            continue
        out.append(c)
        if kind not in DISPLAY or text in stored:
            continue
        rest = [o[1] for o in cands if o[1] != text]
        name = bare(text, own, {city_key(o) for o in rest})
        if name == text and text[0] not in "([":  # "[ˈmɛdʑu.ɡɔːrjɛ]" is how to say it
            continue
        c[2] = ALIAS
        if (part := _REMARK.search(text)) and city_key(part[1]) == city_key(own):
            continue
        if name != text and (language_key(tag) != "en" or _known(name, rest)):
            out.append([tag, name, kind, source, mul])
    return out


def _known(name, others):
    """Whether `name` could be one of the place's `others`, those in Latin letters."""
    from packbuild.quality_names import alike

    others = [o for o in others if tags.detect_script(o) == "Latn"]
    others = [bare(o, "") for o in others]
    return tags.detect_script(name) != "Latn" or any(alike(name, o) for o in others)
