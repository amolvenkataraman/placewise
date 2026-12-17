"""Korean place names in the Revised Romanization of Korean (scheme `rr-2000`, placewise-data 0063;
Ministry of Culture and Tourism notice 2000-8; written here from the notice, no third-party code).

Each syllable block is split into its jamo (Unicode's Hangul syllable arithmetic). Initial and
final consonants take their own letters (ㄱ g/k, ㄷ d/t, ㅂ b/p, ㄹ r/l); a final consonant before
a vowel-initial syllable (ㅇ) moves to it; the commonest sound changes the notice writes are
applied inside a word: nasalisation before ㄴ and ㅁ (ㄱ ng, ㄷ n, ㅂ m), ㄴ and ㄹ together as
"ll", and ㄹ after ㄴ, ㅁ, ㅇ, ㄱ, ㅂ as n. An administrative unit (특별자치도, 특별자치시, 특별시,
광역시, 도, 시, 군, 구, 읍, 면, 동, 리, 가) after a name of two syllables or more is set apart by a
hyphen, with no sound change across it ("Hahoe-dong", "Busan-gwangyeoksi"), as the notice's rule
5 writes units. Digits stay.
"""

ID = "rr-2000"
_INITIAL = [
    "g",
    "kk",
    "n",
    "d",
    "tt",
    "r",
    "m",
    "b",
    "pp",
    "s",
    "ss",
    "",
    "j",
    "jj",
    "ch",
    "k",
    "t",
    "p",
    "h",
]
_VOWEL = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi",
          "yu", "eu", "ui", "i"]  # fmt: skip
# finals by index (0: none): their letter at the end of a word or before a consonant
_FINAL = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t",
          "t", "ng", "t", "t", "k", "t", "p", "t"]  # fmt: skip
# the initial (index into _INITIAL) a final moves to before a vowel-initial syllable
_CARRY = {1: 0, 2: 1, 4: 2, 7: 3, 8: 5, 16: 6, 17: 7, 19: 9, 20: 10, 22: 12, 23: 14, 24: 15, 25: 16,
          26: 17, 27: 18}  # fmt: skip
UNITS = ("특별자치도", "특별자치시", "특별시", "광역시", *"도시군구읍면동리가")


def _jamo(ch):
    code = ord(ch) - 0xAC00
    if not 0 <= code < 11172:
        return None
    return code // 588, (code % 588) // 28, code % 28


def _word(text):
    blocks = [_jamo(c) for c in text]
    out = []
    for i, ch in enumerate(text):
        b = blocks[i]
        if b is None:
            out.append(ch)
            continue
        ini, vow, fin = b
        prev = blocks[i - 1] if i else None
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        # the initial, after the previous syllable's final
        letter = _INITIAL[ini]
        if prev is not None:
            pf = prev[2]
            if ini == 11 and pf in _CARRY:  # carried over (ㅇ initial)
                letter = _INITIAL[_CARRY[pf]]
            elif ini == 5:  # ㄹ
                letter = "l" if _FINAL[pf] == "l" or pf == 4 else "n" if pf in (16, 21, 1, 17) else "r"
            elif ini == 2 and _FINAL[pf] == "l":
                letter = "l"
        elif ini == 5:
            letter = "r"
        final = ""
        if fin:
            if nxt is not None and nxt[0] == 11 and fin in _CARRY:
                final = ""  # moves to the next syllable
            elif nxt is not None and nxt[0] in (2, 5, 6) and _FINAL[fin] in ("k", "t", "p"):
                final = {"k": "ng", "t": "n", "p": "m"}[_FINAL[fin]]
            elif nxt is not None and nxt[0] == 5 and fin == 4:  # ㄴ before ㄹ
                final = "l"
            else:
                final = _FINAL[fin]
        out.append(letter + _VOWEL[vow] + final)
    word = "".join(out)
    return word[:1].upper() + word[1:]


def romanize(text):
    """`text` (a Korean place name in Hangul) in the Revised Romanization; None without Hangul."""
    if not any(_jamo(c) for c in text):
        return None
    words = []
    for w in text.split():
        unit = next((u for u in UNITS if w.endswith(u) and len(w) - len(u) >= 2), None)
        if unit:
            words.append(f"{_word(w[: -len(unit)])}-{_word(unit).lower()}")
        else:
            words.append(_word(w))
    return " ".join(words)
