"""Traceability of contested strings (the v0.3.0 plan, G3): every string the engine can emit about a
contested place names a decision of placewise-data's register.

    found = trace(docs, register_ids, load_extra(root), repo_rules())
    missing = untraced(found, register_ids)

A place is **contested** when the worldview dataset gives it a per-view answer or name: a key of
`areas`, `units`, `subdivisions` (and its `view_only` units), `names` and `maritime`. A country
that holds or receives a disputed area is not contested by that alone, nor is a place whose
default English label `names/overrides.json` corrects (its label is listed, with its decision).

The strings listed (`Traced.what`), each with the decision it cites:

- `name`, `name:<view>`, `name:<view>:<tag>`, `alias`: `worldviews/names.json`, the view-specific
  names, dual water names and the TW/CN renames (the entry's decision);
- `unit-name`: `worldviews/subdivisions.json` `view_only`, Taiwan, Hong Kong and Macao as admin-1
  units of China under CN (the unit's);
- `area-name`: `worldviews/areas.json` `ne_name`, the disputed area's name (`Result.disputed`);
- `assign:<view>`: `areas`, `units`, `subdivisions`, `maritime`, who a place answers to under a
  view (the answer's own decision, else the entry's); `eez`: maritime zones (the zone's);
- `label:<tag>`, `replaced:<tag>`, `excluded:<tag>`: `names/overrides.json`, label overrides, the
  label each replaces (an alias, 0001 rule 8) and aliases never shown (the entry's);
- `admin1-name`, `alias:<kind>`, `state-name`, `district-name:<tag>`: `names/admin1.json`,
  `aliases.json` (country aliases), `ind.json`, `hkg.json`, where the place is contested (a
  `decision` field);
- `override:<type>`: the override rules shipped with placewise (`placewise/overrides/repo`) whose
  place or text is contested (a `decision` field);
- `country-name`, `country-alias`: placewise's country table (`placewise.world.country`, and what
  location text is matched against) for contested countries (the dataset entry or register record
  about that place saying the same string, else the table's `DECISIONS`).

A string whose decision is not a record of the register is untraced too. Nothing here invents a
decision: an untraced string is reported (`python -m packbuild.worldviews trace`), for the
maintainer to decide.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from . import DE_FACTO


@dataclass(frozen=True, order=True)
class Traced:
    source: str  # the dataset file (datasets/...) or rule file
    key: str  # the place, or the entry's key
    what: str  # what kind of string (the module's table)
    text: str  # the string, or the assignment ("country=PK admin1=-")
    decision: str | None  # the register id cited; None: none cited

    def line(self, statuses):
        status = statuses.get(self.decision, "UNKNOWN") if self.decision else "UNTRACED"
        return f"{self.decision or '----'} {status:<9} {self.source} {self.key} {self.what}: {self.text}"


def _iso(code):
    """A dataset country code as a pack id: `CN` is `iso:CN`, `ne:SOL` stays."""
    if code is None:
        return None
    return code if ":" in code else f"iso:{code}"


def contested_places(docs):
    """Every id the worldview dataset gives a per-view answer or name: the keys of its files."""
    out = set(docs["areas"]["areas"]) | set(docs["units"]["units"])
    subs = docs["subdivisions"]
    out |= set(subs["subdivisions"]) | set(subs.get("view_only", {}))
    out |= set(docs["names"]["names"])
    for e in docs["maritime"]["disputes"].values():
        out.update(e.get("areas", ()))
    return out


def _assignment(a):
    parts = [f"country={a.get('country') or a.get('holder') or '-'}"]
    for field in ("admin1", "admin2"):
        if field in a:
            parts.append(f"{field}={a[field] or '-'}")
    if a.get("demote"):
        parts.append("demote")
    return " ".join(parts)


def _worldviews(docs):
    from . import repo_path

    out = []
    for doc_key, field in (("areas", "areas"), ("units", "units"), ("subdivisions", "subdivisions")):
        src = repo_path(doc_key)
        for key, e in docs[doc_key][field].items():
            d = e.get("decision")
            if doc_key == "areas" and e.get("ne_name"):
                out.append(Traced(src, key, "area-name", e["ne_name"], d))
            out.append(Traced(src, key, f"assign:{DE_FACTO}", _assignment(e), d))
            for view, a in e.get("views", {}).items():
                out.append(Traced(src, key, f"assign:{view}", _assignment(a), a.get("decision", d)))
    src = repo_path("subdivisions")
    for uid, u in docs["subdivisions"].get("view_only", {}).items():
        out.append(Traced(src, uid, "unit-name", u["name"], u.get("decision")))
    src = repo_path("names")
    for key, e in docs["names"]["names"].items():
        d = e.get("decision")
        out.append(Traced(src, key, "name", e["default"], d))
        for view, text in e.get("views", {}).items():
            out.append(Traced(src, key, f"name:{view}", text, d))
        for view, by_tag in e.get("languages", {}).items():
            for tag, text in by_tag.items():
                out.append(Traced(src, key, f"name:{view}:{tag}", text, d))
        for alias in e.get("aliases", ()):
            out.append(Traced(src, key, "alias", alias, d))
    src = repo_path("maritime")
    for slug, e in docs["maritime"]["disputes"].items():
        d = e.get("decision")
        out.append(Traced(src, slug, "name", e["name"], d))
        out.append(Traced(src, slug, f"assign:{DE_FACTO}", f"country={e.get('holder') or '-'}", d))
        for view, c in e.get("views", {}).items():
            out.append(Traced(src, slug, f"assign:{view}", f"country={c or '-'}", d))
        for z in e.get("eez", ()):
            out.append(Traced(src, slug, "eez", f"{z['mrgid']} {z['name']}", z.get("decision", d)))
    src = repo_path("overrides")
    for o in docs["overrides"]["overrides"]:
        out.append(Traced(src, o["id"], f"label:{o['lang']}", o["name"], o.get("decision")))
        if o.get("replaces"):  # the label it replaces stays an alias (0001 rule 8)
            out.append(Traced(src, o["id"], f"replaced:{o['lang']}", o["replaces"], o.get("decision")))
    for o in docs["overrides"].get("excluded_aliases", ()):
        out.append(Traced(src, o["id"], f"excluded:{o['lang']}", o["name"], o.get("decision")))
    return out


def load_extra(root):
    """The name files beside `names/overrides.json` whose strings may name a contested place:
    {file name: document}, missing files left out."""
    out = {}
    for name in ("admin1.json", "aliases.json", "ind.json", "hkg.json"):
        p = Path(root) / "names" / name
        if p.is_file():
            out[name] = json.loads(p.read_text(encoding="utf-8"))
    return out


def _extra(extra, places):
    """The strings of the other name files that name a contested place."""
    out = []
    src = "datasets/names/"
    for e in extra.get("admin1.json", {}).get("names", ()):
        if e["id"] in places:
            out.append(Traced(src + "admin1.json", e["id"], "admin1-name", e["name"], e.get("decision")))
    for e in extra.get("aliases.json", {}).get("aliases", ()):
        if e.get("city"):
            continue  # a city's alias: a city's name is the same in every view
        target = _iso(e.get("country"))
        if target in places:
            what = f"alias:{e['kind']}"
            out.append(Traced(src + "aliases.json", target, what, e["text"], e.get("decision")))
    for u in extra.get("ind.json", {}).get("units", ()):
        if u.get("kind") != "state":
            continue
        target = f"iso:IN-{u['state']}"
        if target in places:
            names = [u["name"], *(f["name"] for f in u.get("former", ()))]
            for n in names:
                out.append(Traced(src + "ind.json", target, "state-name", n, u.get("decision")))
    districts = extra.get("hkg.json", {}).get("districts", {})
    items = districts.items() if isinstance(districts, dict) else ()
    for fid, by_tag in items:
        if fid in places:
            for tag, n in sorted(by_tag.items()):
                out.append(Traced(src + "hkg.json", fid, f"district-name:{tag}", n, None))
    return out


def repo_rules(directory=None):
    """The override rule files shipped with placewise: [(file name, rule type, rule)]."""
    from placewise.overrides.loading import REPO_DIR

    folder = Path(directory or REPO_DIR)
    out = []
    for p in sorted(folder.glob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        for kind, rules in sorted(doc.items()):
            for rule in rules if isinstance(rules, list) else ():
                out.append((p.name, kind, rule))
    return out


def _rules(rules, places, strings):
    """The repo rules that touch a contested place or say a contested string."""
    out = []
    for name, kind, rule in rules:
        # the rule's own place (an alias's `country` only narrows where it applies)
        ids = {rule.get(k) for k in ("id", "means", "locality", "target")}
        texts = {rule.get(k) for k in ("text", "name", "label", "city")}
        if ids & places or texts & strings:
            shown = rule.get("text") or rule.get("name") or rule.get("label") or rule.get("id")
            key = min(ids & places) if ids & places else min(str(i) for i in ids - {None})
            src = f"placewise/overrides/repo/{name}"
            out.append(Traced(src, key, f"override:{kind}", str(shown), rule.get("decision")))
    return out


def country_table():
    """placewise's own country table (placewise.constants.countries.countries, the names and
    aliases `placewise.world.country` answers, and the forms it only matches): [(pack id, name,
    aliases, {string: decision})], the decisions its `DECISIONS` cites."""
    from placewise.constants.countries import countries as table

    cited = {}
    for decision, by_country in table.DECISIONS.items():
        for code, texts in by_country.items():
            for t in texts:
                cited[(code, t)] = decision
    return [
        (
            f"iso:{c.alpha2}",
            c.name,
            (*c.aliases, *c.matched),
            {t: cited[(c.alpha2, t)] for t in (c.name, *c.aliases, *c.matched) if (c.alpha2, t) in cited},
        )
        for c in table.COUNTRIES
    ]


def register_strings(index_doc):
    """{place id: {string: decision ids}} of what each record answers about the places it names:
    its label, view labels and per-view answers."""
    out = {}
    for e in index_doc["decisions"]:
        texts = {e.get("label"), *e.get("view_labels", {}).values()}
        for answer in e.get("answers", {}).values():
            texts.update(v for v in answer.values() if isinstance(v, str))
        for place in e.get("places", ()):
            for t in texts - {None}:
                out.setdefault(place["id"], {}).setdefault(t, set()).add(e["id"])
    return out


def _countries(table, places, found, by_register):
    """The names and aliases of placewise's country table for contested countries, each traced to
    the dataset entry or register record about that place that says the same string."""
    said = {}
    for t in found:
        if t.decision:
            said.setdefault((t.key, t.text), t.decision)
    out = []
    src = "placewise/constants/countries/countries.py"
    for pid, name, aliases, cited in table:
        if pid not in places:
            continue
        for what, text in (("country-name", name), *(("country-alias", a) for a in aliases)):
            d = said.get((pid, text))
            if d is None:
                ids = sorted(by_register.get(pid, {}).get(text, ()))
                d = ids[0] if ids else cited.get(text)
            out.append(Traced(src, pid, what, text, d))
    return out


def trace(docs, register_ids, extra=None, rules=(), countries=(), by_register=None):
    """Every contested string with the decision it cites (None: none, or not a register id)."""
    places = contested_places(docs)
    found = _worldviews(docs)
    found += _extra(extra or {}, places)
    strings = {t.text for t in found if not t.what.startswith(("assign", "eez"))}
    found += _rules(rules, places, strings)
    found += _countries(countries, places, found, by_register or {})
    traced = lambda t: t.decision in register_ids  # noqa: E731
    return sorted(set(found), key=lambda t: (traced(t), t.source, t.key, t.what, t.text))


def untraced(found, register_ids):
    """The strings that cite no decision, or one the register does not have."""
    return [t for t in found if t.decision not in register_ids]


def statuses(index_path):
    """{decision id: status} of the register's index.json."""
    doc = json.loads(Path(index_path).read_text(encoding="utf-8"))
    return {e["id"]: e.get("status", e.get("recorded_status", "proposed")) for e in doc["decisions"]}
