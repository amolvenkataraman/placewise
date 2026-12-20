"""What the worldview checks share (see the package docstring): the files' keys and id
syntax, the check context, and the checks every kind of entry makes."""

import re

from ..languages import countries_required
from . import DE_FACTO, NE_NONE, repo_path

RE_COUNTRY = re.compile(r"^([A-Z]{2}|ne:[A-Z]{3})$")
RE_ADMIN1 = re.compile(r"^(iso:[A-Z]{2}-[A-Z0-9]{1,3}|ne:.+)$")
RE_AREA = re.compile(r"^ne:\d+$")
RE_UNIT = re.compile(r"^(iso:[A-Z]{2}|ne:[A-Z]{3})$")
RE_DECISION = re.compile(r"^\d{4}$")
RE_NE = re.compile(r"^([A-Z0-9]{3}|-99)$")
RE_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RE_NAME_ID = re.compile(r"^(iso:[A-Z]{2}(-[A-Z0-9]{1,3})?|ne:.+|wikidata:Q\d+|hydrolakes:\d+)$")
RE_OVERRIDE_ID = re.compile(RE_NAME_ID.pattern[:-2] + r"|geonames:\d+)$")  # cities are named by overrides too
RE_RULE = re.compile(r"^\d[a-z]?$")
# a BCP-47 tag in canonical case (language, Script, REGION, variants): `zh-Hant`, `nan-Latn-tailo`
RE_TAG = re.compile(r"^[a-z]{2,3}(-[A-Z][a-z]{3})?(-[A-Z]{2})?(-[a-z0-9]{5,8})*$")

HEAD = {"_comment", "schema", "sources"}
SOURCE_KEYS = {"title", "url", "retrieved", "archived", "sha256", "licence", "notes"}
VIEW_KEYS = {"country", "admin1", "demote", "ne", "decision"}
AREA_KEYS = {
    "ne_name",
    "ne_type",
    "ne_note",
    "holder",
    "ne_holder",
    "admin1",
    "disputed",
    "views",
    "claimants",
    "decision",
    "sources",
    "notes",
}
UNIT_KEYS = {"ne_name", "holder", "ne_holder", "admin1", "disputed", "views", "decision", "sources", "notes"}
SUB_KEYS = {"ne_country", "holder", "disputed", "area", "claimants", "views", "decision", "sources", "notes"}
VIEW_ONLY_KEYS = {"name", "country", "decision", "sources", "notes"}
NAME_KEYS = {"kind", "default", "views", "languages", "aliases", "decision", "sources", "notes"}
NAME_KINDS = {"country", "admin1", "area", "water"}
DISPUTE_KEYS = {"name", "areas", "holder", "claimants", "views", "eez", "decision", "sources", "notes"}
EEZ_KEYS = {"mrgid", "name", "pol_type", "sovereigns", "decision"}
POL_TYPES = {"200NM", "Overlapping claim", "Joint regime"}
OVERRIDE_KEYS = {"id", "lang", "name", "replaces", "source", "rule", "decision", "rationale"}
EXCLUDED_KEYS = {"id", "lang", "name", "source", "action", "replacement", "decision", "reason"}

TOP = {
    "areas": HEAD | {"areas"},
    "units": HEAD | {"units"},
    "subdivisions": HEAD | {"subdivisions", "view_only"},
    "names": HEAD | {"names"},
    "maritime": HEAD | {"disputes"},
    "overrides": HEAD | {"cldr", "overrides", "excluded_aliases"},
}


