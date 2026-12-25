"""What a metro area is called: "Istanbul metro area" in English, and in the languages below the
city's own name with the term beside it, "İstanbul (metropol alanı)", which needs no case endings or
articles. A place whose languages have no term here answers in English.

The terms are the everyday words for a big city with its surroundings, not the title of an official
body (Germany's Metropolregionen, France's métropoles, India's urban agglomerations)."""

ENGLISH = "{} metro area"
TERMS = {
    "ar": "منطقة حضرية",
    "bn": "মহানগর এলাকা",
    "ca": "àrea metropolitana",
    "cs": "metropolitní oblast",
    "da": "storbyområde",
    "de": "Ballungsraum",
    "el": "μητροπολιτική περιοχή",
    "es": "área metropolitana",
    "fa": "منطقه کلان‌شهری",
    "fi": "kaupunkiseutu",
    "fr": "aire métropolitaine",
    "he": "מטרופולין",
    "hi": "महानगर क्षेत्र",
    "hr": "metropolitansko područje",
    "hu": "agglomeráció",
    "id": "wilayah metropolitan",
    "it": "area metropolitana",
    "ja": "都市圏",
    "ko": "도시권",
    "ms": "kawasan metropolitan",
    "nb": "storbyområde",
    "nl": "grootstedelijk gebied",
    "pl": "obszar metropolitalny",
    "pt": "área metropolitana",
    "ro": "zonă metropolitană",
    "ru": "агломерация",
    "sk": "metropolitná oblasť",
    "sv": "storstadsområde",
    "th": "เขตมหานคร",
    "tr": "metropol alanı",
    "uk": "агломерація",
    "vi": "vùng đô thị",
    "zh-Hans": "都市圈",
    "zh-Hant": "都會區",
}
JOINED = frozenset(("ja", "zh-Hans", "zh-Hant"))  # written without a space or brackets: 東京都市圏


def term(tag):
    """(the language of TERMS a BCP-47 tag falls under, its term), or None: "es-MX" is "es"."""
    while tag:
        if tag in TERMS:
            return tag, TERMS[tag]
        tag = tag.rpartition("-")[0]
    return None


def names(city):
    """[(tag, name)] of the metro area of a city named {tag: name}, English first."""
    out = [("en", ENGLISH.format(city["en"]))] if "en" in city else []
    for tag, text in sorted(city.items()):
        if (found := term(tag)) is not None:
            base, word = found
            if base == "ja":  # 東京都 and 大阪市 are 東京 and 大阪 in 都市圏's name
                text = text[:-1] if len(text) > 2 and text[-1] in "都市" else text
            elif base.startswith("zh"):
                text = text[:-1] if len(text) > 2 and text[-1] == "市" else text
            out.append((tag, f"{text}{word}" if base in JOINED else f"{text} ({word})"))
    return out
