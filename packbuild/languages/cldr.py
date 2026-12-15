"""The CLDR seed of the language policy: CLDR territoryInfo's official and de facto official
languages per territory, the most spoken first, as canonical tags."""

import json
from pathlib import Path

from . import _ALPHA2, SCRIPT_REQUIRED

OFFICIAL = ("official", "de_facto_official")
# territories whose Traditional Chinese differs by region (CLDR's locales zh-Hant-HK, zh-Hant-MO)
_ZH_HANT_REGIONS = frozenset({"HK", "MO", "TW"})


def seed(territory_info, likely):
    """{alpha-2: [tag, ...]}: CLDR's official and de facto official languages of each territory,
    the most spoken first (its `_populationPercent`), else its most spoken language. Tags are made
    canonical; a language takes a script subtag where CLDR gives one, where the territory writes it
    in another script than the language's default (likelySubtags `<lang>-<territory>` against
    `<lang>`: Punjabi in Pakistan), where the territory lists it in several scripts (Serbian), and
    always for Chinese; Traditional Chinese takes its region in Hong Kong, Macau and Taiwan."""
    out = {}
    for code, info in territory_info.items():
        if not _ALPHA2.match(code) or code == "ZZ":
            continue
        rows = info.get("languagePopulation", {})
        ranked = sorted(rows.items(), key=lambda kv: (-float(kv[1].get("_populationPercent", 0)), kv[0]))
        chosen = [k for k, v in ranked if v.get("_officialStatus") in OFFICIAL] or [k for k, _ in ranked[:1]]
        scripted = {k.split("_")[0] for k in rows if "_" in k}
        tags = []
        for cldr in chosen:
            tag = _seed_tag(cldr, code, likely, scripted)
            if tag and tag not in tags:
                tags.append(tag)
        if tags:
            out[code] = tags
    return out


def _script_of(likely, tag):
    bits = likely.get(tag, "").split("-")
    return bits[1] if len(bits) > 1 and len(bits[1]) == 4 else None


def _seed_tag(cldr, territory, likely, scripted):
    parts = cldr.replace("_", "-").split("-")
    language = parts[0]
    if language == "und":
        return None
    script = next((p for p in parts[1:] if len(p) == 4), None)
    if script is None:
        here, default = _script_of(likely, f"{language}-{territory}"), _script_of(likely, language)
        if language in SCRIPT_REQUIRED or language in scripted or (here and here != default):
            script = here or default
    tag = language + (f"-{script}" if script else "")
    if language == "zh" and script == "Hant" and territory in _ZH_HANT_REGIONS:
        tag += f"-{territory}"
    return tag


def read_cldr(territory_info_path, likely_path):
    """(territoryInfo, likelySubtags) tables from the cldr-json files."""
    ti = json.loads(Path(territory_info_path).read_text(encoding="utf-8"))
    ls = json.loads(Path(likely_path).read_text(encoding="utf-8"))
    return ti["supplemental"]["territoryInfo"], ls["supplemental"]["likelySubtags"]


def cldr_files(cache_dir=None):
    """The locked territoryInfo.json and likelySubtags.json (registry source `cldr`), fetched
    through the archive and checked against sources.lock.json."""
    from ..fetch import DEFAULT_CACHE, fetch
    from ..sources import url

    cache = Path(cache_dir or DEFAULT_CACHE) / "cldr"
    return (
        fetch(url("cldr", "territory_info"), cache, source="cldr"),
        fetch(url("cldr", "likely_subtags"), cache, source="cldr"),
    )
