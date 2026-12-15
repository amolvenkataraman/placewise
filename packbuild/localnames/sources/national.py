"""National gazetteers: Japan (MLIT N03, Japan Post's romaji), Korea (MOLIT's legal-dong list) and
Taiwan (the Ministry of the Interior's place-name romanization data).

None carries a GeoNames id or a Wikidata item: first-level units are joined by code or by name
within the country, everything below by name within its first-level unit (`name+admin1`: the
name must name exactly one feature there). Unmatched and ambiguous names are counted, not guessed.
"""

import logging
from collections import Counter

from .. import features as feat
from ..candidates import OFFICIAL, TRANSLIT
from . import readers

log = logging.getLogger("packbuild.localnames")
BELOW = (feat.CITY, feat.TOWN, feat.LOCALITY)
ANY_PLACE = (feat.CITY, feat.TOWN, feat.LOCALITY, feat.POI, feat.WATER, feat.PARK, feat.AIRPORT)

# Taiwan's counties and special municipalities -> the ISO 3166-2 codes Natural Earth's admin1 uses
# (New Taipei keeps the pre-2010 TW-TPQ there; ISO's current code is TW-NWT)
TAIWAN_COUNTIES = {
    "臺北市": "TW-TPE", "新北市": "TW-TPQ", "桃園市": "TW-TAO", "臺中市": "TW-TXG", "臺南市": "TW-TNN",
    "高雄市": "TW-KHH", "基隆市": "TW-KEE", "新竹市": "TW-HSZ", "新竹縣": "TW-HSQ", "苗栗縣": "TW-MIA",
    "彰化縣": "TW-CHA", "南投縣": "TW-NAN", "雲林縣": "TW-YUN", "嘉義市": "TW-CYI", "嘉義縣": "TW-CYQ",
    "屏東縣": "TW-PIF", "宜蘭縣": "TW-ILA", "花蓮縣": "TW-HUA", "臺東縣": "TW-TTT", "澎湖縣": "TW-PEN",
    "金門縣": "TW-KIN", "連江縣": "TW-LIE",
}  # fmt: skip
TAIWAN_TYPES = {"行政區域": ANY_PLACE, "聚落": ANY_PLACE, "自然地理實體": (feat.WATER, feat.PARK, feat.POI),
                "具有地標意義公共設施": (feat.POI, feat.AIRPORT, feat.PARK)}  # fmt: skip


