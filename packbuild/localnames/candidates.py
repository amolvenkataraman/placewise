"""The candidate names table: (feature, BCP-47 tag, name, kind, source, match method), one row per
distinct name a source gives a feature.

Kinds (#14):

- `official`: the name an authority gives the place in that language: a national gazetteer, a
  national pack's own name (Census, StatCan, LGD ...), Wikidata's official name (P1448);
- `local`: the usual name of the place in that language: CLDR's default, Wikidata's label or
  native label (P1705), GeoNames' preferred name (or its only name in that language), Natural
  Earth's NAME_<lang>, the world packs' stored name;
- `alias`: another name in that language: CLDR's -alt-short and -alt-variant, Wikidata's aliases
  and short names, GeoNames' other, short and colloquial names;
- `transliteration`: a romanisation of a name in another script (GeoNames' pinyin, Japan Post's
  romaji, Taiwan's pinyin forms).

GeoNames' historic names are left out (former names are curated separately, datasets/names), as
are its codes and links. Sources: `pack:<pack>`, `geonames`, `wikidata`, `naturalearth`,
`naturalearth-physical`, `cldr` (`cldr~<draft>` when CLDR marks the value unconfirmed or
provisional), `mlit-ksj-n03`, `japanpost-ken-all-rome`, `molit-legal-dong`,
`moi-place-name-romanization`. Match methods are packbuild.localnames.links' plus `iso2`,
`iso2_sub`, `name+admin1` (a name equal, after normalisation, to exactly one feature's name in the
same country and first-level unit) and `name+near` (the same within NEAR_KM).
"""

import gzip
import io
import logging
import math
import re
import unicodedata
from collections import Counter, defaultdict

from . import features as feat
from . import tags
from .sources import readers

log = logging.getLogger("packbuild.localnames")
OFFICIAL, LOCAL, ALIAS, TRANSLIT = "official", "local", "alias", "transliteration"
KINDS = (OFFICIAL, LOCAL, ALIAS, TRANSLIT)
NEAR_KM = 25.0
MAX_LEN = 200
_SPACE = re.compile(r"\s+")
_INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁯﻿]")
# Latin typographic ligatures (U+FB00-FB06) written as their letters: Wikidata's French label of the
# North Pacific Ocean is "océan Paciﬁque nord" with "ﬁ" (U+FB01)
_LIGATURES = str.maketrans({chr(c): unicodedata.normalize("NFKC", chr(c)) for c in range(0xFB00, 0xFB07)})


def write_gz(path):
    """A text file gzipped with no timestamp in its header (mtime 0), so a build's bytes repeat."""
    return io.TextIOWrapper(gzip.GzipFile(path, "wb", compresslevel=6, mtime=0), encoding="utf-8")


def clean(name):
    """A name as stored: NFC, Latin ligatures as letters, invisible characters removed, spaces
    collapsed; None if empty or longer than MAX_LEN."""
    if not name:
        return None
    name = unicodedata.normalize("NFC", name).translate(_LIGATURES)
    name = _SPACE.sub(" ", _INVISIBLE.sub("", name)).strip()
    return name if name and len(name) <= MAX_LEN else None


# Taiwan and Japan write some characters in two forms that name the same place
_VARIANTS = str.maketrans({"台": "臺", "ケ": "ヶ", "嶋": "島", "籠": "篭"})


def match_key(name):
    """The key names are matched on: NFKC, case-folded, no spaces, hyphens or dots, common
    variant characters unified."""
    s = unicodedata.normalize("NFKC", name).casefold().translate(_VARIANTS)
    return re.sub(r"[\s\-‐-―.'’·・]", "", s)


