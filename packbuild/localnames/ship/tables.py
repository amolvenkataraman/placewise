"""The names tables packs carry (docs/pack-format.md, "Names tables"; docs/naming.md, "Where names
come from"): from the candidate table (packbuild.localnames.candidates), every feature's final
entries in the order the spec gives, its region, and where each entry goes.

Per feature:

1. **Kinds.** Wikidata's `official` names (P1448, formal names) become aliases: they are never
   display names.
2. **Tags.** Han-script names get the script their characters show (Simplified or Traditional, by
   CLDR's Simplified-Traditional transform), whatever their source tagged: CLDR's bare `zh` locale
   is Simplified, GeoNames' `zh-Hant` rows are sometimes Simplified and Wikidata's bare `zh` labels
   often Traditional. A name whose characters are the same in both scripts takes the script its
   tag gives, else its region's (Hant in TW, HK and MO, else Hans); a Latin-script name under a
   bare `zh` is `zh-Latn` (pinyin). Wikidata's `mul` labels (one
   spelling for many languages) take the first local language of the feature's region written in
   their script, and are dropped where there is none.
3. **Normalisation.** CLDR's English country names: " & " as " and ", a leading "St. " as "Saint "
   (decision 0001, rule 1). A city, town or locality by its name and not by a title ("Lima (Buenos
   Aires)", "Municipio de Zumpango"): packbuild.localnames.ship.titles.
4. **Curated rows** (placewise-data `datasets/names`): `overrides.json` adds its name as an
   `official` entry from source `override`, ranked first, and the name it replaces becomes an alias
   (0001 rule 8); its `excluded_aliases` drop a name (`exclude`) or replace its text (`replace`)
   in every language (packbuild.excluded_names);
   `admin1.json` gives admin-1 units' English names, as overrides citing the row's decision (a
   contested place's) or none; of `aliases.json`, a city's former English name ("Mysore") is kind
   `former`, never the one shown, and a suppressed one ("Sealdah" of Kolkata) is dropped. Every
   decision a row cites that touches a feature is recorded with its status.
5. **Characterising terms.** An alias matching analysis.CHARACTERISING is dropped.
6. **Order.** Entries are grouped by tag (ascending); in each group the display candidates
   (`official`, `local`) come first: those written in the tag's script before the others (a
   Latin `Tōkyō-to` is not a Japanese display name while 東京都 is there, nor a kana reading),
   then in the proposed ranking's order (analysis.RANK_ADMIN for countries and admin-1, in
   English RANK_ADMIN_EN: Natural Earth's English name before Wikidata's label, decision 0001 rule
   3; RANK_PLACE for the rest; unlisted sources after, by name), ties in the candidates' order; then
   the other kinds. A (tag, text) pair appears once, from its best-ranked candidate.
7. **Region** (`names/region`): a country's own code; an admin-1 unit's own ISO 3166-2 code when
   the language policy has an entry for it; for other features the first-level region their point
   lies in when the policy has an entry for it; else the country, else "".
8. **Where**: `location` when the tag's language is one of the region's local languages
   (tags.Local), English, or `und`; else `names` (a names pack).
9. **English fallback** (packbuild.localnames.english.fallback): a feature without an English
   display name, shown in another script than Latin, gets one `en` entry of kind
   `transliteration`, a source's romanisation or the build's (source `romanized:<scheme>`).

The output, `names-<version>.tsv.gz`, has one row per entry: pack, layer, id, region, tag, text,
kind, source, where; rows grouped by feature (sorted by pack, layer, id), each feature's entries
in the order above. `decisions.json` beside it lists, per pack, the decisions its features' curated
rows cite and their statuses.
"""

import gzip
import json
import logging
import re
import zipfile
from collections import defaultdict
from pathlib import Path

from placewise.constants._keys import city_key

from .. import features as feat
from .. import tags
from ..analysis import CHARACTERISING, RANK_ADMIN, RANK_ADMIN_EN, RANK_PLACE, language_key
from ..candidates import ALIAS, LOCAL, OFFICIAL, TRANSLIT, read, write_gz
from .curated import STATUS_SHORT, Curated, status_short
from .titles import plain

log = logging.getLogger("packbuild.localnames")

