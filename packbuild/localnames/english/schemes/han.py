"""Hanyu Pinyin for Chinese place names: readings from pypinyin (MIT; its phrase and character
tables, pinned in pyproject.toml's `names` group). Traditional characters are read as their
Simplified forms (CLDR's Simplified-Traditional transform), so pypinyin's phrase readings apply
(長安 is Chang'an). No tone marks, ü kept, the syllables of the specific joined, an apostrophe
before a syllable starting a, o or e inside a word (Xi'an).

- `hanyu-pinyin` (mainland China, placewise-data 0057, proposed): GB/T 16159-2012, the
  administrative generic (市, 县, 区 ...) written apart in pinyin and capitalised ("Sansha Shi");
  a name with no generic joined ("Liuzhi"). A generic fused into a name (王村镇's 村) is not told
  apart: only the last generic is.
- `hanyu-pinyin-tw` (Taiwan, 0058, proposed): the specific as above and the generic translated by
  the MOI's table (標準地名譯寫準則 art. 6-9) into English ("Xinying District").
"""

ID, ID_TW = "hanyu-pinyin", "hanyu-pinyin-tw"
TW_GENERICS = {"市": "City", "縣": "County", "鄉": "Township", "鎮": "Township", "區": "District",
               "村": "Village", "里": "Village", "县": "County", "乡": "Township", "镇": "Township",
               "区": "District"}  # fmt: skip
# administrative generics, longest first: Simplified and Traditional forms
GENERICS = (
    "特别行政区", "特別行政區", "自治县", "自治縣", "自治州", "自治旗", "自治区", "自治區", "街道", "地区",
    "地區", "林区", "林區", "新区", "新區", "社区", "社區", "苏木", "嘎查", "省", "市", "县", "縣", "区",
    "區", "镇", "鎮", "乡", "鄉", "村", "里", "旗", "盟", "州",
)  # fmt: skip
_VOWEL_START = ("a", "o", "e")


def _syllables(text, simplify):
    from pypinyin import Style, lazy_pinyin

    return lazy_pinyin(simplify(text), style=Style.NORMAL, v_to_u=True, errors="default")


def _word(syllables):
    out = ""
    for s in syllables:
        if out and s[:1] in _VOWEL_START and out[-1].isalpha():
            out += "'"
        out += s
    return out[:1].upper() + out[1:]


def romanize(text, simplify=lambda t: t, taiwan=False):
    """`text` (a Chinese place name) in Hanyu Pinyin (`taiwan`: with the generic in English);
    None when it has no Han characters. `simplify` maps Traditional characters to Simplified
    ones."""
    text = text.strip()
    if not any("㐀" <= c <= "鿿" or "\U00020000" <= c <= "\U0003134f" for c in text):
        return None
    generic = next((g for g in GENERICS if text.endswith(g) and len(text) > len(g)), None)
    specific = text[: len(text) - len(generic)] if generic else text
    words = [w for w in specific.split() if w]
    parts = [_word(_syllables(w, simplify)) for w in words]
    if generic:
        english = TW_GENERICS.get(generic) if taiwan else None
        parts.append(english or _word(_syllables(generic, simplify)))
    return " ".join(p for p in parts if p) or None