class Ctx:
    """What the per-entry checks share: the register, the packs and the problems so far."""

    def __init__(self, register, packs, view_only):
        self.register, self.packs, self.view_only = register, packs, view_only
        self.problems = []

    def add(self, where, text):
        self.problems.append(f"{where}: {text}")

    def decision(self, where, value, key):
        if not isinstance(value, str) or not RE_DECISION.match(value):
            self.add(where, "decision must be a four-digit register id")
        elif value not in self.register.ids:
            self.add(where, f"decision {value} is not in the decision register")
        elif repo_path(key) not in self.register.pins.get(value, frozenset()):
            self.add(
                where, f"decision {value} does not pin {repo_path(key)} (add it to the record's datasets)"
            )

    def view(self, where, code):
        if code == DE_FACTO:
            self.add(where, "de_facto is the entry itself (holder, admin1), not a view")
        elif code not in self.register.views:
            self.add(where, f"unknown view code {code!r} (not in the register's view codes)")
        elif self.packs is not None and code not in self.packs.views:
            self.add(where, f"view {code} is not a view of the world pack")

    def country(self, where, value, nullable=True, answer=True):
        """An answer's country must be a unit of the world pack; a claimant or a sovereign
        (`answer` False) may be any ISO 3166-1 country besides (Tokelau claims Swains Island)."""
        if value is None:
            if not nullable:
                self.add(where, "a country is needed")
            return
        if not isinstance(value, str) or not RE_COUNTRY.match(value):
            self.add(where, f"{value!r} is not a country code (alpha-2 or ne:XXX)")
        elif (
            self.packs is not None
            and value not in self.packs.country_ids()
            and (answer or value not in countries_required())
        ):
            self.add(where, f"country {value} is not in the world pack")

    def admin1(self, where, value):
        if value is None:
            return
        if not isinstance(value, str) or not RE_ADMIN1.match(value):
            self.add(where, f"{value!r} is not an admin-1 id")
        elif value in self.view_only:
            return
        elif self.packs is not None and value not in self.packs.admin1:
            self.add(where, f"admin-1 {value} is neither in the world pack nor a view_only unit")

    def sources(self, where, named, declared):
        if not isinstance(named, list) or not named:
            self.add(where, "needs at least one source")
            return
        for s in named:
            if s not in declared:
                self.add(where, f"unknown source {s!r}")

    def keys(self, where, entry, allowed, required=()):
        if not isinstance(entry, dict):
            self.add(where, "must be an object")
            return False
        if unknown := set(entry) - allowed:
            self.add(where, f"unknown keys {', '.join(sorted(unknown))}")
        for k in required:
            if k not in entry:
                self.add(where, f"needs {k}")
        return True


def check_sources(ctx, where, sources):
    if not isinstance(sources, dict) or not sources:
        ctx.add(where, "sources must be a non-empty object")
        return
    for sid, s in sources.items():
        w = f"{where} sources {sid}"
        if not ctx.keys(w, s, SOURCE_KEYS, ("title",)):
            continue
        if not s.get("url") and not s.get("archived"):
            ctx.add(w, "needs a url or an archived path")


def check_views(ctx, where, views, key):
    if not isinstance(views, dict):
        ctx.add(where, "views must be an object")
        return {}
    for code, answer in views.items():
        w = f"{where} views {code}"
        ctx.view(w, code)
        if not ctx.keys(w, answer, VIEW_KEYS, ("country",)):
            continue
        ctx.country(w, answer.get("country"))
        if "admin1" in answer:
            ctx.admin1(w, answer["admin1"])
        if "ne" in answer and not RE_NE.match(str(answer["ne"])):
            ctx.add(w, f"ne {answer['ne']!r} is not a Natural Earth code")
        if "demote" in answer and not isinstance(answer["demote"], bool):
            ctx.add(w, "demote must be true or false")
        if "decision" in answer:
            ctx.decision(w, answer["decision"], key)
    return views


def answer(entry, view):
    """The country an entry gives under `view` (its holder unless the view differs)."""
    return entry["views"][view]["country"] if view in entry.get("views", {}) else entry.get("holder")


def against_ne(ctx, where, entry, row):
    """Each view's country, and the holder, against Natural Earth's columns of the pack row: a
    difference must record Natural Earth's code (`ne`, `ne_holder`)."""
    own = row["adm0_a3"]
    ne_holder = ctx.packs.unit_of(own)
    if "ne_holder" in entry:
        if entry["ne_holder"] != own:
            ctx.add(where, f"ne_holder {entry['ne_holder']} but Natural Earth's ADM0_A3 is {own}")
    elif ne_holder is not None and entry.get("holder") != ne_holder:
        ctx.add(where, f"holder {entry.get('holder')} but Natural Earth gives {own}; record it in ne_holder")
    for view in sorted(ctx.packs.views & ctx.register.views):
        code = row.get(f"adm0_a3_{view.lower()}", NE_NONE)
        unit = ctx.packs.unit_of(code)
        expected = entry.get("holder") if code == own or unit is None else unit
        got = answer(entry, view)
        recorded = entry.get("views", {}).get(view, {}).get("ne")
        if recorded is not None and recorded != code:
            ctx.add(f"{where} views {view}", f"ne {recorded} but Natural Earth's column says {code}")
        elif got != expected and recorded is None:
            ctx.add(
                f"{where} views {view}",
                f"gives {got} but Natural Earth's column says {code} ({expected}); record it in ne",
            )


def claimants(ctx, where, entry):
    claimants = entry.get("claimants")
    if not isinstance(claimants, list):
        ctx.add(where, "claimants must be a list")
        return
    for c in claimants:
        ctx.country(f"{where} claimants", c, nullable=False, answer=False)
    answers = {entry.get("holder")} | {
        v.get("country") for v in entry.get("views", {}).values() if isinstance(v, dict)
    }
    if missing := sorted(a for a in answers - set(claimants) if a is not None):
        ctx.add(where, f"claimants lack {', '.join(missing)}, which an answer gives")
