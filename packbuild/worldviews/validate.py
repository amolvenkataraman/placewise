"""The checks of the worldview dataset (see the package docstring): check() lists every problem."""

import re

from . import DE_FACTO, SCHEMA, repo_path
from .rules import (
    AREA_KEYS,
    DISPUTE_KEYS,
    EEZ_KEYS,
    EXCLUDED_KEYS,
    NAME_KEYS,
    NAME_KINDS,
    OVERRIDE_KEYS,
    POL_TYPES,
    RE_ADMIN1,
    RE_AREA,
    RE_NAME_ID,
    RE_OVERRIDE_ID,
    RE_RULE,
    RE_SLUG,
    RE_TAG,
    RE_UNIT,
    SUB_KEYS,
    TOP,
    UNIT_KEYS,
    VIEW_ONLY_KEYS,
    Ctx,
    against_ne,
    answer,
    check_sources,
    check_views,
    claimants,
)


def check(docs, register, packs=None, ne=None):
    """Every problem of the dataset `docs` (packbuild.worldviews.load()), as strings; [] when valid.

    `register`: a Register (decision ids, view codes, pins). `packs`: a PackIds of the built world
    (and world-water) packs, or None to skip the pack checks. `ne`: a ne_names.NaturalEarth, to
    check every `ne_name` against Natural Earth's name fields, or None to skip that."""
    subs_doc = docs.get("subdivisions", {})
    view_only = subs_doc.get("view_only", {}) if isinstance(subs_doc, dict) else {}
    ctx = Ctx(register, packs, set(view_only))
    for key, doc in docs.items():
        name = repo_path(key)
        if not isinstance(doc, dict):
            ctx.add(name, "must be a JSON object")
            continue
        if unknown := set(doc) - TOP[key]:
            ctx.add(name, f"unknown keys {', '.join(sorted(unknown))}")
        if doc.get("schema") != SCHEMA:
            ctx.add(name, f"schema must be {SCHEMA}")
        check_sources(ctx, name, doc.get("sources"))
    if ctx.problems:
        return ctx.problems
    _check_areas(ctx, docs["areas"])
    _check_units(ctx, docs["units"])
    _check_subdivisions(ctx, docs["subdivisions"], docs["areas"]["areas"])
    _check_names(ctx, docs["names"], docs["areas"]["areas"], docs["overrides"])
    _check_maritime(ctx, docs["maritime"], docs["areas"]["areas"])
    _check_overrides(ctx, docs["overrides"])
    if ne is not None:
        from .ne_names import label_problems

        ctx.problems += label_problems(docs, ne)
    return ctx.problems


def _check_areas(ctx, doc):
    areas = doc["areas"]
    for aid, e in areas.items():
        w = f"areas.json {aid}"
        if not RE_AREA.match(aid):
            ctx.add(w, "area ids are ne:<NE_ID>")
        if not ctx.keys(w, e, AREA_KEYS, ("ne_name", "holder", "views", "claimants", "decision", "sources")):
            continue
        ctx.country(w, e.get("holder"))
        if "admin1" in e:
            ctx.admin1(w, e["admin1"])
        check_views(ctx, w, e.get("views"), "areas")
        claimants(ctx, w, e)
        ctx.decision(w, e.get("decision"), "areas")
        ctx.sources(w, e.get("sources"), doc["sources"])
        if ctx.packs is not None:
            row = ctx.packs.areas.get(aid)
            if row is None:
                ctx.add(w, "not an area of the world pack's worldviews layer")
            else:
                against_ne(ctx, w, e, row)
    if ctx.packs is not None:
        for aid in sorted(set(ctx.packs.areas) - set(areas)):
            ctx.add(
                "areas.json", f"no entry for the world pack's area {aid} ({ctx.packs.areas[aid]['name']})"
            )


def _check_units(ctx, doc):
    for uid, e in doc["units"].items():
        w = f"units.json {uid}"
        if not RE_UNIT.match(uid):
            ctx.add(w, "unit ids are iso:XX or ne:XXX")
        if not ctx.keys(w, e, UNIT_KEYS, ("ne_name", "holder", "views", "decision", "sources")):
            continue
        ctx.country(w, e.get("holder"))
        if "admin1" in e:
            ctx.admin1(w, e["admin1"])
        check_views(ctx, w, e.get("views"), "units")
        ctx.decision(w, e.get("decision"), "units")
        ctx.sources(w, e.get("sources"), doc["sources"])
        if ctx.packs is not None:
            row = ctx.packs.countries.get(uid)
            if row is None:
                ctx.add(w, "not a unit of the world pack's countries layer")
            else:
                against_ne(ctx, w, e, row)


