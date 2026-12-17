"""The romanisation schemes of the English fallback, and which one a name takes: by its script and
the feature's region, as placewise-data's decision records propose (0056-0065, proposed;
docs/naming.md, "English fallback").

- Han in CN: `hanyu-pinyin` (0057); in TW: `hanyu-pinyin-tw` (0058); pypinyin (MIT), pinned;
- Cyrillic, by the name's language (0060): ru `bgn-pcgn-ru`, uk `ua-national-2010`, bg
  `bg-streamlined`, sr `sr-latin`, mk `mk-ungegn-1977`; tables written here;
- Hangul in KR: `rr-2000` (0063), written here;
- kana-only Japanese: `ja-romaji-2025` (0062), written here.

Every other script and region (Arabic script 0061, Thai 0064, Hebrew, Greek, Indic and the others
0065, Japanese with kanji, Korean in KP, Chinese in HK and MO 0059 and outside the Chinese-speaking
regions 0057) has no computed fallback: its source romanisation, where one exists, is the
fallback. `NATIONAL_FIRST`: the languages whose computed national form ranks above GeoNames' (0060).
"""

from ... import tags
from . import cyrillic, han, hangul, kana

NATIONAL_FIRST = frozenset({"uk"})
RULE = "0056"  # placewise-data's record of the English fallback
RECORDS = {
    han.ID: "0057", han.ID_TW: "0058", hangul.ID: "0063", kana.ID: "0062",
    **dict.fromkeys(cyrillic.SCHEMES.values(), "0060"),
}  # fmt: skip


def choose(text, tag, region):
    """(scheme id, romanised text) for a name in `tag` of a feature in `region`, or None."""
    country = region.split("-")[0]
    script = tags.detect_script(text)
    language = tags.language(tag)
    if script == "Hani" and country in ("CN", "TW"):
        taiwan = country == "TW"
        return _named(han.ID_TW if taiwan else han.ID, han.romanize(text, _simplify(), taiwan))
    if script == "Cyrl" and language in cyrillic.SCHEMES:
        return _named(cyrillic.SCHEMES[language], cyrillic.romanize(text, language))
    if script == "Hang" and country == "KR":
        return _named(hangul.ID, hangul.romanize(text))
    if script == "Jpan" and country == "JP" and kana.is_kana(text):
        return _named(kana.ID, kana.romanize(text))
    return None


def _named(scheme, text):
    return (scheme, text) if text else None


_TRAD_TO_SIMP = None


def use_cldr(cldr_zip):
    """Read Traditional characters as their Simplified forms from CLDR's transform (han.romanize's
    `simplify`); without it pypinyin reads them as they are."""
    import re
    import zipfile

    global _TRAD_TO_SIMP
    with zipfile.ZipFile(cldr_zip) as z:
        xml = z.read("common/transforms/Simplified-Traditional.xml").decode("utf-8")
    table = {}
    for line in xml.splitlines():
        line = line.split("#", 1)[0].strip().rstrip(";").strip()
        m = re.fullmatch(r"(\S)\s*(↔|→|←)\s*(\S)", line)
        if m and m.group(1) != m.group(3) and m.group(2) in ("↔", "←"):
            table.setdefault(ord(m.group(3)), m.group(1))
    _TRAD_TO_SIMP = table


def _simplify():
    table = _TRAD_TO_SIMP
    return (lambda t: t.translate(table)) if table else (lambda t: t)
