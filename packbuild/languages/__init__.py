"""The language policy: which languages people in each country, first-level region and disputed
area use for place names, in order of local use (placewise-data `datasets/languages/`, CC BY 4.0;
placewise-data#1, the companion of placewise#14).

    world = load("world")                       # datasets/languages/world.json
    countries = load_countries()                # {alpha-2: doc} from datasets/languages/<alpha-3>.json
    problems = check(world, countries, admin1)  # [] when valid; admin1: {world pack admin1 id: country}
    policy = Policy(world, countries)
    policy.languages("IN", "iso:IN-TN")         # ("ta", "en")

**Files.** `world.json` holds `countries` (one entry per ISO 3166-1 alpha-2 code, plus Kosovo's `XK`
as Natural Earth uses it), `areas` (Natural Earth's disputed areas by the decision register's
`area:<name>` ids, and the Natural Earth admin-0 units without an ISO code by `ne:XXX`), `tags`
(every BCP-47 tag the dataset uses, with its English name) and `sources`. A per-country file
`<alpha-3>.json` (lowercase, the repository's naming rule) holds `subdivisions`, keyed by the world
pack's admin-1 ids (`iso:IN-TN`; `ne:...` for units without an ISO 3166-2 code), for the first-level
regions whose order differs from their country's, and `sources` of its own.

**An entry** is `{"languages": [tag, ...], "sources": [id, ...]}` plus optional `notes`,
`decision` (a register id, "0044", where the call is contested), `alternates` (a local tag ->
other tags of the same language in another script or variant that some readers prefer, such as
`zh-Hans` for mainland readers of Hong Kong's `zh-Hant-HK`: the resolver may put one in its local
tag's place when asked to, but the default order is the list as written) and, for areas only,
`holder` (the country the de facto view gives the area, null when none) and `views` (a Natural
Earth view code -> the list that view gives instead, where its government names the place in other
languages).

`languages` is the order of local use for place names: the languages the people there and their
administration write place names in, the most used first. Tags are canonical BCP-47 (`zh-Hant-HK`,
`sr-Cyrl`, `fa-AF`) with a script or region subtag where it decides the spelling. A Latin-script
local name is not English: `en` is listed only where English is itself in local use.

**Resolution** (placewise#14): the caller's `languages=`, then the library or server setting
(default `local`), then the operator's per-region overrides, then this dataset's list for the place,
then the stored name. The list for a place is its disputed area's (under the view asked for, `views`
first), else its first-level region's, else its country's: an area or a special administrative
region never inherits by accident, since each has its own entry.

**Seed.** `seed(territory_info, likely)` is the starting order Unicode CLDR's territoryInfo gives (its
official and de facto official languages by population share); `python -m packbuild.languages seed`
prints it beside the curated lists, so a reviewer sees every departure, each of which cites its
source and says why in `notes`.

Modules: this one (loading, tags, the Policy), `check` (validation; `world_pack_ids` of a built world
pack), `cldr` (the CLDR seed), `__main__` (`python -m packbuild.languages check|seed`).
"""

import hashlib
import json
import re
from pathlib import Path

from placewise.constants.countries.countries import BY_ALPHA2

from .. import datasets

FOLDER = "languages"
WORLD = "world"
SCHEMA = 1
LOCAL = "local"  # the resolver's token for "this dataset's list"; never a tag here
# codes Natural Earth gives a country outside ISO 3166-1 (Kosovo's user-assigned code)
EXTRA_COUNTRIES = frozenset({"XK"})

ENTRY_KEYS = frozenset({"languages", "sources", "notes", "decision", "alternates"})
AREA_KEYS = ENTRY_KEYS | {"holder", "views"}
WORLD_KEYS = frozenset({"_comment", "schema", "cldr", "sources", "tags", "countries", "areas"})
COUNTRY_KEYS = frozenset({"_comment", "schema", "country", "sources", "subdivisions"})
SOURCE_KEYS = frozenset({"title", "url", "retrieved", "archived", "sha256", "licence", "notes"})

