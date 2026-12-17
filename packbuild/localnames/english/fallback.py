"""The English fallback of a feature without an English name (docs/naming.md, "English
fallback"; placewise-data decisions 0056-0065, proposed): one `en` entry of kind
`transliteration`, never a display name, added to the names table by packbuild.localnames.ship.

A feature needs one when it has no English display name and the name it shows (its first display
name in a local language, else its stored `und` name) is not in Latin script. The fallback is,
first found (0056):

1. its stored name when that is in Latin script (a GeoNames place's main name, mostly the
   BGN/PCGN or national romanisation), source kept;
2. GeoNames' pinyin (`zh-Latn-pinyin`, source `geonames`);
3. a national romanisation among its entries (Japan Post's romaji `ja-Latn`, Taiwan MOI's
   `zh-Latn-pinyin`), source kept;
4. the name romanised by its region's scheme (packbuild.localnames.english.schemes), source
   `romanized:<scheme>`; first of all for a Ukrainian name, whose national system is the law and
   whose GeoNames forms often follow superseded systems (0060).

`classify` says which class a feature's English is in, for the gap measure (english.gap).
"""

from .. import tags
from . import schemes

KIND = "transliteration"
PREFIX = "romanized:"
NATIONAL = ("japanpost-ken-all-rome", "moi-place-name-romanization")
DISPLAY = ("official", "local")
# classes, best first
ENGLISH, SOURCE, COMPUTED, LATIN, MISSING = "english", "source", "romanized", "latin", "missing"
CLASSES = (ENGLISH, SOURCE, COMPUTED, LATIN, MISSING)


def _english(tag):
    return tags.language(tag) == "en"


def shown(entries):
    """The name a feature shows without English: its first display name in a local language
    (`where` location, not `und`), else its stored `und` name; (tag, text) or None."""
    for tag, text, kind, _source, where in entries:
        if kind in DISPLAY and where == "location" and tag != tags.UND and not _english(tag):
            return tag, text
    for tag, text, _kind, _source, _where in entries:
        if tag == tags.UND:
            return tag, text
    return None


def find(entries, region):
    """(text, source) of the fallback for a feature's entries, or None (module docstring)."""
    got = shown(entries)
    if got is None or tags.detect_script(got[1]) == "Latn":
        return None
    computed = schemes.choose(got[1], got[0], region)
    if computed and tags.language(got[0]) in schemes.NATIONAL_FIRST:
        return computed[1], PREFIX + computed[0]
    for tag, text, _kind, source, _where in entries:
        if tag == tags.UND and tags.detect_script(text) == "Latn":
            return text, source
    # a romanisation is in Latin script whatever its tag says (GeoNames tags Han names pinyin too)
    for tag, text, _kind, source, _where in entries:
        if tag == "zh-Latn-pinyin" and source == "geonames" and tags.detect_script(text) == "Latn":
            return text, source
    for want in NATIONAL:
        for tag, text, _kind, source, _where in entries:
            if source == want and tags.split(tag)[1] == "Latn" and tags.detect_script(text) == "Latn":
                return text, source
    if computed:
        return computed[1], PREFIX + computed[0]
    return None


def extend(entries, region):
    """`entries` with the fallback added (after the last entry tagged `en` or before, by tag), and
    the feature's class. An English alias of the same text gives way to it (a names table holds a
    (tag, text) once): the name stays searchable, now marked as the fallback."""
    if any(kind in DISPLAY and _english(tag) for tag, _t, kind, _s, _w in entries):
        return entries, ENGLISH
    found = find(entries, region)
    if found is None:
        got = shown(entries)
        latin = got is not None and tags.detect_script(got[1]) == "Latn"
        return entries, LATIN if latin else MISSING
    text, source = found
    entries = [e for e in entries if (e[0], e[1]) != ("en", text)]
    at = 0
    for i, (tag, *_rest) in enumerate(entries):
        if tag <= "en":
            at = i + 1
    row = ("en", text, KIND, source, "location")
    return [*entries[:at], row, *entries[at:]], COMPUTED if source.startswith(PREFIX) else SOURCE


def decisions(entries):
    """The placewise-data records a feature's English fallback applies: the rule (0056) and its
    scheme's record; none without a fallback."""
    for tag, _text, kind, source, _where in entries:
        if tag == "en" and kind == KIND:
            scheme = source.removeprefix(PREFIX) if source.startswith(PREFIX) else None
            return [schemes.RULE, *([schemes.RECORDS[scheme]] if scheme in schemes.RECORDS else [])]
    return []


def classify(entries):
    """A names-table feature's class: `english` (an English display name), `source` or
    `romanized` (its English fallback's origin), `latin` (no English, shown in Latin script) or
    `missing`."""
    if any(kind in DISPLAY and _english(tag) for tag, _t, kind, _s, _w in entries):
        return ENGLISH
    for tag, _text, kind, source, _where in entries:
        if tag == "en" and kind == KIND:
            return COMPUTED if source.startswith(PREFIX) else SOURCE
    got = shown(entries)
    return LATIN if got is not None and tags.detect_script(got[1]) == "Latn" else MISSING
