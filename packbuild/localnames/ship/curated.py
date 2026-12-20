"""The curated names of placewise-data (`datasets/names`) and the decisions they cite."""

import json
from collections import defaultdict
from pathlib import Path

from .. import tags
from ..candidates import ALIAS, LOCAL, OFFICIAL

FORMER = "former"
DISPLAY = frozenset({OFFICIAL, LOCAL})

# decision 0001 rule 2a in every language: CLDR's default name of Hong Kong and Macao carries the
# status descriptor ("中國香港特別行政區", "Hongkong SAS China"); CLDR's own alt-short form is the
# name (the English overrides of 0005 and 0006 say so for `en`). Palestine is not here: its names
# are decided per language (0020, 0053).
STATUS_SHORT = {"iso:HK": "0005", "iso:MO": "0006"}


class Curated:
    """placewise-data datasets/names: overrides, excluded and replaced aliases, admin-1 names, the
    cities' former and suppressed names (aliases.json); and the status of every decision
    (decisions/index.json, recomputed when the lockfile is there)."""

    def __init__(self, overrides=(), excluded=(), admin1=(), statuses=None, aliases=()):
        self.overrides = defaultdict(list)  # id -> [(tag, name, replaces, decision)]
        for o in overrides:
            self.overrides[o["id"]].append((o["lang"], o["name"], o.get("replaces"), o.get("decision")))
        self.excluded = defaultdict(list)  # id -> [(tag, name, replacement or None, decision)]
        for e in excluded:
            repl = e.get("replacement") if e.get("action") == "replace" else None
            self.excluded[e["id"]].append((e["lang"], e["name"], repl, e.get("decision")))
        for a in admin1:
            self.overrides[a["id"]].append(("en", a["name"], a.get("ne_name_en"), a.get("decision")))
        self.former, self.suppressed = defaultdict(set), defaultdict(set)  # id -> {text}
        for a in aliases:
            if a.get("geonames") and a["kind"] in ("former", "suppress"):
                table = self.former if a["kind"] == "former" else self.suppressed
                table[f"geonames:{a['geonames']}"].add(a["text"].casefold())
        self.statuses = statuses or {}

    @classmethod
    def load(cls, data_root):
        """From a placewise-data checkout (missing files: nothing curated)."""
        data_root = Path(data_root)
        names = data_root / "datasets" / "names"
        doc = _json(names / "overrides.json") or {}
        admin1 = (_json(names / "admin1.json") or {}).get("names", [])
        aliases = (_json(names / "aliases.json") or {}).get("aliases", [])
        excluded = doc.get("excluded_aliases", [])
        return cls(doc.get("overrides", []), excluded, admin1, _statuses(data_root), aliases)

    def city_names(self, ident, cands):
        """`cands` ([tag, name, kind, source, mul]) by what aliases.json says of a city's names: in
        English a former name ("Mysore" of Mysuru) is kind `former`, so never the one shown, and a
        name the dataset suppresses ("Sealdah" of Kolkata) is dropped."""
        former, suppressed = self.former.get(ident, ()), self.suppressed.get(ident, ())
        if not former and not suppressed:
            return cands
        out = []
        for c in cands:
            if tags.language(c[0]) in ("en", tags.UND):
                if c[1].casefold() in suppressed:
                    continue
                if c[1].casefold() in former:
                    c[2] = FORMER
            out.append(c)
        return out


def _json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _statuses(data_root):
    """{decision id: status}: recomputed by packbuild.decisions where the lockfile is readable, else
    the status index.json records; {} without a register."""
    from ... import decisions, lockfile

    path = data_root / "decisions" / decisions.NAME
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    try:
        computed, _ = decisions.statuses(doc, lockfile.load(lockfile.default_path()), data_root)
        return {i: s for i, (s, _) in computed.items()}
    except (OSError, ValueError, KeyError):
        return {e["id"]: e.get("status", e.get("recorded_status", "proposed")) for e in doc["decisions"]}


def status_short(cands):
    """CLDR's alt-short form becomes the name and its default an alias (STATUS_SHORT): per tag
    with one default and one alternative text, then for a default left with none in its tag
    when its language has one alternative text, carried to that tag (in Hong Kong CLDR zh's
    "中国香港特别行政区" is tagged zh-Hans by its script, its "香港" zh-Hant). Whether it applied."""
    per_tag, alts_of, done = defaultdict(lambda: ([], [])), defaultdict(dict), False
    for c in cands:
        if c[3].split("~", 1)[0] == "cldr":
            per_tag[c[0]][0 if c[2] in DISPLAY else 1].append(c)
            if c[2] not in DISPLAY:
                alts_of[tags.language(c[0])].setdefault(c[1], c)
    for tag, (display, alts) in per_tag.items():
        other = alts_of[tags.language(tag)]
        if len({c[1] for c in display}) != 1 or len({c[1] for c in alts or other.values()}) != 1:
            continue
        if not alts:
            _, text, _, source, mul = next(iter(other.values()))
            alts.append([tag, text, ALIAS, source, mul])
            cands.append(alts[-1])
        for c in display:
            c[2] = ALIAS
        for c in alts:
            c[2] = LOCAL
        done = True
    return done