# canonical BCP-47 (RFC 5646 langtag, no extlang, extensions or private use): language, Script,
# REGION or UN M.49 area, variants
_TAG = re.compile(
    r"^(?P<language>[a-z]{2,3})(?:-(?P<script>[A-Z][a-z]{3}))?(?:-(?P<region>[A-Z]{2}|\d{3}))?"
    r"(?P<variants>(?:-(?:[a-z0-9]{5,8}|\d[a-z0-9]{3}))*)$"
)
_NOT_LANGUAGES = frozenset({"und", "mis", "mul", "zxx"})
_AREA_ID = re.compile(r"^(area:.+|ne:[A-Z]{3})$")
_ADMIN1_ID = re.compile(r"^(iso:[A-Z]{2}-[A-Z0-9]{1,3}|ne:.+)$")
_DECISION = re.compile(r"^\d{4}$")
_VIEW = re.compile(r"^[A-Z]{2,3}$")
_ALPHA2 = re.compile(r"^[A-Z]{2}$")
# Countries whose official place names are the name in every language that has no form of its own
# (#33): Statistics Canada's and GeoNames' Montréal, Trois-Rivières and Toronto are the names in
# French and in English, though their sources state no language
ONE_NAME_COUNTRIES = frozenset({"CA"})
# languages whose tags must always say their script: their script decides the spelling everywhere
SCRIPT_REQUIRED = frozenset({"zh"})


def countries_required():
    """Every code world.json must cover: ISO 3166-1 alpha-2 and Natural Earth's Kosovo."""
    return frozenset(BY_ALPHA2) | EXTRA_COUNTRIES


def load(name, folder=None):
    """One file, datasets/languages/<name>.json."""
    path = Path(folder or datasets.path(FOLDER)) / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_countries(folder=None):
    """{alpha-2: doc} of every per-country file (every <alpha-3>.json beside world.json)."""
    folder = Path(folder or datasets.path(FOLDER))
    out = {}
    for path in sorted(folder.glob("*.json")):
        if path.stem in (WORLD, "schema"):
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc.setdefault("_file", path.name)
        out[doc.get("country", path.stem)] = doc
    return out


def digest(folder=None):
    """SHA-256 of the dataset's files (every *.json, by name), so a report can say which it read."""
    h = hashlib.sha256()
    for path in sorted(Path(folder or datasets.path(FOLDER)).glob("*.json")):
        h.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


# --- tags -----------------------------------------------------------------------------------------


def parse_tag(tag):
    """{"language", "script", "region", "variants"} of a canonical tag, or None."""
    m = _TAG.match(tag) if isinstance(tag, str) else None
    if m is None or m["language"] in _NOT_LANGUAGES:
        return None
    return {
        "language": m["language"],
        "script": m["script"],
        "region": m["region"],
        "variants": tuple(v for v in m["variants"].split("-") if v),
    }


def tag_problems(tag):
    """Why `tag` isn't a canonical BCP-47 tag the dataset may use, [] when it is."""
    if tag == LOCAL:
        return [f"{tag!r} is the resolver's token, not a tag"]
    if not isinstance(tag, str) or _TAG.match(tag) is None:
        lowered = tag.lower() if isinstance(tag, str) else ""
        hint = " (canonical case: language lowercase, Script titlecase, REGION uppercase)"
        return [f"{tag!r} is not a canonical BCP-47 tag" + (hint if _TAG.match(_recase(lowered)) else "")]
    parts = parse_tag(tag)
    if parts is None:
        return [f"{tag!r} names no language"]
    if parts["language"] in SCRIPT_REQUIRED and not parts["script"]:
        return [f"{tag!r} needs a script subtag ({parts['language']}-Hans, {parts['language']}-Hant)"]
    return []


def _recase(lowered):
    """A lowercased tag recased canonically (for the error hint only)."""
    parts = lowered.split("-")
    out = [parts[0]]
    for p in parts[1:]:
        out.append(p.title() if len(p) == 4 and p.isalpha() else p.upper() if len(p) == 2 else p)
    return "-".join(out)


