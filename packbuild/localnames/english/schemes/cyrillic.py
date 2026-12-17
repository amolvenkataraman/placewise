"""Cyrillic place names in Latin script, by the name's language (tables written here from the
published systems; no third-party code):

- `bgn-pcgn-ru` Russian: BGN/PCGN 1947, as English-language maps write it: е and ё are "ye" and
  "yë" at the start of a word and after a vowel, й, ъ or ь (ё "yo" there, "o" after ж, ч, ш, щ,
  "yo" elsewhere, without the diaeresis), the hard and soft signs left out;
- `ua-national-2010` Ukrainian: the Cabinet of Ministers' resolution 55 of 27 January 2010
  (UNGEGN 2012): є, ї, й, ю, я as "ye", "yi", "y", "yu", "ya" at the start of a word and "ie",
  "i", "i", "iu", "ia" elsewhere; г "h", ґ "g", "зг" "zgh"; the soft sign and apostrophe left out;
- `bg-streamlined` Bulgarian: the Streamlined System (Transliteration Act 2009; UNGEGN 2012),
  "ия" at the end of a word "ia";
- `sr-latin` Serbian: the Serbian Latin alphabet, letter for letter;
- `mk-ungegn-1977` Macedonian: the system the UN adopted in 1977.

placewise-data 0060 (proposed) chooses by the name's language. Its other schemes (Belarusian
`by-national-2007`; BGN/PCGN for Kazakh, Kyrgyz, Tajik and Mongolian) are not written yet: such a
name is left to its source romanisation.
"""

SCHEMES = {"ru": "bgn-pcgn-ru", "uk": "ua-national-2010", "bg": "bg-streamlined", "sr": "sr-latin",
           "mk": "mk-ungegn-1977"}  # fmt: skip


def _pairs(letters, latin):
    """{Cyrillic letter: Latin}: `latin` one item per letter, space-separated ("_": nothing)."""
    return dict(zip(letters, latin.split(), strict=True))


_RU = _pairs(
    "абвгджзийклмнопрстуфхцчшщъыьэюя",
    "a b v g d zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya",
)
_UK = _pairs(
    "абвгґдежзиіклмнопрстуфхцчшщь", "a b v h g d e zh z y i k l m n o p r s t u f kh ts ch sh shch _"
)
_UK_INITIAL = {"є": "ye", "ї": "yi", "й": "y", "ю": "yu", "я": "ya"}
_UK_INNER = {"є": "ie", "ї": "i", "й": "i", "ю": "iu", "я": "ia"}
_BG = _pairs(
    "абвгдежзийклмнопрстуфхцчшщъьюя", "a b v g d e zh z i y k l m n o p r s t u f h ts ch sh sht a y yu ya"
)
_SR = _pairs(
    "абвгдђежзијклљмнњопрстћуфхцчџш", "a b v g d đ e ž z i j k l lj m n nj o p r s t ć u f h c č dž š"
)
_MK = _pairs(
    "абвгдѓежзѕијклљмнњопрстќуфхцчџш",
    "a b v g d gj e zh z dz i j k l lj m n nj o p r s t kj u f h c ch dj sh",
)
_RU_VOWELS = set("аеёиоуыэюя")
_APOSTROPHES = "'’ʼ"


def _case(out, src):
    """`out` with `src`'s case: capitalised after an uppercase letter."""
    if not out or not src.isupper():
        return out
    return out[0].upper() + out[1:]


def _ru(word):
    out = []
    for i, ch in enumerate(word):
        low = ch.lower()
        prev = word[i - 1].lower() if i else ""
        if low in "её":
            start = not prev or prev in _RU_VOWELS or prev in "йъь"
            t = ("ye" if start else "e") if low == "е" else ("o" if prev in "жчшщ" and not start else "yo")
        else:
            t = _RU.get(low)
        out.append(ch if t is None else "" if t == "_" else _case(t, ch))
    return "".join(out)


def _uk(word):
    out = []
    lower = word.lower()
    i = 0
    while i < len(word):
        ch, low = word[i], lower[i]
        if lower.startswith("зг", i):
            out.append(_case("zgh", ch))
            i += 2
            continue
        if low in _APOSTROPHES:
            i += 1
            continue
        t = (_UK_INITIAL if i == 0 else _UK_INNER)[low] if low in _UK_INITIAL else _UK.get(low)
        out.append(ch if t is None else "" if t == "_" else _case(t, ch))
        i += 1
    return "".join(out)


def _table(table, ending=None):
    def run(word):
        low = word.lower()
        tail = ""
        if ending and low.endswith(ending[0]) and len(low) > len(ending[0]):
            word, tail = word[: -len(ending[0])], ending[1]
        out = []
        for ch in word:
            t = table.get(ch.lower())
            out.append(ch if t is None else _case(t, ch))
        return "".join(out) + tail

    return run


_WORD = {"ru": _ru, "uk": _uk, "bg": _table(_BG, ("ия", "ia")), "sr": _table(_SR), "mk": _table(_MK)}


def romanize(text, language):
    """`text` in its language's scheme; None for a language without one."""
    run = _WORD.get(language)
    if run is None:
        return None
    out, word = [], []
    for ch in text:
        if ch.isalpha() or ch in _APOSTROPHES:
            word.append(ch)
        else:
            if word:
                out.append(run("".join(word)))
                word = []
            out.append(ch)
    if word:
        out.append(run("".join(word)))
    return "".join(out)