class Table:
    """The candidates, column-wise; rows deduplicated on (feature, tag, name, kind, source)."""

    def __init__(self, feats):
        self.feats = feats
        self.row, self.tag, self.name, self.kind, self.source, self.method = [], [], [], [], [], []
        self._seen = set()

    def __len__(self):
        return len(self.row)

    def add(self, row, tag, name, kind, source, method):
        name = clean(name)
        if name is None or tag is None:
            return
        key = (row, tag, name, kind, source)
        if key in self._seen:
            return
        self._seen.add(key)
        self.row.append(row)
        self.tag.append(tag)
        self.name.append(name)
        self.kind.append(kind)
        self.source.append(source)
        self.method.append(method)

    def drop(self, rows):
        """Remove the candidates at indices `rows`."""
        gone = set(rows)
        keep = [i for i in range(len(self.row)) if i not in gone]
        for i in gone:
            self._seen.discard((self.row[i], self.tag[i], self.name[i], self.kind[i], self.source[i]))
        for col in ("row", "tag", "name", "kind", "source", "method"):
            values = getattr(self, col)
            setattr(self, col, [values[i] for i in keep])

    def write(self, path):
        """candidates.tsv.gz: fid, group, country, tag, name, kind, source, method."""
        feats = self.feats
        with write_gz(path) as f:
            f.write("fid\tgroup\tcountry\ttag\tname\tkind\tsource\tmethod\n")
            order = sorted(
                range(len(self.row)), key=lambda i: (self.row[i], self.tag[i], KINDS.index(self.kind[i]))
            )
            for i in order:
                r = self.row[i]
                f.write(
                    f"{feats.fid[r]}\t{feats.group[r]}\t{feats.country[r]}\t{self.tag[i]}\t{_tsv(self.name[i])}\t"
                    f"{self.kind[i]}\t{self.source[i]}\t{self.method[i]}\n"
                )


def _tsv(text):
    return text.replace("\t", " ").replace("\n", " ")