def _report(what, counts):
    log.info("%s: %s", what, ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return dict(counts)


def japan(joiner, n03_zip, romaji_zip=None):
    """N03's prefectures (JP-NN by code) and municipalities (name+admin1), and Japan Post's romaji
    of both. Returns match counts."""
    units = readers.n03_units(n03_zip)
    pref_iso, counts = {}, Counter()
    for code, (pref, _, _) in units.items():
        pref_iso.setdefault(pref, f"JP-{code[:2]}")
    for pref, iso in pref_iso.items():
        rows = joiner.by_sub.get(iso, [])
        counts["prefecture" if rows else "prefecture unmatched"] += 1
        for r in rows:
            joiner.T.add(r, "ja", pref, OFFICIAL, "mlit-ksj-n03", "iso2_sub")
    index = joiner.name_index("JP", BELOW)
    targets = {}  # (prefecture, municipality as Japan Post writes it) -> row
    for name_parts in _n03_municipalities(units):
        pref, full, names = name_parts
        found = joiner.by_name(index, pref_iso[pref], names)
        counts["municipality" if found else "municipality unmatched"] += 1
        for r in found:
            joiner.T.add(r, "ja", names[0], OFFICIAL, "mlit-ksj-n03", "name+admin1")
        if found:
            targets[(pref, full)] = found
    if romaji_zip is not None:
        seen, prefectures = set(), set()
        for row in readers.csv_rows(romaji_zip, encoding="cp932"):
            if len(row) < 7:
                continue
            pref, city, pref_r, city_r = row[1], row[2].replace("\u3000", ""), row[4], row[5]
            if pref not in prefectures:
                prefectures.add(pref)
                for r in joiner.by_sub.get(pref_iso.get(pref, ""), []):
                    joiner.T.add(
                        r, "ja-Latn", _romaji(pref_r), TRANSLIT, "japanpost-ken-all-rome", "iso2_sub"
                    )
            if (pref, city) in seen:
                continue
            seen.add((pref, city))
            found = targets.get((pref, city), [])
            counts["romaji" if found else "romaji unmatched"] += 1
            for r in found:
                joiner.T.add(r, "ja-Latn", _romaji(city_r), TRANSLIT, "japanpost-ken-all-rome", "name+admin1")
    return _report("Japan", counts)


def _n03_municipalities(units):
    """(prefecture, full name as Japan Post writes it, [names to match, the official one first])
    of every municipality: wards of designated cities as "<city><ward>" (and the cities themselves,
    from their wards), the rest by their own name."""
    out, cities = [], {}
    for pref, city, ward in units.values():
        if not ward:
            continue
        if city.endswith("市"):  # a ward of a designated city
            out.append((pref, f"{city}{ward}", [f"{city}{ward}"]))
            cities.setdefault((pref, city), None)
        else:  # a municipality (city is its county, 郡, or empty); Japan Post writes both
            out.append((pref, f"{city}{ward}", [ward]))
    out.extend((pref, city, [city]) for pref, city in cities)
    return out


def _romaji(text):
    """Japan Post's upper-case romaji ("SAPPORO SHI CHUUOU KU") in title case."""
    return " ".join(w.capitalize() for w in text.split())


def korea(joiner, legal_dong_csv):
    """Provinces (시도) by name in the country, cities, counties and districts (시군구) by name
    within their province. Returns match counts."""
    rows = readers.csv_rows(legal_dong_csv)[1:]
    counts = Counter()
    admin1 = joiner.name_index("KR", (feat.ADMIN1,))
    province_iso = {}
    for _, sido, sigungu, dong, ri, *_ in rows:
        if sigungu or dong or ri or sido in province_iso:
            continue
        found = joiner.by_name(admin1, "", [sido])
        counts["province" if found else "province unmatched"] += 1
        for r in found:
            province_iso[sido] = joiner.feats.keys[r].get("iso2_sub") or joiner.feats.admin1[r]
            joiner.T.add(r, "ko", sido, OFFICIAL, "molit-legal-dong", "name+country")
    index = joiner.name_index("KR", BELOW)
    done = set()
    for _, sido, sigungu, dong, ri, *_ in rows:
        if not sigungu or dong or ri or (sido, sigungu) in done:
            continue
        done.add((sido, sigungu))
        parts = sigungu.split()
        found = joiner.by_name(
            index, province_iso.get(sido, "-"), [sigungu, parts[-1]] if len(parts) > 1 else [sigungu]
        )
        counts["sigungu" if found else "sigungu unmatched"] += 1
        for r in found:
            joiner.T.add(
                r, "ko", parts[-1] if len(parts) > 1 else sigungu, OFFICIAL, "molit-legal-dong", "name+admin1"
            )
    return _report("Korea", counts)


def taiwan(joiner, place_names_csv):
    """Counties by name (to Natural Earth's ISO codes), other places by name within their county.
    Returns match counts."""
    rows = readers.csv_rows(place_names_csv)
    head, rows = rows[0], rows[1:]
    col = {name.strip("﻿"): i for i, name in enumerate(head)}
    counts = Counter()
    indexes = {}
    for row in rows:
        if len(row) < len(col):
            continue
        name, county, kind = row[col["PlaceName"]], row[col["County"]], row[col["Type"]]
        groups = TAIWAN_TYPES.get(kind)
        if groups is None:  # streets
            continue
        iso = TAIWAN_COUNTIES.get(county)
        if kind == "行政區域" and name == county:
            targets = [(r, "name+country") for r in joiner.by_sub.get(iso, [])]
        else:
            if groups not in indexes:
                indexes[groups] = joiner.name_index("TW", groups)
            targets = [(r, "name+admin1") for r in joiner.by_name(indexes[groups], iso or "-", [name])]
        counts[f"{kind} {'matched' if targets else 'unmatched'}"] += 1
        for r, method in targets:
            joiner.T.add(r, "zh-Hant-TW", name, OFFICIAL, "moi-place-name-romanization", method)
            pinyin, english = row[col["ChinesePhonetic"]], row[col["Suggestion"]]
            if pinyin:
                joiner.T.add(r, "zh-Latn-pinyin", pinyin, TRANSLIT, "moi-place-name-romanization", method)
            if english:
                joiner.T.add(r, "en", english, OFFICIAL, "moi-place-name-romanization", method)
    return _report("Taiwan", counts)
