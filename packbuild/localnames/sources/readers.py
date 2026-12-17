"""Readers of the names sources, each straight from its archived file (never extracted to disk
beyond the attribute table a reader needs, in a temporary folder).

Every reader yields plain tuples; packbuild.localnames.join turns them into candidates.
"""

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from ...sources.geonames import ALTERNATE_MEMBER

# --- GeoNames ---


def geonames_alternates(path, wanted):
    """Yield (geonameid, language code, name, preferred, short, colloquial, historic) of every
    alternate name of the ids in `wanted` (a set of str ids), from alternateNamesV2.zip, streamed.
    Pseudo-languages ("wkdt", "iata", "link" ...) are yielded too; the caller sorts them out."""
    with zipfile.ZipFile(path) as z, z.open(ALTERNATE_MEMBER) as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8", newline=""):
            row = line.rstrip("\r\n").split("\t")
            if len(row) < 8 or row[1] not in wanted:
                continue
            yield row[1], row[2], row[3].strip(), row[4] == "1", row[5] == "1", row[6] == "1", row[7] == "1"


def geonames_wikidata(path, wanted):
    """{geonameid: qid} from the alternate names' "wkdt" rows (the first one, when several)."""
    out = {}
    for gid, lang, name, *_ in geonames_alternates(path, wanted):
        if lang == "wkdt" and re.fullmatch(r"Q\d+", name):
            out.setdefault(gid, name)
    return out


def geonames_claims(path, qids):
    """{qid: {geonameid}}: the GeoNames places whose "wkdt" alternate name is one of `qids`."""
    out = {}
    with zipfile.ZipFile(path) as z, z.open(ALTERNATE_MEMBER) as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8", newline=""):
            row = line.split("\t", 4)
            if len(row) > 3 and row[2] == "wkdt" and row[3] in qids:
                out.setdefault(row[3], set()).add(row[1])
    return out


def geonames_places(cities_zip, wanted):
    """{geonameid: (country, lat, lon)} of the ids in `wanted` that GeoNames' cities1000 holds."""
    out = {}
    with zipfile.ZipFile(cities_zip) as z, z.open("cities1000.txt") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8", newline=""):
            row = line.split("\t", 9)
            if len(row) > 8 and row[0] in wanted:
                out[row[0]] = (row[8], float(row[4]), float(row[5]))
    return out


# --- Natural Earth ---


def dbf_rows(zip_path, member_suffix=".dbf"):
    """The attribute rows of the shapefile in a zip (the .dbf only, read from a temporary copy)."""
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(member_suffix)]
        if len(names) != 1:
            raise ValueError(f"{zip_path}: expected one {member_suffix} member, found {names}")
        cpg = next((n for n in z.namelist() if n.lower().endswith(".cpg")), None)
        encoding = z.read(cpg).decode("ascii", "replace").strip() if cpg else "utf-8"
        return list(dbf_records(z.read(names[0]), _encoding(encoding)))


def dbf_records(data, encoding="utf-8"):
    """Yield {field: str} of a dBASE III table's live records, every value a stripped string ("" for
    blank): tolerant of numeric overflow ("****") that a typed reader refuses."""
    count = int.from_bytes(data[4:8], "little")
    header = int.from_bytes(data[8:10], "little")
    size = int.from_bytes(data[10:12], "little")
    fields, pos = [], 32
    while pos < header - 1 and data[pos] != 0x0D:
        name = data[pos : pos + 11].split(b"\0", 1)[0].decode("ascii", "replace")
        fields.append((name, data[pos + 16]))
        pos += 32
    for r in range(count):
        start = header + r * size
        rec = data[start : start + size]
        if not rec or rec[0:1] == b"*":
            continue
        out, at = {}, 1
        for name, length in fields:
            out[name] = rec[at : at + length].decode(encoding, "replace").strip(" \x00")
            at += length
        yield out


def _encoding(cpg):
    cpg = cpg.lower().replace("-", "")
    return {
        "utf8": "utf-8",
        "65001": "utf-8",
        "shiftjis": "shift_jis",
        "sjis": "shift_jis",
        "932": "cp932",
    }.get(cpg, cpg or "utf-8")


_NE_NAME = re.compile(r"^name_([a-z]{2,3})$", re.IGNORECASE)


def ne_names(row):
    """{column suffix: name} of a Natural Earth row's NAME_<lang> columns, empty ones left out."""
    out = {}
    for key, value in row.items():
        m = _NE_NAME.match(key)
        if m and isinstance(value, str) and value.strip():
            out[m.group(1).lower()] = value.strip()
    return out


