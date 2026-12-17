"""Japanese place names written in kana only (scheme `ja-romaji-2025`, placewise-data 0062,
proposed): the Hepburn-based table of the Cabinet notice of 22 December 2025 (shi, chi, tsu, fu,
ji; ん always "n"; written here from the table, no third-party code), long vowels unmarked (おお,
おう "o"; うう "u"; the long-vowel mark ー dropped) except the い-row's and えい ("ii", "ei"), a
small っ doubling the next consonant (っち "tch"). A name with kanji needs its reading, which only
a dictionary gives: none here (its source romanisation answers instead).
"""

ID = "ja-romaji-2025"
_BASE = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o", "か": "ka", "き": "ki", "く": "ku",
    "け": "ke", "こ": "ko", "が": "ga", "ぎ": "gi", "ぐ": "gu", "げ": "ge", "ご": "go",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so", "ざ": "za", "じ": "ji",
    "ず": "zu", "ぜ": "ze", "ぞ": "zo", "た": "ta", "ち": "chi", "つ": "tsu", "て": "te",
    "と": "to", "だ": "da", "ぢ": "ji", "づ": "zu", "で": "de", "ど": "do", "な": "na",
    "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no", "は": "ha", "ひ": "hi", "ふ": "fu",
    "へ": "he", "ほ": "ho", "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po", "ま": "ma", "み": "mi",
    "む": "mu", "め": "me", "も": "mo", "や": "ya", "ゆ": "yu", "よ": "yo", "ら": "ra",
    "り": "ri", "る": "ru", "れ": "re", "ろ": "ro", "わ": "wa", "ゐ": "i", "ゑ": "e", "を": "o",
    "ん": "n", "ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o", "ゔ": "vu",
}  # fmt: skip
_SMALL_Y = {"ゃ": "a", "ゅ": "u", "ょ": "o"}
_PALATAL = {"し": "sh", "ち": "ch", "じ": "j", "ぢ": "j"}


def _hiragana(text):
    """Katakana as hiragana (the blocks are 0x60 apart)."""
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def is_kana(text):
    letters = [c for c in text if not c.isspace() and c not in "ー・"]
    return bool(letters) and all("ぁ" <= c <= "ヺ" for c in letters)


def romanize(text):
    """`text` (kana only) in Hepburn; None for anything else."""
    if not is_kana(text):
        return None
    kana = _hiragana(text).replace("ー", "").replace("・", " ")
    out, i, double = [], 0, False
    while i < len(kana):
        c = kana[i]
        if c == "っ":
            double = True
            i += 1
            continue
        nxt = kana[i + 1] if i + 1 < len(kana) else ""
        if nxt in _SMALL_Y and c in _BASE:
            base = _BASE[c]
            syl = _PALATAL.get(c, base[:-1] + "y") + _SMALL_Y[nxt]
            i += 2
        else:
            syl = _BASE.get(c, c)
            i += 1
        if double and syl and syl[0].isalpha():
            syl = ("t" if syl.startswith("ch") else syl[0]) + syl
        double = False
        out.append(syl)
    word = "".join(out)
    for long, short in (("ou", "o"), ("oo", "o"), ("uu", "u")):
        word = word.replace(long, short)
    return " ".join(w[:1].upper() + w[1:] for w in word.split())