def cldr_tag_problems(tags, likely):
    """Tags whose language or script Unicode CLDR doesn't know (likelySubtags.json: every language
    with data, and the scripts they are written in), with the reason; [] when all are known."""
    languages, scripts = set(), set()
    for key, value in likely.items():
        for tag in (key, value):
            parts = tag.split("-")
            languages.add(parts[0])
            scripts.update(p for p in parts[1:] if len(p) == 4 and p[0].isupper())
    out = []
    for tag in tags:
        parts = parse_tag(tag)
        if parts is None:
            continue
        if parts["language"] not in languages:
            out.append(f"{tag}: language {parts['language']!r} is not in CLDR's likelySubtags")
        if parts["script"] and parts["script"] not in scripts:
            out.append(f"{tag}: script {parts['script']!r} is not in CLDR's likelySubtags")
    return out


def fail(problems):
    if problems:
        raise ValueError("language policy problems (fix datasets/languages):\n  " + "\n  ".join(problems))


# --- the policy -----------------------------------------------------------------------------------


class Policy:
    """The local-use lists, looked up per place."""

    def __init__(self, world, countries=None):
        countries = countries or {}
        self.countries = {c: tuple(e["languages"]) for c, e in world["countries"].items()}
        self.subdivisions, self.country_of, self.alternates = {}, {}, {}
        for code, e in world["countries"].items():
            self.alternates[code] = e.get("alternates", {})
        for code, doc in countries.items():
            for sid, e in doc.get("subdivisions", {}).items():
                self.subdivisions[sid] = tuple(e["languages"])
                self.country_of[sid] = doc.get("country", code)
                self.alternates[sid] = e.get("alternates", {})
        self.subdivided = frozenset(self.country_of.values())  # countries with subdivision entries
        self.areas = dict(world.get("areas", {}))

    @classmethod
    def load(cls, folder=None):
        """The policy in datasets/languages (or `folder`)."""
        return cls(load(WORLD, folder), load_countries(folder))

    def languages(self, country, admin1=None, area=None, view=None):
        """The order of local use at a place: its area's (under `view`), else its admin-1's, else
        its country's; () when the dataset has none."""
        if area is not None and area in self.areas:
            entry = self.areas[area]
            if view is not None and view in entry.get("views", {}):
                return tuple(entry["views"][view])
            return tuple(entry["languages"])
        if admin1 is not None and admin1 in self.subdivisions:
            return self.subdivisions[admin1]
        return self.countries.get(country, ())

    def all_languages(self, country):
        """Every tag local anywhere in a country: its own list and its subdivisions'."""
        out = list(self.countries.get(country, ()))
        for sid, langs in self.subdivisions.items():
            if self.country_of[sid] == country:
                out += [t for t in langs if t not in out]
        return tuple(out)

    def is_local(self, tag, country, admin1=None, area=None, view=None):
        """A name tagged `tag` is in a local language of the place (matches(), against its list)."""
        return any(matches(tag, t) for t in self.languages(country, admin1, area, view))


def base_language(tag):
    """The language subtag of a tag ("zh-Hant-HK" -> "zh")."""
    return tag.split("-")[0].lower()


def matches(tag, local):
    """A name tagged `tag` is in the local language `local`: the same language, and no script or
    region of `tag` contradicts `local`'s ("zh-Hans" is not "zh-Hant-HK"; "en" is "en"; a bare "zh"
    name can't be told apart, so it matches either Chinese)."""
    a, b = parse_tag(tag), parse_tag(local)
    if a is None or b is None or a["language"] != b["language"]:
        return False
    return all(not a[k] or not b[k] or a[k] == b[k] for k in ("script", "region"))


# re-exported: check() and the seed are part of the module's documented use
from .check import check, world_pack_ids  # noqa: E402
from .cldr import cldr_files, read_cldr, seed  # noqa: E402

__all__ = ["check", "cldr_files", "read_cldr", "seed", "world_pack_ids"]