def read(path):
    """Yield the rows of a candidates.tsv.gz as dicts."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        for line in f:
            yield dict(zip(head, line.rstrip("\n").split("\t"), strict=True))


# --- the joins ---


class Joiner:
    """Builds the table from the sources, given the features, their links and CLDR's tag tables."""

    def __init__(self, feats, lnk, canon, local_tags):
        self.feats, self.lnk, self.canon = feats, lnk, canon
        self.local_tags = local_tags  # {iso2: [tag, ...]} the country's local languages
        self.T = Table(feats)
        index = feats.index()
        self.by_qid, self.by_gn = defaultdict(list), defaultdict(list)
        for fid, (q, m) in lnk.qid.items():
            self.by_qid[q].append((index[fid], m))
        for fid, (g, m) in lnk.gn.items():
            self.by_gn[g].append((index[fid], m))
        self.by_iso2, self.by_sub = defaultdict(list), defaultdict(list)
        self.adm0 = {}  # {row: Natural Earth's unit} of the countries keyed by iso2
        for r, (group, keys) in enumerate(zip(feats.group, feats.keys, strict=True)):
            if group == feat.COUNTRY and keys.get("iso2"):
                self.by_iso2[keys["iso2"]].append(r)
                self.adm0[r] = keys.get("adm0_a3", "")
            if keys.get("iso2_sub"):
                self.by_sub[keys["iso2_sub"]].append(r)

    # stored names
    def stored(self):
        for r, names in enumerate(self.feats.stored):
            pack = self.feats.layer[r].split("/")[0]
            for tag, name, kind in names:
                self.T.add(r, tag, name, kind, f"pack:{pack}", "stored")

    # GeoNames
    def geonames(self, alternates_path):
        wanted = set(self.by_gn)
        per_gn = defaultdict(list)
        for gid, lang, name, preferred, short, colloquial, historic in readers.geonames_alternates(
            alternates_path, wanted
        ):
            if historic or lang in tags.GEONAMES_CODES:
                continue
            per_gn[gid].append((lang, name, preferred, short, colloquial))
        for gid, names in per_gn.items():
            plain = defaultdict(int)
            for lang, _, _, short, colloquial in names:
                if not short and not colloquial:
                    plain[lang] += 1
            for lang, name, preferred, short, colloquial in names:
                if lang == tags.GEONAMES_PINYIN:
                    tag, kind = "zh-Latn-pinyin", TRANSLIT
                else:
                    tag = self.canon(lang)
                    if tag is None:
                        continue
                    if tag == tags.UND:
                        kind = ALIAS
                    elif preferred or (plain[lang] == 1 and not short and not colloquial):
                        kind = LOCAL
                    else:
                        kind = ALIAS
                for r, method in self.by_gn[gid]:
                    self.T.add(r, tag, name, kind, "geonames", method)

    # Wikidata
    def wikidata(self, labels):
        kinds = {"label": LOCAL, "native": LOCAL, "official": OFFICIAL, "alias": ALIAS, "short": ALIAS}
        for q, kind, lang, name in labels:
            targets = self.by_qid.get(q)
            if not targets:
                continue
            tag = self.canon(lang)
            if tag is None:
                continue
            for r, method in targets:
                self.T.add(r, tag, name, kinds.get(kind, ALIAS), "wikidata", method)

    # Natural Earth
    def _ne_names(self, rows, row, source, method, local_name=None, english=True):
        for suffix, name in readers.ne_names(row).items():
            if suffix == "en" and not english:
                continue
            tag = tags.NATURAL_EARTH.get(suffix)
            if tag:
                for r in rows:
                    self.T.add(r, tag, name, LOCAL, source, method)
        if local_name:
            for r in rows:
                tag = self.guess_tag(self.feats.country[r], local_name)
                if tag:
                    self.T.add(r, tag, local_name, LOCAL, source, method)

    def naturalearth(self, countries_zip, admin1_zip, places_zip):
        for row in readers.dbf_rows(countries_zip):
            # the unit's own row: Natural Earth gives its pseudo-units (Clipperton Island, Baikonur,
            # the Coral Sea Islands ...) their sovereign's code as well
            iso, unit = readers.ne_text(row, "ISO_A2_EH"), readers.ne_text(row, "ADM0_A3")
            rows = [r for r in self.by_iso2.get(iso, ()) if self.adm0[r] in ("", unit)] if iso else []
            if rows:
                self._ne_names(rows, row, "naturalearth", "iso2")
        admin1 = readers.dbf_rows(admin1_zip)
        # name_en as the world pack takes it (packbuild.sources.naturalearth.english_names): not
        # where another unit of the country has the same one (East and West Tobago: "Tobago"), nor
        # where it is the country's name
        en = [(readers.ne_text(r, "iso_a2"), readers.ne_text(r, "name_en")) for r in admin1]
        shared = Counter(e for e in en if e[1])
        for row, (country, name_en) in zip(admin1, en, strict=True):
            iso = readers.ne_text(row, "iso_3166_2")
            if iso and iso in self.by_sub:
                local = readers.ne_text(row, "name_local")
                english = shared[country, name_en] == 1 and name_en != readers.ne_text(row, "admin")
                self._ne_names(self.by_sub[iso], row, "naturalearth", "iso2_sub", local, english)
        near = self._near_index((feat.CITY,))
        stats = defaultdict(int)
        for row in readers.dbf_rows(places_zip):
            gn, q = readers.ne_text(row, "GEONAMESID"), readers.ne_text(row, "WIKIDATAID")
            if gn and gn in self.by_gn:
                targets = [(r, "gn") for r, _ in self.by_gn[gn]]
            elif q and q in self.by_qid:
                targets = [(r, "qid") for r, _ in self.by_qid[q]]
            else:
                r = self._nearest_named(near, readers.ne_text(row, "ISO_A2"), row)
                targets = [(r, "name+near")] if r is not None else []
            stats[targets[0][1] if targets else "unmatched"] += 1
            for r, method in targets:
                self._ne_names([r], row, "naturalearth", method)
        log.info("Natural Earth populated places: %s", dict(stats))

    def naturalearth_physical(self, zips):
        for path in zips:
            for row in readers.dbf_rows(path):
                q = readers.ne_text(row, "wikidataid")
                if q and q in self.by_qid:
                    self._ne_names([r for r, _ in self.by_qid[q]], row, "naturalearth-physical", "qid")

    def _near_index(self, groups):
        """{(country, match key): [(row, lat, lon)]} of the stored and GeoNames names of features
        in `groups`."""
        index = defaultdict(list)
        for i in range(len(self.T)):
            r = self.T.row[i]
            if self.feats.group[r] in groups and (
                self.T.source[i] == "geonames" or self.T.method[i] == "stored"
            ):
                index[(self.feats.country[r], match_key(self.T.name[i]))].append(r)
        return index

    def _nearest_named(self, near, iso, row):
        lat = float(readers.ne_text(row, "LATITUDE") or "nan")
        lon = float(readers.ne_text(row, "LONGITUDE") or "nan")
        for field in ("NAME", "NAMEASCII", "NAME_EN"):
            name = readers.ne_text(row, field)
            if not name or not iso:
                continue
            found = [r for r in dict.fromkeys(near.get((iso, match_key(name)), ()))
                     if _km(lat, lon, self.feats.lat[r], self.feats.lon[r]) <= NEAR_KM]  # fmt: skip
            if len(found) == 1:
                return found[0]
        return None

    # CLDR
    def cldr(self, cldr_zip):
        for locale, code, alt, draft, name in readers.cldr_territories(cldr_zip):
            tag = self.canon(locale)
            if tag is None or code not in self.by_iso2:
                continue
            kind = ALIAS if alt else LOCAL
            source = f"cldr~{draft}" if draft in ("unconfirmed", "provisional") else "cldr"
            for r in self.by_iso2[code]:
                self.T.add(r, tag, name, kind, source, "iso2")
        for locale, code, draft, name in readers.cldr_subdivisions(cldr_zip):
            sub = f"{code[:2].upper()}-{code[2:].upper()}"
            tag = self.canon(locale)
            if tag is None or sub not in self.by_sub:
                continue
            source = f"cldr~{draft}" if draft in ("unconfirmed", "provisional") else "cldr"
            for r in self.by_sub[sub]:
                self.T.add(r, tag, name, LOCAL, source, "iso2_sub")

    # matching by name within a first-level unit
    def name_index(self, country, groups):
        """{(admin1, match key): {rows}} of every candidate name of the country's features in
        `groups`, and the same keyed by ("", key) country-wide."""
        index = defaultdict(set)
        for i in range(len(self.T)):
            r = self.T.row[i]
            if self.feats.country[r] != country or self.feats.group[r] not in groups:
                continue
            key = match_key(self.T.name[i])
            index[(self.feats.admin1[r], key)].add(r)
            index[("", key)].add(r)
        return index

    def identity(self, r):
        """What makes two feature rows one place: their GeoNames id, else their Wikidata item, else
        the row (a city of world/cities and its outline in world-towns share a GeoNames id)."""
        fid = self.feats.fid[r]
        got = self.lnk.gn.get(fid) or self.lnk.qid.get(fid)
        return got[0] if got else fid

    def by_name(self, index, admin1, names):
        """The rows of the one place one of `names` names within `admin1` ("" for the whole
        country), sorted; [] when none does, or several places do."""
        for name in names:
            if not name:
                continue
            found = index.get((admin1, match_key(name)), set())
            if not found:
                continue
            if len({self.identity(r) for r in found}) == 1:
                return sorted(found)
            return []
        return []

    def guess_tag(self, country, name):
        """The tag of a name a source gives without a language: the country's first local language
        whose script is the name's (Han names fall to the first Han language), else None."""
        script = tags.detect_script(name)
        if not script:
            return None
        for tag in self.local_tags.get(country, ()):
            expected = self.canon.likely.get(tags.language(tag), "")
            want = tags.split(tag)[1] or tags.split(expected)[1]
            han = script == "Hani" and want in ("Hans", "Hant")
            jpan = want == "Jpan" and script in ("Hani", "Kana", "Jpan")
            kore = want == "Kore" and script in ("Hang", "Kore")
            if want == script or han or jpan or kore:
                return tag
        return None


def _km(lat1, lon1, lat2, lon2):
    if any(math.isnan(v) for v in (lat1, lon1, lat2, lon2)):
        return math.inf
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(a)))