KINDS = ("official", "local", "alias", "transliteration", "former", "abbreviation")
DISPLAY = frozenset({OFFICIAL, LOCAL})
OVERRIDE = "override"
LOCATION, NAMES = "location", "names"
COLUMNS = ("pack", "layer", "id", "region", "tag", "text", "kind", "source", "where")
HANT_REGIONS = frozenset({"TW", "HK", "MO"})
_ADMIN = frozenset({feat.COUNTRY, feat.ADMIN1})
_RANKS = {
    kind: {pair: i for i, pair in enumerate(rule)}
    for kind, rule in (("admin", RANK_ADMIN), ("admin-en", RANK_ADMIN_EN), ("place", RANK_PLACE))
}


# --- Han scripts -----------------------------------------------------------------------------------


class HanScripts:
    """Which Han characters are only Simplified, or only Traditional: from CLDR's
    Simplified-Traditional transform (single-character rules `s↔t`, `s→t`, `s←t` with s ≠ t)."""

    def __init__(self, simplified_only=frozenset(), traditional_only=frozenset()):
        self.simplified_only = frozenset(simplified_only)
        self.traditional_only = frozenset(traditional_only)

    @classmethod
    def from_rules(cls, text):
        simp, trad = set(), set()
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip().rstrip(";").strip()
            m = re.fullmatch(r"(\S)\s*(↔|→|←)\s*(\S)", line)
            if m and m.group(1) != m.group(3):
                simp.add(m.group(1))
                trad.add(m.group(3))
        return cls(simp - trad, trad - simp)

    @classmethod
    def from_cldr(cls, cldr_zip):
        with zipfile.ZipFile(cldr_zip) as z:
            xml = z.read("common/transforms/Simplified-Traditional.xml").decode("utf-8")
        return cls.from_rules(xml)

    def script(self, text):
        """ "Hans", "Hant", or "" when the characters say neither (or both)."""
        s = any(c in self.simplified_only for c in text)
        t = any(c in self.traditional_only for c in text)
        return "Hans" if s and not t else "Hant" if t and not s else ""


def _han_tag(tag, text, region, han):
    """The tag of a Chinese name with the script its characters show."""
    language, script, rgn, variants = tags.split(tag)
    if language != "zh" or script not in ("", "Hans", "Hant") or variants:
        return tag
    written = tags.detect_script(text)
    if written == "Latn" and not script:  # pinyin under a bare zh
        return tags.join(language, "Latn", rgn)
    if written != "Hani":
        return tag
    shown = han.script(text)
    if shown:
        script = shown
    elif not script:
        script = "Hant" if (rgn or region.split("-")[0]) in HANT_REGIONS else "Hans"
    return tags.join(language, script, rgn)


# --- one feature -----------------------------------------------------------------------------------


def normalise_en_country(text):
    """CLDR `en` country names as labels (0001 rule 1)."""
    text = text.replace(" & ", " and ")
    return "Saint " + text[4:] if text.startswith("St. ") else text


def _rank(group, source, kind, mul=False, fit=0, english=False):
    """Sort key of an entry within its tag: display candidates first, those written in the tag's
    script (`fit` 0) before the others, then by the ranking (`english`: an English tag's)."""
    if kind in DISPLAY:
        table = _RANKS[("admin-en" if english else "admin") if group in _ADMIN else "place"]
        if source == OVERRIDE:
            return (0, -1, -1, 0, source)
        pos = table.get((source, kind))
        if mul:
            return (0, fit, len(table) + 1, KINDS.index(kind), source)
        return (0, fit, len(table) if pos is None else pos, KINDS.index(kind), source)
    return (1, fit, 0, KINDS.index(kind) if kind in KINDS else len(KINDS), source)


_FITS = {"Jpan": ("Jpan", "Hani", "Kana"), "Kore": ("Kore", "Hang", "Hani"), "Hans": ("Hani",),
         "Hant": ("Hani",)}  # fmt: skip


def script_fit(tag, text, likely):
    """0 when `text` is written in the script `tag` stands for (its script subtag, else CLDR's
    likely script of its language), 1 for a kana-only Japanese name (a reading, where a name in
    kanji exists), 2 for another script; 0 when the script can't be told."""
    language, script, _, _ = tags.split(tag)
    want = script or tags.split(likely.get(language, ""))[1]
    have = tags.detect_script(text)
    if not want or not have or language in (tags.UND, tags.MUL):
        return 0
    if want == "Jpan" and have in ("Jpan", "Kana") and not any(tags._block(ord(c)) == "Hani" for c in text):
        return 1
    return 0 if have == want or have in _FITS.get(want, ()) else 2