def ne_text(row, *keys):
    for k in keys:
        for variant in (k, k.upper(), k.lower()):
            v = row.get(variant)
            if isinstance(v, str) and v.strip() and v.strip() not in ("-99", "0", "-1"):
                v = v.strip()
                return v[:-2] if v.endswith(".0") and v[:-2].isdigit() else v
    return None


# --- CLDR (cldr-common-<n>.zip) ---


def cldr_members(zip_path, folder):
    """{locale: bytes} of common/<folder>/*.xml."""
    out = {}
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if name.startswith(f"common/{folder}/") and name.endswith(".xml"):
                out[Path(name).stem] = z.read(name)
    return out


def cldr_territories(zip_path):
    """Yield (locale, territory code, alt or "", draft or "", name) from common/main/*.xml."""
    for locale, data in sorted(cldr_members(zip_path, "main").items()):
        root = ET.fromstring(data)
        for t in root.iterfind("./localeDisplayNames/territories/territory"):
            if t.text:
                yield locale, t.get("type"), t.get("alt") or "", t.get("draft") or "", t.text.strip()


def cldr_subdivisions(zip_path):
    """Yield (locale, subdivision code ("usca"), draft or "", name) from common/subdivisions/*.xml."""
    for locale, data in sorted(cldr_members(zip_path, "subdivisions").items()):
        root = ET.fromstring(data)
        for s in root.iterfind("./localeDisplayNames/subdivisions/subdivision"):
            if s.text:
                yield locale, s.get("type"), s.get("draft") or "", s.text.strip()


def _supplemental(zip_path, name):
    with zipfile.ZipFile(zip_path) as z:
        return ET.fromstring(z.read(f"common/supplemental/{name}"))


def cldr_language_aliases(zip_path):
    """{code: replacement tag} of languageAlias (overlong, deprecated, macrolanguage, legacy), as
    BCP-47 ("sh" -> "sr-Latn"); only single replacements."""
    root = _supplemental(zip_path, "supplementalMetadata.xml")
    out = {}
    for a in root.iterfind(".//alias/languageAlias"):
        code, repl = a.get("type"), a.get("replacement") or ""
        if "_" in code or " " in repl or not repl:
            continue
        out[code.lower()] = repl.replace("_", "-")
    return out


def cldr_likely(zip_path):
    """{"zh-TW": "zh-Hant-TW", "zh": "zh-Hans-CN", ...} from likelySubtags.xml."""
    root = _supplemental(zip_path, "likelySubtags.xml")
    return {
        s.get("from").replace("_", "-"): s.get("to").replace("_", "-")
        for s in root.iterfind(".//likelySubtags/likelySubtag")
    }


OFFICIAL = ("official", "de_facto_official", "official_regional", "official_minority")


def cldr_territory_languages(zip_path):
    """{territory: [(language tag, population percent, official status or "")]} from territoryInfo,
    most-spoken first."""
    root = _supplemental(zip_path, "supplementalData.xml")
    out = {}
    for t in root.iterfind(".//territoryInfo/territory"):
        rows = [
            (
                lp.get("type").replace("_", "-"),
                float(lp.get("populationPercent") or 0),
                lp.get("officialStatus") or "",
            )
            for lp in t.iterfind("languagePopulation")
        ]
        out[t.get("type")] = sorted(rows, key=lambda r: -r[1])
    return out


# --- national gazetteers ---


def n03_units(zip_path):
    """{code: (prefecture, municipality name, full name)} of MLIT N03's administrative areas
    (N03_001 prefecture, N03_003 county or designated city, N03_004 municipality or ward, N03_007
    the 5-digit code), one per code."""
    rows = _n03_dbf(zip_path)
    out = {}
    for r in rows:
        code = (r.get("N03_007") or "").strip()
        if not code or code in out:
            continue
        pref = (r.get("N03_001") or "").strip()
        city = (r.get("N03_003") or "").strip()
        ward = (r.get("N03_004") or "").strip()
        out[code] = (pref, city, ward)
    return out


def _n03_dbf(zip_path):
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".dbf") and "prefecture" not in n]
        if len(names) != 1:
            raise ValueError(f"{zip_path}: expected one municipal .dbf, found {names}")
        return list(dbf_records(z.read(names[0]), "utf-8"))


def csv_rows(path, encoding="utf-8-sig", member=None):
    """Rows (dicts) of a CSV file, or of the one CSV member of a zip."""
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".csv")] if member is None else [member]
            text = z.read(names[0]).decode(encoding)
    else:
        text = path.read_bytes().decode(encoding)
    return list(csv.reader(io.StringIO(text)))
