"""What the candidate table says: per-source counts, conflicts between sources, a ranking rule and
how often each source agrees with it, characterising terms, and names-pack sizes.

Definitions:

- A **language key** is a candidate's tag without its region: "zh-Hant-TW" and "zh-Hant-HK" are
  both "zh-Hant", "en-GB" is "en". Variants and private-use subtags stay ("zh-Latn-pinyin").
- A source's **primary name** for (feature, language key) is its best-kind name there (official,
  then local; aliases and transliterations never), the first in the table's order when it gives
  several of that kind.
- Two primary names **conflict** when they differ. Each conflict gets the first class that fits:
  `case_space_punct` (equal after packbuild.localnames.candidates.match_key), `diacritics` (equal
  once combining marks are removed too), `qualifier` (one is the other plus words or characters:
  a generic term, a status descriptor, a disambiguator: "Tokyo" / "Tokyo Metropolis", "札幌" /
  "札幌市"), `han_variant` (two Han-script names of one length that differ in some characters: a
  simplified/traditional or variant-character pair, or a different name), `script` (written in two
  scripts) and `different` (anything else).
- The **ranking rule** (RANK) picks one display name per (feature, language key); `agreement` is,
  per source, the share of keys where its primary name equals the winner (after match_key).
"""

import re
import unicodedata
import zlib
from collections import Counter, defaultdict

from . import features as feat
from . import tags
from .candidates import LOCAL, OFFICIAL, match_key, read

NATIONAL = ("mlit-ksj-n03", "molit-legal-dong", "moi-place-name-romanization", "nga-gns")
NATIONAL_PACKS = tuple(f"pack:{p}" for p in sorted(feat.NATIONAL_PACKS))
ADMIN_GROUPS = frozenset({feat.COUNTRY, feat.ADMIN1})

# the proposed rule: (source, kind) pairs best first; anything unlisted ranks after them, in source
# order; aliases and transliterations never win a display name
RANK_ADMIN = (
    ("override", OFFICIAL), *((s, OFFICIAL) for s in NATIONAL), ("cldr", LOCAL), ("wikidata", LOCAL),
    ("naturalearth", LOCAL), ("geonames", LOCAL), ("cldr~provisional", LOCAL), ("cldr~unconfirmed", LOCAL),
    ("wikidata", OFFICIAL), *((s, OFFICIAL) for s in NATIONAL_PACKS), ("pack:world", LOCAL),
)  # fmt: skip
RANK_PLACE = (
    ("override", OFFICIAL), *((s, OFFICIAL) for s in NATIONAL), *((s, OFFICIAL) for s in NATIONAL_PACKS),
    ("wikidata", LOCAL), ("geonames", LOCAL), ("naturalearth", LOCAL), ("naturalearth-physical", LOCAL),
    ("wikidata", OFFICIAL),
)  # fmt: skip

# words that qualify a place's status or legitimacy rather than name it (decision 0001, rule 7);
# English and the forms most often met in other languages' aliases
CHARACTERISING = re.compile(
    r"\b(occupied|occupation|so[- ]called|illegal(ly)?|puppet|regime|zionist entity|red china|"
    r"communist china|"
    r"rebel|separatist|annexed|occupée?s?|besetzte?n?|ocupad[oa]s?|оккупированн\w*|окупован\w*|"
    r"так называем\w*|المحتلة|محتل)\b",
    re.IGNORECASE,
)
STATUS = re.compile(
    r"\b(SAR|special administrative region|province of|republic of|people'?s republic|autonomous|"
    r"特別行政區|特别行政区|自治区|自治區|省)\b",
    re.IGNORECASE,
)


def language_key(tag):
    language, script, _, variants = tags.split(tag)
    return tags.join(language, script, "", variants)


class Data:
    """The candidate table in memory, column-wise, grouped by feature."""

    def __init__(self, path):
        self.by_feature = defaultdict(list)  # fid -> [(tag, name, kind, source, method)]
        self.group, self.country = {}, {}
        intern = {}

        def i(s):
            return intern.setdefault(s, s)

        for r in read(path):
            fid = r["fid"]
            self.group[fid] = i(r["group"])
            self.country[fid] = i(r["country"])
            self.by_feature[fid].append(
                (i(r["tag"]), r["name"], i(r["kind"]), i(r["source"]), i(r["method"]))
            )


# --- counts ---


