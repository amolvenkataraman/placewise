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
"""

import argparse
import json
import re
import sys
from pathlib import Path

from placewise.constants.countries.countries import BY_ALPHA2

from . import datasets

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


# --- checks ---------------------------------------------------------------------------------------


def check(world, countries=None, admin1=None, areas=None, views=None, required=None):
    """Every problem of the dataset, as strings; [] when valid.

    `countries`: {alpha-2: per-country doc}. With a built world pack (world_pack_ids), `admin1`
    ({admin-1 id: its country's alpha-2, the `country` column}) checks subdivision ids, `areas` (its
    disputed-area and non-ISO unit ids, `area:<name>` and `ne:XXX`) checks that each has an entry and
    no entry is stale, and `views` (its view codes) checks areas' `views`; None skips each.
    `required`: the country codes that need an entry (default: countries_required()).
    """
    countries = countries or {}
    problems = []
    if unknown := set(world) - WORLD_KEYS:
        problems.append(f"world.json: unknown keys {', '.join(sorted(unknown))}")
    if world.get("schema") != SCHEMA:
        problems.append(f"world.json: schema must be {SCHEMA}")
    tags = world.get("tags", {})
    for tag, name in tags.items():
        problems += [f"world.json tags: {p}" for p in tag_problems(tag)]
        if not isinstance(name, str) or not name.strip():
            problems.append(f"world.json tags: {tag} needs its English name")
    sources = world.get("sources", {})
    problems += _check_sources("world.json", sources)

    entries = world.get("countries", {})
    required = frozenset(countries_required() if required is None else required)
    for code in sorted(required - set(entries)):
        problems.append(f"world.json: no entry for country {code}")
    used = set()
    for code, entry in entries.items():
        where = f"world.json countries {code}"
        if code not in required:
            problems.append(f"{where}: not an ISO 3166-1 alpha-2 code")
        problems += _check_entry(where, entry, ENTRY_KEYS, sources, tags, used)

    world_areas = world.get("areas", {})
    holders = required | {a for a in world_areas if a.startswith("ne:")}
    for aid, entry in world_areas.items():
        problems += _check_area(aid, entry, sources, tags, used, holders, views)
    if areas is not None:
        missing, stale = sorted(set(areas) - set(world_areas)), sorted(set(world_areas) - set(areas))
        problems += [f"world.json: no entry for area {a}" for a in missing]
        problems += [f"world.json areas {a}: not in the world pack" for a in stale]

    for code, doc in sorted(countries.items()):
        problems += _check_country(code, doc, entries, sources, tags, used, admin1)

    for tag in sorted(set(tags) - used):
        problems.append(f"world.json tags: {tag} is declared but no entry uses it")
    return problems


def _check_area(aid, entry, sources, tags, used, holders, views):
    where = f"world.json areas {aid}"
    problems = []
    if not _AREA_ID.match(aid):
        problems.append(f"{where}: area ids are area:<Natural Earth name> or ne:<ADM0_A3>")
    problems += _check_entry(where, entry, AREA_KEYS, sources, tags, used)
    if not isinstance(entry, dict):
        return problems
    if "holder" not in entry:
        problems.append(f"{where}: needs a holder (null for no country)")
    holder = entry.get("holder")
    if holder is not None and holder not in holders:
        problems.append(f"{where}: holder {holder!r} is neither a country code nor an ne: unit with an entry")
    for view, langs in (entry.get("views") or {}).items():
        if not _VIEW.match(view) or (views is not None and view not in views):
            problems.append(f"{where}: view {view!r} is not a view of the world pack")
        problems += _check_languages(f"{where} views {view}", langs, tags, used)
    return problems


def _check_country(code, doc, entries, world_sources, tags, used, admin1):
    name = doc.get("_file", f"{code}.json")
    problems = []
    if unknown := set(doc) - COUNTRY_KEYS - {"_file"}:
        problems.append(f"{name}: unknown keys {', '.join(sorted(unknown))}")
    if doc.get("schema") != SCHEMA:
        problems.append(f"{name}: schema must be {SCHEMA}")
    country = BY_ALPHA2.get(code)
    if code not in entries:
        problems.append(f"{name}: country {code!r} has no world.json entry")
    expected = f"{country.alpha3.lower()}.json" if country else None
    if expected and name != expected:
        problems.append(f"{name}: the file of {code} is {expected}")
    own = doc.get("sources", {})
    problems += _check_sources(name, own)
    if clash := set(own) & set(world_sources):
        problems.append(f"{name}: sources {', '.join(sorted(clash))} are already world.json's")
    sources = {**world_sources, **own}
    subs = doc.get("subdivisions", {})
    if not subs:
        problems.append(f"{name}: no subdivisions")
    for sid, entry in subs.items():
        where = f"{name} {sid}"
        if not _ADMIN1_ID.match(sid):
            problems.append(f"{where}: not a world pack admin-1 id (iso:XX-YY or ne:...)")
        elif admin1 is not None and sid not in admin1:
            problems.append(f"{where}: not an admin-1 id of the world pack")
        elif admin1 is not None and admin1[sid] != code:
            problems.append(f"{where}: the world pack puts it in {admin1[sid] or 'no country'}, not {code}")
        elif admin1 is None and sid.startswith("iso:") and not sid.startswith(f"iso:{code}-"):
            problems.append(f"{where}: not a subdivision of {code}")
        problems += _check_entry(where, entry, ENTRY_KEYS, sources, tags, used)
    return problems


def _check_entry(where, entry, keys, sources, tags, used):
    if not isinstance(entry, dict):
        return [f"{where}: an entry is an object with languages and sources"]
    problems = []
    if unknown := set(entry) - keys:
        problems.append(f"{where}: unknown keys {', '.join(sorted(unknown))}")
    langs = entry.get("languages")
    problems += _check_languages(where, langs, tags, used)
    named = entry.get("sources")
    if not isinstance(named, list) or not named:
        problems.append(f"{where}: needs at least one source")
    else:
        problems += [f"{where}: unknown source {s!r}" for s in named if s not in sources]
        if len(set(named)) != len(named):
            problems.append(f"{where}: a source listed twice")
    decision = entry.get("decision")
    if decision is not None and not (isinstance(decision, str) and _DECISION.match(decision)):
        problems.append(f"{where}: decision must be a four-digit register id")
    notes = entry.get("notes")
    if notes is not None and (not isinstance(notes, str) or not notes.strip()):
        problems.append(f"{where}: notes must be text")
    alternates = entry.get("alternates")
    if alternates is not None:
        if not isinstance(alternates, dict) or not alternates:
            problems.append(f"{where}: alternates must map a local tag to other tags")
        else:
            for local, others in alternates.items():
                if not isinstance(langs, list) or local not in langs:
                    problems.append(f"{where}: alternates for {local!r}, which is not in languages")
                    continue
                problems += _check_languages(f"{where} alternates {local}", others, tags, used)
                for other in others if isinstance(others, list) else ():
                    if other in langs:
                        problems.append(f"{where}: alternate {other} is already in languages")
                    if (parse_tag(other) or {}).get("language") != (parse_tag(local) or {}).get("language"):
                        problems.append(f"{where}: alternate {other} is not a form of {local}")
    if isinstance(langs, list):
        problems += _check_scripts(where, [*langs, *(t for v in (alternates or {}).values() for t in v)])
    return problems


def _check_languages(where, langs, tags, used):
    if not isinstance(langs, list) or not langs:
        return [f"{where}: languages must be a non-empty list"]
    problems = []
    if len(set(langs)) != len(langs):
        problems.append(f"{where}: a language listed twice")
    for tag in langs:
        if tag not in tags:
            bad = tag_problems(tag)
            problems.append(f"{where}: {bad[0]}" if bad else f"{where}: {tag} is not in world.json's tags")
        used.add(tag)
    return problems


def _check_scripts(where, tags):
    """Tags of one language in one entry must say what tells them apart (script or region)."""
    by_language = {}
    for tag in tags:
        parts = parse_tag(tag)
        if parts:
            by_language.setdefault(parts["language"], []).append(parts)
    problems = []
    for language, forms in by_language.items():
        if len(forms) > 1 and any(not f["script"] and not f["region"] and not f["variants"] for f in forms):
            problems.append(f"{where}: {language} appears in several forms, each needs its script or region")
    return problems


def _check_sources(where, sources):
    problems = []
    if not isinstance(sources, dict):
        return [f"{where}: sources must be an object"]
    for sid, source in sources.items():
        if not isinstance(source, dict) or not source.get("title"):
            problems.append(f"{where} sources {sid}: needs a title")
            continue
        if unknown := set(source) - SOURCE_KEYS:
            problems.append(f"{where} sources {sid}: unknown keys {', '.join(sorted(unknown))}")
        if not source.get("url") and not source.get("archived"):
            problems.append(f"{where} sources {sid}: needs a url or an archived path")
    return problems


def fail(problems):
    if problems:
        raise ValueError("language policy problems (fix datasets/languages):\n  " + "\n  ".join(problems))


# --- the policy -----------------------------------------------------------------------------------


class Policy:
    """The local-use lists, looked up per place."""

    def __init__(self, world, countries=None):
        self.countries = {c: tuple(e["languages"]) for c, e in world["countries"].items()}
        self.subdivisions = {
            sid: tuple(e["languages"])
            for doc in (countries or {}).values()
            for sid, e in doc.get("subdivisions", {}).items()
        }
        self.areas = {aid: e for aid, e in world.get("areas", {}).items()}
        self.alternates = {}
        for code, e in world["countries"].items():
            self.alternates[code] = e.get("alternates", {})
        for doc in (countries or {}).values():
            for sid, e in doc.get("subdivisions", {}).items():
                self.alternates[sid] = e.get("alternates", {})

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
        prefix = f"iso:{country}-"
        out = list(self.countries.get(country, ()))
        for sid, langs in self.subdivisions.items():
            if sid.startswith(prefix):
                out += [t for t in langs if t not in out]
        return tuple(out)


def base_language(tag):
    """The language subtag of a tag ("zh-Hant-HK" -> "zh")."""
    return tag.split("-")[0].lower()


# --- the CLDR seed --------------------------------------------------------------------------------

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
    from .fetch import DEFAULT_CACHE, fetch
    from .sources import url

    cache = Path(cache_dir or DEFAULT_CACHE) / "cldr"
    return (
        fetch(url("cldr", "territory_info"), cache, source="cldr"),
        fetch(url("cldr", "likely_subtags"), cache, source="cldr"),
    )


# --- command line ---------------------------------------------------------------------------------


def world_pack_ids(pack_dir):
    """{"admin1": {admin-1 id: country}, "areas": {area and non-ISO unit ids}, "views": {codes}} of
    a built world pack: the keywords of check()."""
    from placewise.constants.worldviews import AREA_NAMES
    from placewise.engine import Geocoder
    from placewise.packs import open_pack

    pack = open_pack(pack_dir)
    a = pack["admin1"]
    admin1 = dict(zip(a.column("id"), a.column("country"), strict=True))
    areas = {f"area:{AREA_NAMES.get(n, n)}" for n in pack["worldviews"].column("name")}
    areas |= {i for i in pack["countries"].column("id") if i.startswith("ne:")}
    views = {v.upper() for v in Geocoder(packs=[pack]).admin.worldviews.available}
    return {"admin1": admin1, "areas": areas, "views": views}


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.languages", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="validate datasets/languages")
    c.add_argument("--world-pack", type=Path, help="a built world pack: check admin-1 and area ids")
    c.add_argument("--cldr", action="store_true", help="also check every tag against CLDR (locked copy)")
    s = sub.add_parser("seed", help="print CLDR's seed order beside the curated one")
    s.add_argument("--all", action="store_true", help="every country, not only those that differ")
    args = parser.parse_args(argv)

    world, countries = load(WORLD), load_countries()
    if args.command == "check":
        ids = world_pack_ids(args.world_pack) if args.world_pack else {}
        problems = check(world, countries, **ids)
        if args.cldr:
            _, likely = read_cldr(*cldr_files())
            problems += cldr_tag_problems(sorted(world["tags"]), likely)
        for p in problems:
            print(p)
        n = sum(len(d.get("subdivisions", {})) for d in countries.values())
        print(
            f"{len(world['countries'])} countries, {n} subdivisions in {len(countries)} files, "
            f"{len(world.get('areas', {}))} areas, {len(world['tags'])} tags: "
            + (f"{len(problems)} problems" if problems else "valid")
        )
        return 1 if problems else 0
    ti, likely = read_cldr(*cldr_files())
    seeded = seed(ti, likely)
    for code, entry in sorted(world["countries"].items()):
        curated, cldr = entry["languages"], seeded.get(code, [])
        if args.all or curated != cldr:
            mark = "=" if curated == cldr else "≠"
            print(f"{code} {mark} curated {' '.join(curated):<28} CLDR {' '.join(cldr) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