def _check_subdivisions(ctx, doc, areas):
    for sid, e in doc["subdivisions"].items():
        w = f"subdivisions.json {sid}"
        if not RE_ADMIN1.match(sid):
            ctx.add(w, "not an admin-1 id")
        if not ctx.keys(w, e, SUB_KEYS, ("ne_country", "holder", "views", "decision", "sources")):
            continue
        ctx.country(w, e.get("holder"))
        check_views(ctx, w, e.get("views"), "subdivisions")
        ctx.decision(w, e.get("decision"), "subdivisions")
        ctx.sources(w, e.get("sources"), doc["sources"])
        if "claimants" in e:
            claimants(ctx, w, e)
        if ctx.packs is not None:
            if sid not in ctx.packs.admin1:
                ctx.add(w, "not an admin-1 id of the world pack")
            elif ctx.packs.admin1[sid] != e.get("ne_country"):
                pack_country = ctx.packs.admin1[sid] or "none"
                ctx.add(w, f"ne_country {e.get('ne_country')} but the world pack gives {pack_country}")
        area_id = e.get("area")
        if area_id is not None:
            area = areas.get(area_id)
            if area is None:
                ctx.add(w, f"area {area_id} has no entry in areas.json")
                continue
            for view in sorted({DE_FACTO} | set(area["views"]) | set(e["views"])):
                mine = e.get("holder") if view == DE_FACTO else answer(e, view)
                theirs = area.get("holder") if view == DE_FACTO else answer(area, view)
                if mine != theirs:
                    ctx.add(f"{w} views {view}", f"gives {mine}, its area {area_id} gives {theirs}")
    for vid, e in doc["view_only"].items():
        w = f"subdivisions.json view_only {vid}"
        if not re.match(r"^iso:[A-Z]{2}-[A-Z0-9]{1,3}$", vid):
            ctx.add(w, "view-only ids are ISO 3166-2 (iso:XX-YY)")
        if not ctx.keys(w, e, VIEW_ONLY_KEYS, ("name", "country", "decision", "sources")):
            continue
        ctx.country(w, e.get("country"), nullable=False)
        if isinstance(e.get("country"), str) and not vid.startswith(f"iso:{e['country']}-"):
            ctx.add(w, f"not a subdivision code of {e['country']}")
        ctx.decision(w, e.get("decision"), "subdivisions")
        ctx.sources(w, e.get("sources"), doc["sources"])
        if ctx.packs is not None and vid in ctx.packs.admin1:
            ctx.add(w, "the world pack has this admin-1: it is no view-only unit")


def _label_overrides(overrides):
    return {
        (o.get("id"), o.get("lang")): o.get("name")
        for o in overrides.get("overrides", [])
        if isinstance(o, dict)
    }


def _known_id(ctx, place_id, areas):
    """Whether a place id is one the packs carry (None when the packs aren't checked)."""
    if ctx.packs is None:
        return None
    if place_id in ctx.view_only:
        return True
    if place_id.startswith(("wikidata:", "hydrolakes:")):
        return None if ctx.packs.water is None else place_id in ctx.packs.water
    if place_id in areas or place_id in ctx.packs.areas:
        return place_id in ctx.packs.areas
    if any(place_id in ids for ids in (ctx.packs.countries, ctx.packs.admin1, ctx.packs.cities)):
        return True
    # Natural Earth's marine features (the ocean halves, `ne:1159115079`) are world-water's
    return None if ctx.packs.water is None else place_id in ctx.packs.water


def _check_names(ctx, doc, areas, overrides):
    labels = _label_overrides(overrides)
    for nid, e in doc["names"].items():
        w = f"names.json {nid}"
        if not RE_NAME_ID.match(nid):
            ctx.add(w, "not a pack id")
        if not ctx.keys(w, e, NAME_KEYS, ("kind", "default", "views", "decision", "sources")):
            continue
        if e.get("kind") not in NAME_KINDS:
            ctx.add(w, f"kind must be one of {', '.join(sorted(NAME_KINDS))}")
        if not isinstance(e.get("views"), dict):
            ctx.add(w, "views must be an object")
        else:
            for code, name in e["views"].items():
                ctx.view(f"{w} views {code}", code)
                if not isinstance(name, str) or not name.strip():
                    ctx.add(f"{w} views {code}", "a name is needed")
                elif name == e.get("default"):
                    ctx.add(f"{w} views {code}", "the same as the default (leave the view out)")
        _check_languages(ctx, w, e)
        label = labels.get((nid, "en"))
        if label is not None and label != e.get("default"):
            ctx.add(w, f"default {e.get('default')!r} but overrides.json gives {label!r}")
        if e.get("kind") == "area" and nid not in areas:
            ctx.add(w, "an area with no entry in areas.json")
        ctx.decision(w, e.get("decision"), "names")
        ctx.sources(w, e.get("sources"), doc["sources"])
        if _known_id(ctx, nid, areas) is False:
            ctx.add(w, "not an id of the packs")