def source_counts(data):
    """{source: {"names", "features", "kinds": {kind: n}, "methods": {method: n}, "groups": {...}}}."""
    out = defaultdict(lambda: {"names": 0, "features": set(), "kinds": Counter(), "methods": Counter(),
                               "groups": Counter()})  # fmt: skip
    for fid, rows in data.by_feature.items():
        for _, _, kind, source, method in rows:
            o = out[source]
            o["names"] += 1
            o["features"].add(fid)
            o["kinds"][kind] += 1
            o["methods"][method] += 1
            o["groups"][data.group[fid]] += 1
    return {
        s: {"names": o["names"], "features": len(o["features"]), "kinds": dict(o["kinds"]),
            "methods": dict(o["methods"]), "groups": dict(o["groups"])}
        for s, o in sorted(out.items())
    }  # fmt: skip


# --- primary names, conflicts, ranking ---


def primaries(rows):
    """{language key: {source: name}}: each source's primary name per language key."""
    best = {}
    for tag, name, kind, source, _ in rows:
        if kind not in (OFFICIAL, LOCAL) or tag in (tags.UND, tags.MUL):
            continue
        key = (language_key(tag), source)
        rank = 0 if kind == OFFICIAL else 1
        if key not in best or rank < best[key][0]:
            best[key] = (rank, name, kind)
    out = defaultdict(dict)
    for (lang, source), (_, name, kind) in best.items():
        out[lang][source] = (name, kind)
    return out


def winner(group, by_source):
    """(source, name) the ranking rule picks among a language key's primary names."""
    order = RANK_ADMIN if group in ADMIN_GROUPS else RANK_PLACE
    for source, kind in order:
        got = by_source.get(source)
        if got and got[1] == kind:
            return source, got[0]
    for source in sorted(by_source):  # unlisted: the first source, alphabetically (deterministic)
        if not source.startswith("pack:") or len(by_source) == 1:
            return source, by_source[source][0]
    source = sorted(by_source)[0]
    return source, by_source[source][0]


