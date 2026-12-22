"""BCP-47 language tags for name candidates: every source's language code, canonical.

Sources label names differently: GeoNames with ISO 639-1/2/3 codes, a few with a region or script
("zh-CN", "sr-Latn") and pseudo-languages for codes and links ("iata", "wkdt", "link"); Wikidata
with Wikimedia's language codes ("zh-hant", "sr-ec", "be-tarask", "mul"); CLDR with its locale ids
("zh_Hant_HK"); Natural Earth with a column suffix ("NAME_ZHT"). `canonical` turns each into one
tag: language lower-case (CLDR's languageAlias applied, so "fra" is "fr" and "iw" is "he"), Script
title-case, REGION upper-case, variants lower-case. A region without a script gets the script CLDR's
likelySubtags gives that language in that region where the language is written in more than one
(zh-TW is zh-Hant-TW), so Simplified and Traditional Chinese never share a tag by accident.
"""

import re

from ..languages import ONE_NAME_COUNTRIES

UND = "und"  # undetermined: a name whose language the source doesn't give
MUL = "mul"  # Wikidata's "multiple languages" label: one spelling valid in many languages

# Wikimedia language codes that are not BCP-47 (or not canonical), from
# https://meta.wikimedia.org/wiki/Special_language_codes (retrieved 2026-12-15)
WIKIMEDIA = {
    "sr-ec": "sr-Cyrl",
    "sr-el": "sr-Latn",
    "sh-cyrl": "sh-Cyrl",
    "zh-min-nan": "nan",
    "zh-classical": "lzh",
    "zh-yue": "yue",
    "simple": None,  # Simple English Wikipedia: not a language
    "be-x-old": "be-tarask",
    "cbk-zam": "cbk",
    "map-bms": "jv-x-bms",
    "roa-tara": "it-x-tara",
    "roa-rup": "rup",
    "fiu-vro": "vro",
    "bat-smg": "sgs",
    "nds-nl": "nds-NL",
    "crh-ro": "crh-RO",
    "nan-hani": "nan-Hani",
}

# GeoNames' pseudo-languages: codes, links and identifiers rather than names in a language
# (https://download.geonames.org/export/dump/readme.txt, retrieved 2026-12-15)
GEONAMES_CODES = frozenset(
    {"post", "iata", "icao", "faac", "tcid", "unlc", "abbr", "link", "wkdt", "lauc", "nuts", "geoid", "uicn",
     "fr_1793", "phon"}
)  # fmt: skip
GEONAMES_PINYIN = "piny"  # Hanyu Pinyin romanisation of a Chinese name

# Natural Earth's NAME_<suffix> columns
NATURAL_EARTH = {
    "ar": "ar", "bn": "bn", "de": "de", "el": "el", "en": "en", "es": "es", "fa": "fa", "fr": "fr",
    "he": "he", "hi": "hi", "hu": "hu", "id": "id", "it": "it", "ja": "ja", "ko": "ko", "nl": "nl",
    "pl": "pl", "pt": "pt", "ru": "ru", "sv": "sv", "tr": "tr", "uk": "uk", "ur": "ur", "vi": "vi",
    "zh": "zh-Hans", "zht": "zh-Hant",
}  # fmt: skip

# languages written in more than one script, whose region implies one (CLDR likelySubtags);
# used when a tag has a region and no script
MULTI_SCRIPT = frozenset(
    {"zh", "sr", "az", "uz", "bs", "pa", "kk", "mn", "ms", "sd", "ks", "ha", "yue", "ff"}
)

_PART = re.compile(r"[-_]")


def split(tag):
    """(language, script, region, variants) of a canonical tag; "" for a missing part."""
    parts = tag.split("-")
    language, script, region, variants = parts[0], "", "", []
    for p in parts[1:]:
        if not script and not region and len(p) == 4 and p.isalpha():
            script = p
        elif not region and ((len(p) == 2 and p.isalpha()) or (len(p) == 3 and p.isdigit())):
            region = p
        else:
            variants.append(p)
    return language, script, region, variants


def join(language, script="", region="", variants=()):
    return "-".join(p for p in (language, script, region, *variants) if p)


class Canon:
    """Canonicalises tags with CLDR's alias and likely-script tables (`aliases` {code: tag},
    `likely` {"zh-TW": "zh-Hant-TW", ...}); both may be empty (tests)."""

    def __init__(self, aliases=None, likely=None):
        self.aliases = aliases or {}
        self.likely = likely or {}
        self._cache = {}

    def __call__(self, code):
        """The canonical tag of a code, or None when it names no language."""
        if code in self._cache:
            return self._cache[code]
        out = self._canonical(code)
        self._cache[code] = out
        return out

    def _canonical(self, code):
        code = (code or "").strip()
        if not code:
            return UND
        low = code.lower().replace("_", "-")
        if low in WIKIMEDIA:
            low = WIKIMEDIA[low]
            if low is None:
                return None
            low = low.lower()
        parts = _PART.split(low)
        if x := next((i for i, p in enumerate(parts) if p == "x"), None):  # private use: keep as is
            head, private = parts[:x], parts[x:]
        else:
            head, private = parts, []
        language = head[0]
        if not re.fullmatch(r"[a-z]{2,3}", language) and language not in (UND, MUL):
            return None
        alias = self.aliases.get(language)
        script, region, variants = "", "", []
        if alias:
            a_lang, a_script, a_region, _ = split(alias)
            language, script, region = a_lang, a_script, a_region
        for p in head[1:]:
            if len(p) == 4 and p.isalpha():
                script = p.title()
            elif (len(p) == 2 and p.isalpha()) or (len(p) == 3 and p.isdigit()):
                region = p.upper()
            else:
                variants.append(p)
        if region and not script and language in MULTI_SCRIPT:
            likely = self.likely.get(f"{language}-{region}") or self.likely.get(language)
            if likely:
                script = split(likely)[1]
        return join(language, script, region, [*variants, *private])