def _check_languages(ctx, w, e):
    """`languages`: per view (one with an English name in `views`), names by canonical BCP-47 tag."""
    langs = e.get("languages", {})
    if not isinstance(langs, dict):
        ctx.add(w, "languages must be an object")
        return
    views = e.get("views") if isinstance(e.get("views"), dict) else {}
    for code, names in langs.items():
        where = f"{w} languages {code}"
        ctx.view(where, code)
        if code not in views:
            ctx.add(where, "a view with names in other languages needs its English name in views")
        if not isinstance(names, dict) or not names:
            ctx.add(where, "must be an object of tag: name")
            continue
        for tag, name in names.items():
            if not RE_TAG.match(tag):
                ctx.add(f"{where} {tag}", "not a BCP-47 tag in canonical case (zh-Hant, sr-Cyrl, pt)")
            elif tag == "en" or tag.startswith("en-"):
                ctx.add(f"{where} {tag}", "English goes in views")
            if not isinstance(name, str) or not name.strip():
                ctx.add(f"{where} {tag}", "a name is needed")


def _check_maritime(ctx, doc, areas):
    for slug, e in doc["disputes"].items():
        w = f"maritime.json {slug}"
        if not RE_SLUG.match(slug):
            ctx.add(w, "dispute keys are lowercase slugs")
        if not ctx.keys(
            w,
            e,
            DISPUTE_KEYS,
            ("name", "areas", "holder", "claimants", "views", "eez", "decision", "sources"),
        ):
            continue
        ctx.country(w, e.get("holder"))
        views = e.get("views") if isinstance(e.get("views"), dict) else {}
        for code, country in views.items():
            ctx.view(f"{w} views {code}", code)
            ctx.country(f"{w} views {code}", country)
        as_entry = {
            "holder": e.get("holder"),
            "views": {v: {"country": c} for v, c in views.items()},
            "claimants": e.get("claimants"),
        }
        claimants(ctx, w, as_entry)
        ctx.decision(w, e.get("decision"), "maritime")
        ctx.sources(w, e.get("sources"), doc["sources"])
        for aid in e.get("areas", []):
            area = areas.get(aid)
            if area is None:
                ctx.add(w, f"area {aid} has no entry in areas.json")
                continue
            for view in sorted({DE_FACTO} | set(area["views"]) | set(views)):
                mine = e.get("holder") if view == DE_FACTO else answer(as_entry, view)
                theirs = area.get("holder") if view == DE_FACTO else answer(area, view)
                if mine != theirs:
                    ctx.add(f"{w} views {view}", f"gives {mine}, its area {aid} gives {theirs}")
        seen = set()
        for z in e.get("eez", []):
            zw = f"{w} eez {z.get('mrgid') if isinstance(z, dict) else z}"
            if not ctx.keys(zw, z, EEZ_KEYS, tuple(EEZ_KEYS)):
                continue
            if not isinstance(z["mrgid"], int) or z["mrgid"] < 1 or z["mrgid"] in seen:
                ctx.add(zw, "mrgid must be a positive integer, once per dispute")
            seen.add(z["mrgid"])
            if z["pol_type"] not in POL_TYPES:
                ctx.add(zw, f"pol_type must be one of {', '.join(sorted(POL_TYPES))}")
            for s in z.get("sovereigns", []):
                ctx.country(f"{zw} sovereigns", s, nullable=False, answer=False)
            ctx.decision(zw, z["decision"], "maritime")


def _check_overrides(ctx, doc):
    seen = set()
    for i, o in enumerate(doc["overrides"]):
        w = f"overrides.json overrides[{i}]"
        if not ctx.keys(w, o, OVERRIDE_KEYS, tuple(OVERRIDE_KEYS)):
            continue
        w = f"overrides.json {o['id']} {o['lang']}"
        if (o["id"], o["lang"]) in seen:
            ctx.add(w, "overridden twice")
        seen.add((o["id"], o["lang"]))
        if not RE_OVERRIDE_ID.match(str(o["id"])):
            ctx.add(w, "not a pack id")
        if not RE_RULE.match(str(o["rule"])):
            ctx.add(w, "rule must name a rule of decision 0001 (2a, 2b, 2c, 4, 6 ...)")
        if o["name"] == o["replaces"]:
            ctx.add(w, "the override is the name it replaces")
        if o["source"] not in doc["sources"]:
            ctx.add(w, f"unknown source {o['source']!r}")
        ctx.decision(w, o["decision"], "overrides")
        if _known_id(ctx, o["id"], {}) is False:
            ctx.add(w, "not an id of the packs")
    for i, x in enumerate(doc["excluded_aliases"]):
        w = f"overrides.json excluded_aliases[{i}]"
        if not ctx.keys(
            w, x, EXCLUDED_KEYS, ("id", "lang", "name", "source", "action", "decision", "reason")
        ):
            continue
        if x["action"] not in ("exclude", "replace"):
            ctx.add(w, "action must be exclude or replace")
        if (x["action"] == "replace") != ("replacement" in x):
            ctx.add(w, "a replacement is given exactly when the action is replace")
        if x["source"] not in doc["sources"]:
            ctx.add(w, f"unknown source {x['source']!r}")
        ctx.decision(w, x["decision"], "overrides")
        if _known_id(ctx, x["id"], {}) is False:
            ctx.add(w, f"{x['id']} is not an id of the packs")
