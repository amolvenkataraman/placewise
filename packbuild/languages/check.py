"""Validation of the language policy dataset (see the package docstring): check() lists every
problem; world_pack_ids() reads the ids a built world pack gives check()."""

from placewise.constants.countries.countries import BY_ALPHA2

from . import (
    _ADMIN1_ID,
    _AREA_ID,
    _DECISION,
    _VIEW,
    AREA_KEYS,
    COUNTRY_KEYS,
    ENTRY_KEYS,
    SCHEMA,
    SOURCE_KEYS,
    WORLD_KEYS,
    countries_required,
    parse_tag,
    tag_problems,
)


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


def world_pack_ids(pack_dir):
    """{"admin1": {admin-1 id: country}, "areas": {area and non-ISO unit ids}, "views": {codes}} of
    a built world pack: the keywords of check()."""
    from placewise.constants.worldviews import AREA_NAMES
    from placewise.engine import Geocoder
    from placewise.model import Settings
    from placewise.packs import open_pack

    pack = open_pack(pack_dir)
    a = pack["admin1"]
    admin1 = dict(zip(a.column("id"), a.column("country"), strict=True))
    areas = {f"area:{AREA_NAMES.get(n, n)}" for n in pack["worldviews"].column("name")}
    areas |= {i for i in pack["countries"].column("id") if i.startswith("ne:")}
    views = {v.upper() for v in Geocoder(packs=[pack], settings=Settings()).admin.worldviews.available}
    return {"admin1": admin1, "areas": areas, "views": views}