def language(tag):
    """The language subtag of a canonical tag."""
    return tag.split("-", 1)[0]


def script_of(tag):
    return split(tag)[1]


def detect_script(text):
    """A coarse script for a name, from its letters: "Latn", "Cyrl", "Arab", "Hani", "Kana" (any
    Japanese kana), "Hang", "Grek", "Hebr", "Deva", "Thai", "Geor", "Armn", ... or "" (no letters,
    or a mix of several). Han characters are "Hani" whatever their variant."""
    found = set()
    for ch in text:
        cp = ord(ch)
        # Han newer than this Python's Unicode tables (Extension H on 3.10, J on today's Pythons)
        # reads as no letter, so a Han block counts whatever isalpha says.
        if not ch.isalpha() and _block(cp) != "Hani":
            continue
        found.add(_block(cp))
        if len(found) > 2:
            break
    found.discard("")
    if "Kana" in found and found <= {"Kana", "Hani"}:
        return "Jpan"
    if found == {"Hang", "Hani"}:
        return "Kore"
    return found.pop() if len(found) == 1 else ""


_BLOCKS = (
    (0x0000, 0x024F, "Latn"), (0x0370, 0x03FF, "Grek"), (0x0400, 0x052F, "Cyrl"), (0x0530, 0x058F, "Armn"),
    (0x0590, 0x05FF, "Hebr"), (0x0600, 0x06FF, "Arab"), (0x0700, 0x074F, "Syrc"), (0x0750, 0x077F, "Arab"),
    (0x0780, 0x07BF, "Thaa"), (0x0900, 0x097F, "Deva"), (0x0980, 0x09FF, "Beng"), (0x0A00, 0x0A7F, "Guru"),
    (0x0A80, 0x0AFF, "Gujr"), (0x0B00, 0x0B7F, "Orya"), (0x0B80, 0x0BFF, "Taml"), (0x0C00, 0x0C7F, "Telu"),
    (0x0C80, 0x0CFF, "Knda"), (0x0D00, 0x0D7F, "Mlym"), (0x0D80, 0x0DFF, "Sinh"), (0x0E00, 0x0E7F, "Thai"),
    (0x0E80, 0x0EFF, "Laoo"), (0x0F00, 0x0FFF, "Tibt"), (0x1000, 0x109F, "Mymr"), (0x10A0, 0x10FF, "Geor"),
    (0x1100, 0x11FF, "Hang"), (0x1200, 0x139F, "Ethi"), (0x1780, 0x17FF, "Khmr"), (0x1800, 0x18AF, "Mong"),
    (0x1E00, 0x1EFF, "Latn"), (0x1F00, 0x1FFF, "Grek"), (0x2D30, 0x2D7F, "Tfng"), (0x3040, 0x30FF, "Kana"),
    (0x3100, 0x312F, "Bopo"), (0x3130, 0x318F, "Hang"), (0x3400, 0x4DBF, "Hani"), (0x4E00, 0x9FFF, "Hani"),
    (0xA000, 0xA4CF, "Yiii"), (0xAC00, 0xD7AF, "Hang"), (0xF900, 0xFAFF, "Hani"), (0xFB50, 0xFDFF, "Arab"),
    (0xFE70, 0xFEFF, "Arab"), (0xFF00, 0xFFEF, "Latn"), (0x20000, 0x3347F, "Hani"),
)  # fmt: skip


def _block(cp):
    for lo, hi, name in _BLOCKS:
        if lo <= cp <= hi:
            return name
    return ""


class Local:
    """Whether a candidate is in one of its country's local languages (`local` {iso2: [tags]};
    `likely` CLDR's likely subtags)."""

    def __init__(self, local, likely):
        self.local = {c: [split(t) for t in ts] for c, ts in local.items()}
        self.likely = likely

    def _script(self, language, script):
        return script or split(self.likely.get(language, ""))[1]

    def beyond_english(self, country, admin1=""):
        """Whether a local language of the region (else the country) is another than English."""
        return any(lt[0] != "en" for lt in self.local.get(admin1) or self.local.get(country, ()))

    def matches(self, country, tag, name, admin1=""):
        """(local, local and not English): against the first-level region's languages where the
        list has them, else the country's."""
        language, script, _, _ = split(tag)
        candidates = self.local.get(admin1) or self.local.get(country, ())
        if language == MUL:  # Wikidata's one label for many languages: by its script
            got = detect_script(name)
            hit = [lt for lt in candidates if self._script(lt[0], lt[1]) == got]
            return bool(hit), any(lt[0] != "en" for lt in hit)
        for lt in candidates:
            if lt[0] != language:
                continue
            want = self._script(lt[0], lt[1])
            have = script or detect_script(name)
            if (
                have in ("Hani", "")
                or want in ("", "Jpan", "Kore")
                or have == want
                or (want in ("Hans", "Hant") and have == "Hani")
            ):
                return True, language != "en"
        return False, False


def one_name(country, tag):
    """Whether a display name tagged `tag` is the place's name in every language that has no form
    of its own: one of no stated language in Canada (languages.ONE_NAME_COUNTRIES)."""
    return tag == UND and country in ONE_NAME_COUNTRIES