class Builder:
    """Final entries per feature from its candidates (module docstring)."""

    def __init__(self, local, likely, curated=None, han=None):
        self.loc = tags.Local(local, likely)
        self.local = local
        self.likely = likely
        self.curated = curated or Curated()
        self.han = han or HanScripts()
        self.cited = defaultdict(dict)  # pack -> {decision: status}
        self.pack = ""  # the pack of the feature being built (whose decisions are recorded)

    def region(self, country, admin1, group="", ident=""):
        """A country's region is its own code; an admin-1 unit's its own ISO 3166-2 code when the
        policy lists it; any other feature's the first-level region its point lies in when the
        policy lists that, else its country ("" for none). Never a country's or a unit's point:
        Canada's box centre lies in Nunavut."""
        if group == feat.COUNTRY:
            return country or ""
        if group == feat.ADMIN1 and ident.startswith("iso:"):
            own = ident.removeprefix("iso:")
            return own if own in self.local else (country or "")
        if admin1 and admin1 in self.local:
            return admin1
        return country or ""

    def _local_tags(self, region, country):
        return self.local.get(region) or self.local.get(country) or []

    def _mul_tag(self, name, region, country):
        script = tags.detect_script(name)
        for t in self._local_tags(region, country):
            lang, s, _, _ = tags.split(t)
            want = s or tags.split(self.likely.get(lang, ""))[1]
            if want and want == script:
                return t
        return None

    def entries(self, ident, group, country, admin1, rows):
        """(region, [(tag, text, kind, source, where)]) of a feature from its candidates `rows`
        [(tag, name, kind, source)]."""
        region = self.region(country, admin1, group, ident)
        cands = []  # (tag, text, kind, source, mul)
        for tag, name, kind, source in rows:
            mul = False
            if source == "wikidata" and kind == OFFICIAL:
                kind = ALIAS
            if tag == tags.MUL:
                tag = self._mul_tag(name, region, country)
                if tag is None:
                    continue
                mul = True
            tag = _han_tag(tag, name, region, self.han)
            if group == feat.COUNTRY and tags.language(tag) == "en" and source.startswith("cldr"):
                name = normalise_en_country(name)
            cands.append([tag, name, kind, source, mul])
        if group == feat.COUNTRY and ident in STATUS_SHORT and status_short(cands):
            self._cite(STATUS_SHORT[ident])
        cands = self._curate(ident, self.curated.city_names(ident, plain(group, cands)))
        self._regional(group, cands)
        best = {}
        for i, (tag, text, kind, source, mul) in enumerate(cands):
            if kind in (ALIAS, TRANSLIT) and CHARACTERISING.search(text):
                continue
            key = (tag, text)
            en = language_key(tag) == "en"
            rank = (*_rank(group, source, kind, mul, script_fit(tag, text, self.likely), en), i)
            if key not in best or rank < best[key][0]:
                best[key] = (rank, kind, source)
        ordered = sorted(best.items(), key=lambda kv: (kv[0][0], kv[1][0]))
        out = []
        for (tag, text), (_, kind, source) in ordered:
            source = source.split("~", 1)[0]  # "cldr~provisional" ranks lower; its source is cldr
            out.append((tag, text, kind, source, self.where(tag, text, country, region)))
        return region, out

    def _regional(self, group, cands):
        """A regional tag's display name that differs from its language key's ranked winner, and
        comes from a lower-ranked source, becomes an alias: the ranking picks one name per
        language key, and a reader asking for the regional tag must not get a lower-ranked one
        (Wikidata's zh-Hant-TW "中華民國" against CLDR's zh-Hant "台灣"). Regional names of a
        source ranked as high stay (CLDR's pt-PT beside its pt)."""
        win = {}  # language key -> (rank without position, text)
        for tag, text, kind, source, mul in cands:
            if kind in DISPLAY:
                key = language_key(tag)
                r = _rank(group, source, kind, mul, script_fit(tag, text, self.likely), key == "en")
                if key not in win or r < win[key][0]:
                    win[key] = (r, text)
        for c in cands:
            tag, text, kind, source, mul = c
            if kind not in DISPLAY or not tags.split(tag)[2]:
                continue
            en = language_key(tag) == "en"
            r = _rank(group, source, kind, mul, script_fit(tag, text, self.likely), en)
            best_rank, best_text = win[language_key(tag)]
            if text != best_text and r[:3] > best_rank[:3]:
                c[2] = ALIAS

    def where(self, tag, text, country, region):
        language = tags.language(tag)
        if language in ("en", tags.UND):
            return LOCATION
        sub = region if "-" in region else ""
        return LOCATION if self.loc.matches(country, tag, text, sub)[0] else NAMES

    def _cite(self, decision):
        if decision:
            self.cited[self.pack][decision] = self.curated.statuses.get(decision, "unknown")

    def _curate(self, ident, cands):
        for _, name, repl, decision in self.curated.excluded.get(ident, ()):
            hit = False
            for c in cands:
                if c[0] is not None and city_key(c[1]) == city_key(name):  # in any language
                    hit = True
                    if repl is None:
                        c[0] = None
                    else:
                        c[1] = repl
            if hit:
                self._cite(decision)
        cands = [c for c in cands if c[0] is not None]
        for tag, name, replaces, decision in self.curated.overrides.get(ident, ()):
            for c in cands:
                if c[0] == tag and c[1] == replaces and c[2] in DISPLAY:
                    c[2] = ALIAS
            cands.append([tag, name, OFFICIAL, OVERRIDE, False])
            self._cite(decision)
        return cands


