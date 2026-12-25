"""Unit names: clean them for display as the record says, and compare names whatever their
spelling (accents, case, punctuation, and the words a record strips)."""

import re
import unicodedata
from difflib import SequenceMatcher

_SPACES = re.compile(r"\s+")
_LETTERS = str.maketrans(
    {"ı": "i", "ł": "l", "ø": "o", "đ": "d", "ð": "d", "ß": "ss", "æ": "ae", "œ": "oe", "þ": "th", "ə": "a"}
)
_ABBREVIATIONS = {"st": "saint", "sta": "santa", "sto": "santo", "gral": "general", "mt": "mount",
                  "gen": "general", "dr": "doctor", "pto": "puerto"}  # fmt: skip
SMALL = frozenset(
    ("de", "del", "la", "las", "los", "el", "y", "e", "da", "do", "das", "dos", "du", "des", "le", "les",
     "et", "di", "and", "of", "the", "al")
)  # fmt: skip
FUZZY = 0.84  # a similarity from here on is the same name in another spelling, given the place agrees
# a name that says what the place is, as Wikidata's labels do: "Selçuk district", "Mut (ilçe merkezi)",
# เทศบาลนครนนทบุรี (the city municipality of Nonthaburi), "Municipio de Azua", সাভার উপজেলা
# (Savar Upazila), "Gmina Zabierzów"
QUALIFIED = re.compile(
    r"\(.*\)|\b(sub-?)?(district|municipality|county|upazila|tehsil)$|^(เทศบาล|ตำบล)"
    r"|^((urban |rural )?gmina|(municipio|partido) de)\b"
    r"| (জেলা|উপজেলা|जिल्ला|नगरपालिका|දිස්ත්‍රික්කය|மாவட்டம்)$|^(تحصیل|ضلع) ",
    re.I,
)


def tidy(text):
    """A name as published, without stray spaces and with the dotted i some files decompose."""
    text = unicodedata.normalize("NFC", str(text)).replace("i\u0307", "i")
    return _SPACES.sub(" ", text).strip()


def title(text):
    """A name published in capitals, with capitals where people write them."""
    words = text.lower().split(" ")
    return " ".join(w if i and w in SMALL else _capital(w) for i, w in enumerate(words))


def _capital(word):
    return re.sub(r"(^|[-'’(/.])(\w)", lambda m: m[1] + m[2].upper(), word)


class Cleaner:
    """The record's `clean` rules applied to a name."""

    def __init__(self, rules):
        self.prefixes = sorted(rules.get("strip_prefix", ()), key=len, reverse=True)
        self.suffixes = sorted(rules.get("strip_suffix", ()), key=len, reverse=True)
        self.replace = [(re.compile(a), b) for a, b in rules.get("replace", ())]
        self.title = rules.get("title_case", False)
        self.spelling = rules.get("spelling", {})
        self.names = rules.get("names", {})

    def __call__(self, text):
        out = tidy(text)
        for pattern, to in self.replace:
            out = tidy(pattern.sub(to, out))
        for p in self.prefixes:
            if out.casefold().startswith(p.casefold()) and len(out) > len(p):
                out = out[len(p) :].strip()
                break
        for s in self.suffixes:
            if out.casefold().endswith(s.casefold()) and len(out) > len(s):
                out = out[: -len(s)].strip()
                break
        if self.title and out.isupper():
            out = title(out)
        return self.spelling.get(out, out) or tidy(text)


def key(text):
    """What two spellings of a name share: lower case, no accents, spaces or punctuation."""
    text = unicodedata.normalize("NFKD", str(text).casefold().translate(_LETTERS))
    text = "".join(c for c in text if not unicodedata.combining(c)).translate(_LETTERS)
    words = re.findall(r"\w+", text.replace("'", "").replace("’", "").replace("_", " "))
    return "".join(_ABBREVIATIONS.get(w, w) for w in words)


def bare(name, local):
    """Whether a name is only the local one without its accents: "Cesme" for Çeşme."""
    folded = unicodedata.normalize("NFKD", local.casefold().translate(_LETTERS))
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    return name != local and local.casefold() != folded and name.casefold() == folded


def similarity(a, b):
    """How alike two keys are, 0 to 1 (difflib's ratio); 0 for names too short to tell."""
    if a == b:
        return 1.0
    if min(len(a), len(b)) < 4:
        return 0.0
    m = SequenceMatcher(None, a, b, autojunk=False)
    return m.ratio() if m.real_quick_ratio() >= FUZZY and m.quick_ratio() >= FUZZY else 0.0


def script(text):
    """The script of a name's first letter, as Unicode names it: LATIN, THAI, CJK ..."""
    return next((unicodedata.name(c, "").split(" ")[0] for c in text if c.isalpha()), "")


def unlike(shown, official):
    """Whether a name is unlike every one of `official` in its script; None: none is in its script.
    One that says what the place is, "Kemer (lungsod)" or "Selçuk district", is unlike a name that
    doesn't."""
    if (noted := QUALIFIED.search(shown)) and not any(noted[0].casefold() in o.casefold() for o in official):
        return True
    same = [key(o) for o in official if script(o) == script(shown)]
    if not same:
        return None
    k = key(shown)
    return not any(
        similarity(k, o) >= FUZZY or (min(len(k), len(o)) >= 4 and (k in o or o in k)) for o in same
    )


def without(keys, words):
    """Keys, and each again without a word it starts or ends with (`words` are keys: "city", so that
    Bacoor City is Bacoor)."""
    out = set(keys)
    for k in keys:
        for w in words:
            for short in (k.removesuffix(w), k.removeprefix(w)):
                if len(short) >= 3:
                    out.add(short)
    return out