def _strip_marks(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def classify(a, b):
    """The conflict class of two different names (module docstring)."""
    ka, kb = match_key(a), match_key(b)
    if ka == kb:
        return "case_space_punct"
    if match_key(_strip_marks(a)) == match_key(_strip_marks(b)):
        return "diacritics"
    sa, sb = tags.detect_script(a), tags.detect_script(b)
    if sa and sb and sa != sb and not ({sa, sb} <= {"Hani", "Jpan", "Kana"}):
        return "script"
    if ka and kb and (ka in kb or kb in ka):
        return "qualifier"
    if sa == sb == "Hani" and len(ka) == len(kb):
        return "han_variant"
    return "different"


CLASSES = ("case_space_punct", "diacritics", "qualifier", "han_variant", "script", "different")


def conflicts(data, examples=6, focus=("CN", "TW", "HK", "MO", "JP", "KR", "IL", "PS", "IN", "RU", "UA")):
    """Conflict statistics per group and language key, per source pair, per class; the rule's
    agreement per source; and examples."""
    per_group = defaultdict(lambda: Counter())
    per_lang = defaultdict(lambda: Counter())
    pair = defaultdict(lambda: Counter())
    agree = defaultdict(lambda: Counter())  # (group kind, source) -> agree / total
    wins = defaultdict(Counter)
    sample = defaultdict(list)
    for fid, rows in data.by_feature.items():
        group, country = data.group[fid], data.country[fid]
        gkind = "admin" if group in ADMIN_GROUPS else "place"
        for lang, by_source in primaries(rows).items():
            real = {s: v for s, v in by_source.items() if not s.startswith("pack:world")}
            if len(real) < 2:
                continue
            c = per_group[group]
            c["keys"] += 1
            names = {match_key(n) for n, _ in real.values()}
            if len(names) == 1:
                c["agree"] += 1
            else:
                c["disagree"] += 1
            src, chosen = winner(group, by_source)
            wins[gkind][src] += 1
            for s, (name, _) in real.items():
                agree[(gkind, s)]["total"] += 1
                agree[(gkind, s)]["agree"] += match_key(name) == match_key(chosen)
            sources = sorted(real)
            for i, s1 in enumerate(sources):
                for s2 in sources[i + 1 :]:
                    a, b = real[s1][0], real[s2][0]
                    p = pair[f"{s1} | {s2}"]
                    p["pairs"] += 1
                    if a == b:
                        p["same"] += 1
                        continue
                    cls = classify(a, b)
                    p[cls] += 1
                    per_group[group][cls] += 1
                    per_lang[lang][cls] += 1
                    if cls in ("different", "han_variant", "qualifier") and country in focus:
                        bucket = sample[(group, cls)]
                        if len(bucket) < examples:
                            bucket.append({"feature": fid, "lang": lang, s1: a, s2: b})
            per_lang[lang]["keys"] += 1
    return {
        "by_group": {g: dict(c) for g, c in sorted(per_group.items())},
        "by_language": {k: dict(c) for k, c in sorted(per_lang.items(), key=lambda kv: -kv[1]["keys"])[:60]},
        "by_source_pair": {k: dict(c) for k, c in sorted(pair.items(), key=lambda kv: -kv[1]["pairs"])},
        "rule_agreement": {
            f"{g}/{s}": {"keys": c["total"], "agree": c["agree"], "share": round(c["agree"] / c["total"], 4)}
            for (g, s), c in sorted(agree.items())
            if c["total"]
        },
        "rule_winners": {g: dict(c.most_common()) for g, c in wins.items()},
        "examples": {f"{g}/{cls}": v for (g, cls), v in sorted(sample.items())},
    }


def characterising(data, limit=40):
    """Names carrying a characterising term or a status descriptor: counts per source and kind, and
    examples."""
    found = {"characterising": Counter(), "status": Counter()}
    examples = {"characterising": [], "status": []}
    for fid, rows in data.by_feature.items():
        if data.group[fid] not in (feat.COUNTRY, feat.ADMIN1, feat.WATER):
            continue
        for tag, name, kind, source, _ in rows:
            for what, pattern in (("characterising", CHARACTERISING), ("status", STATUS)):
                if pattern.search(name):
                    found[what][f"{source}/{kind}"] += 1
                    if len(examples[what]) < limit and kind != OFFICIAL:
                        examples[what].append(
                            {"feature": fid, "tag": tag, "name": name, "kind": kind, "source": source}
                        )
    return {w: {"by_source_kind": dict(found[w].most_common()), "examples": examples[w]} for w in found}


# --- coverage per feature ---


class Local:
    """Whether a candidate is in one of its country's local languages (`local` {iso2: [tags]};
    `likely` CLDR's likely subtags)."""

    def __init__(self, local, likely):
        self.local = {c: [tags.split(t) for t in ts] for c, ts in local.items()}
        self.likely = likely

    def _script(self, language, script):
        return script or tags.split(self.likely.get(language, ""))[1]

    def matches(self, country, tag, name, admin1=""):
        """(local, local and not English): against the first-level region's languages where the
        list has them, else the country's."""
        language, script, _, _ = tags.split(tag)
        candidates = self.local.get(admin1) or self.local.get(country, ())
        if language == tags.MUL:  # Wikidata's one label for many languages: by its script
            got = tags.detect_script(name)
            hit = [lt for lt in candidates if self._script(lt[0], lt[1]) == got]
            return bool(hit), any(lt[0] != "en" for lt in hit)
        for lt in candidates:
            if lt[0] != language:
                continue
            want = self._script(lt[0], lt[1])
            have = script or tags.detect_script(name)
            if (
                have in ("Hani", "")
                or want in ("", "Jpan", "Kore")
                or have == want
                or (want in ("Hans", "Hant") and have == "Hani")
            ):
                return True, language != "en"
        return False, False


def presence(data, local, admin1=None):
    """{fid: (local, local_non_en, en)} from names of kind official or local (`admin1`: {fid:
    ISO 3166-2 of the region it lies in})."""
    admin1 = admin1 or {}
    out = {}
    for fid, rows in data.by_feature.items():
        country = data.country[fid]
        sub = admin1.get(fid, "")
        loc = loc_x = en = False
        for tag, name, kind, _, _ in rows:
            if kind not in (OFFICIAL, LOCAL):
                continue
            if tags.language(tag) == "en":
                en = True
            if not (loc and loc_x):
                a, b = local.matches(country, tag, name, sub)
                loc, loc_x = loc or a, loc_x or b
        out[fid] = (loc, loc_x, en)
    return out


def shipped_presence(names_path, local):
    """{fid: (local, local_non_en, en)} of what ships: each feature's display names in the final
    names table (packbuild.localnames.ship.tables; the first entry of a tag's group when it is
    official or local), in location and names packs alike, judged against the feature's own region
    (a country's its code, an admin-1 unit's its ISO 3166-2 code) rather than its point's."""
    from .ship.tables import read_table

    out = {}
    for (pack, layer, ident), region, entries in read_table(names_path):
        country = region.split("-")[0]
        sub = region if "-" in region else ""
        loc = loc_x = en = False
        seen = set()
        for tag, text, kind, _source, _where in entries:
            if tag in seen:
                continue
            seen.add(tag)
            if kind not in (OFFICIAL, LOCAL) or tag == tags.UND:
                continue
            if tags.language(tag) == "en":
                en = True
            if not (loc and loc_x):
                a, b = local.matches(country, tag, text, sub)
                loc, loc_x = loc or a, loc_x or b
        out[f"{pack}/{layer}/{ident}"] = (loc, loc_x, en)
    return out


def feature_coverage(present, feats):
    """{country: {group: [features, with local, with local (not English), with English,
    population of the features, ... with local, ... with local (not English), ... with English]}},
    "*" for the world and "--" for features in no country. Population is the features' own (cities,
    towns, admin1 ...; 0 where a layer has none)."""
    out = defaultdict(lambda: defaultdict(lambda: [0] * 8))
    for fid, country, group, p in zip(feats.fid, feats.country, feats.group, feats.population, strict=True):
        loc, loc_x, en = present.get(fid, (False, False, False))
        for c in (country or "--", "*"):
            row = out[c][group]
            row[0] += 1
            row[1] += loc
            row[2] += loc_x
            row[3] += en
            row[4] += p
            row[5] += p * loc
            row[6] += p * loc_x
            row[7] += p * en
    return {c: {g: list(v) for g, v in sorted(gs.items())} for c, gs in sorted(out.items())}


# --- names-pack sizes ---

ROW_BYTES = 8  # per name row: feature (u32), tag (u16), kind and source (u8 each)


def sizes(data, local, continents, admin1=None):
    """Bytes of names per (continent, language key), split between what location packs keep (the
    country's local languages and English) and what names packs would carry (every other
    language), for display names only (the rule's winner per feature and language key) and for
    every candidate (aliases and transliterations too). Compressed sizes are zlib level 9 over
    the rows sorted by feature (a stand-in for zstd)."""
    admin1 = admin1 or {}
    buckets = defaultdict(list)  # (where, scope, continent, lang) -> [row bytes]
    for fid, rows in data.by_feature.items():
        country = data.country[fid]
        cont = continents.get(country, "Other")
        prim = primaries(rows)
        display = {}
        for lang, by_source in prim.items():
            display[lang] = winner(data.group[fid], by_source)[1]
        for tag, name, kind, _, _ in rows:
            lang = language_key(tag)
            if lang in (tags.UND,):
                continue
            keep = lang == "en" or local.matches(country, tag, name, admin1.get(fid, ""))[0]
            where = "location" if keep else "names"
            row = f"{fid}\t{tag}\t{kind}\t{name}\n".encode()
            buckets[(where, "all", cont, lang)].append(row)
            if display.get(lang) == name and kind in (OFFICIAL, LOCAL):
                buckets[(where, "display", cont, lang)].append(row)
                display.pop(lang)  # one display name per key
    out = []
    for (where, scope, cont, lang), rows in buckets.items():
        names = sum(len(r) for r in rows)
        raw = sum(len(r.rsplit(b"\t", 1)[1]) for r in rows) + ROW_BYTES * len(rows)
        out.append({
            "pack": where, "scope": scope, "continent": cont, "language": lang, "rows": len(rows),
            "bytes": raw, "zlib": len(zlib.compress(b"".join(rows), 9)), "text_bytes": names,
        })  # fmt: skip
    return sorted(out, key=lambda r: (r["pack"], r["scope"], -r["bytes"]))


def plan(size_rows, scope="display", own_mb=1.0, budget=800, fixed_assets=None):
    """A first names-pack plan: per continent, a pack per language with at least `own_mb` MB
    (compressed) of names, the rest grouped into one '<continent>-names-other' pack; with the asset
    count against the budget (fixed_assets: the release's other assets)."""
    packs = defaultdict(lambda: {"languages": [], "zlib": 0, "bytes": 0})
    for r in size_rows:
        if r["pack"] != "names" or r["scope"] != scope:
            continue
        name = (
            f"{r['continent']}-names-{r['language']}"
            if r["zlib"] >= own_mb * 1e6
            else f"{r['continent']}-names-other"
        )
        p = packs[name]
        p["languages"].append(r["language"])
        p["zlib"] += r["zlib"]
        p["bytes"] += r["bytes"]
    fixed = fixed_assets or 0
    return {
        "scope": scope, "own_pack_threshold_mb": own_mb, "packs": len(packs), "other_assets": fixed,
        "total_assets": len(packs) + fixed, "budget": budget, "fits": len(packs) + fixed <= budget,
        "largest": sorted(
            ({"pack": k, "zlib": v["zlib"], "languages": len(v["languages"])} for k, v in packs.items()),
            key=lambda x: -x["zlib"],
        )[:15],
        "total_zlib": sum(v["zlib"] for v in packs.values()),
    }  # fmt: skip