# --- the whole table -------------------------------------------------------------------------------


def split_fid(fid):
    """(pack, layer, id) of a candidate table's feature id "<pack>/<layer>/<id>"."""
    pack, layer, ident = fid.split("/", 2)
    return pack, layer, ident


def build(pack_dirs, candidates_path, out, data_root=None):
    """Write <out>/names-<version>.tsv.gz and <out>/decisions.json; returns the table's path."""
    from placewise.packs import open_pack

    from ... import datasets
    from .. import pipeline
    from ..sources import inputs

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    versions = {open_pack(Path(p)).version for p in pack_dirs}
    if len(versions) != 1:
        raise ValueError(f"the packs have several versions: {sorted(versions)}")
    version = versions.pop()
    feats = feat.load(pack_dirs)
    place = {
        f: (g, c, a) for f, g, c, a in zip(feats.fid, feats.group, feats.country, feats.admin1, strict=True)
    }
    canon, local, _ = pipeline.canon_and_languages()
    data_root = Path(data_root) if data_root else datasets.root().parent
    from ..english import fallback, schemes

    cldr = inputs.path("cldr", "common")
    builder = Builder(local, canon.likely, Curated.load(data_root), HanScripts.from_cldr(cldr))
    schemes.use_cldr(cldr)
    classes = defaultdict(int)
    per = defaultdict(list)
    for r in read(candidates_path):
        per[r["fid"]].append((r["tag"], r["name"], r["kind"], r["source"]))
    log.info("%d features with candidates", len(per))
    path = out / f"names-{version}.tsv.gz"
    counts = defaultdict(int)
    with write_gz(path) as f:
        f.write("\t".join(COLUMNS) + "\n")
        for fid in sorted(per, key=split_fid):
            group, country, admin1 = place.get(fid, ("", "", ""))
            pack, layer, ident = split_fid(fid)
            builder.pack = pack
            region, entries = builder.entries(ident, group, country, admin1, per[fid])
            entries, cls = fallback.extend(entries, region)
            classes[cls] += 1
            for decision in fallback.decisions(entries):
                builder._cite(decision)
            for tag, text, kind, source, where in entries:
                counts[where] += 1
                f.write("\t".join((pack, layer, ident, region, tag, _tsv(text), kind, source, where)) + "\n")
    doc = {
        "version": version,
        "entries": dict(counts),
        "english": {c: classes[c] for c in fallback.CLASSES},
        "decisions": {p: dict(sorted(d.items())) for p, d in sorted(builder.cited.items())},
    }
    (out / "decisions.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return path


def _tsv(text):
    return text.replace("\t", " ").replace("\n", " ")


def read_table(path):
    """Yield ((pack, layer, id), region, [(tag, text, kind, source, where)]) per feature of a
    names-<version>.tsv.gz, in file order."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        if tuple(head) != COLUMNS:
            raise ValueError(f"{path}: columns {head}, expected {list(COLUMNS)}")
        key, region, entries = None, "", []
        for line in f:
            p, layer, ident, rgn, tag, text, kind, source, where = line.rstrip("\n").split("\t")
            k = (p, layer, ident)
            if k != key:
                if key is not None:
                    yield key, region, entries
                key, region, entries = k, rgn, []
            entries.append((tag, text, kind, source, where))
        if key is not None:
            yield key, region, entries
