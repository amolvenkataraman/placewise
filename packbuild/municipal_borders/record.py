"""A country's record: `packbuild/municipal_records/<ISO3>.json`, everything the build needs to know
to turn official borders into that country's towns (packbuild/docs/municipal.md has the format
with an example). `load` reads one and refuses a bad one; `problems` lists what is wrong with it.
"""

import json
import re
from pathlib import Path

from placewise.constants import licences
from placewise.constants.countries.countries import BY_ALPHA3

from ..admin2 import candidates

FOLDER = Path(__file__).resolve().parent.parent / "municipal_records"
SCHEMA = 1
DRAFT, CHECKED, REFUSED, DECISION = "draft", "checked", "refused", "needs-decision"
STATUSES = (DRAFT, CHECKED, REFUSED, DECISION)
BUILDABLE = (DRAFT, CHECKED)
PACK = "pack"  # format of a layer a published pack already has: its rows are flagged, not copied
FORMATS = ("geoparquet", "geojson", "topojson", "flatgeobuf", "geopackage", "sqlite", "shapefile", "filegdb",
           PACK)  # fmt: skip
LAYERS = ("admin1", "admin2", "admin3", "admin4")
AS_CITY, AS_TOWN = "city", "town"

# upstreams whose terms refuse a file whatever its label says (placewise-data
# research/admin2-sources.md): GADM and UN SALB (non-commercial), OpenStreetMap (share-alike).
# COD-AB files of such an origin are refused by country too (candidates.COD_REFUSED), and others are
# held (candidates.COD_HELD): neither can be built from
REFUSED_UPSTREAM = re.compile(rf"{candidates.REFUSED_NAMES}|Overture divisions", re.I)
COD_AB = "ocha-cod-ab"

_KEYS = {
    "record": {"schema", "iso3", "status", "reasons", "source", "layers", "town", "filter", "clean",
               "links", "rollups", "known_limits"},
    "source": {"id", "licence", "upstream", "date", "note"},
    "layer": {"url", "sha256", "size", "format", "layer", "id", "names", "type", "pack", "source",
              "member", "encoding", "join", "merged", "pages"},
    "id": {"column", "prefix"},
    "name": {"column", "tag", "unless", "matches"},
    "type": {"column", "value"},
    "filter": {"drop", "not_municipal", "one_town"},
    "one_town": {"why"},
    "rule": {"column", "equals", "in", "matches", "why"},
    "clean": {"strip_prefix", "strip_suffix", "replace", "title_case", "accents_from_geonames",
              "show_tag", "show_tags", "spelling", "stem", "ignore",
              "unlink_misnamed", "town_names", "names", "english"},
    "rollup": {"city", "where", "by", "name", "matches", "as", "why", "optional", "unit",
               "unlinked", "except"},
}  # fmt: skip
_REQUIRED = {
    "record": {"schema", "iso3", "status", "reasons", "source", "layers", "town", "known_limits"},
    "source": {"id", "licence", "upstream", "date"},
    "id": {"column"},
    "name": {"column", "tag"},
    "rule": {"column", "why"},
}
_TAG = re.compile(r"und|[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")
_GEONAMES = re.compile(r"geonames:\d+")
_SHA = re.compile(r"[0-9a-f]{64}")


class RecordError(ValueError):
    pass


def path(iso3, folder=FOLDER):
    return Path(folder) / f"{iso3}.json"


def load(iso3, folder=FOLDER):
    """The record of a country, checked (RecordError lists every problem)."""
    doc = json.loads(path(iso3, folder).read_text(encoding="utf-8"))
    if found := problems(doc, iso3):
        raise RecordError(f"{iso3}: " + "; ".join(found))
    return doc


def save(doc, folder=FOLDER):
    target = path(doc["iso3"], folder)
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def all_records(folder=FOLDER):
    return [load(p.stem, folder) for p in sorted(Path(folder).glob("*.json"))]


def problems(doc, iso3=None):
    """What is wrong with a record, as a list of sentences; empty when it is fine."""
    out = []
    if not isinstance(doc, dict):
        return ["a record is a JSON object"]
    _keys(out, doc, "record", "record")
    if out:
        return out
    if doc["schema"] != SCHEMA:
        out.append(f"schema is {doc['schema']!r}, expected {SCHEMA}")
    if doc["iso3"] not in BY_ALPHA3:
        out.append(f"iso3 {doc['iso3']!r} is not an ISO 3166-1 alpha-3 code")
    if iso3 is not None and doc["iso3"] != iso3:
        out.append(f"iso3 is {doc['iso3']}, but the file is {iso3}.json")
    if doc["status"] not in STATUSES:
        out.append(f"status {doc['status']!r} is not one of {', '.join(STATUSES)}")
    if not doc["reasons"] or not all(isinstance(r, str) and r.strip() for r in doc["reasons"]):
        out.append("reasons must say in words why the record has this status and level")
    _source(out, doc["source"], doc["status"], "source", doc["iso3"])
    _layers(out, doc)
    _rules(out, doc)
    return out


def _keys(out, value, kind, where):
    if not isinstance(value, dict):
        out.append(f"{where} must be an object")
        return False
    if unknown := sorted(set(value) - _KEYS[kind]):
        out.append(f"{where}: unknown {', '.join(unknown)}")
    if missing := sorted(_REQUIRED.get(kind, set()) - set(value)):
        out.append(f"{where}: missing {', '.join(missing)}")
        return False
    return True


def _source(out, source, status, where, iso3):
    if not _keys(out, source, "source", where):
        return
    for key in ("id", "licence", "upstream", "date"):
        if not isinstance(source[key], str) or (status in BUILDABLE and not source[key].strip()):
            out.append(f"{where}.{key} must be text")
            return
    if status not in BUILDABLE:
        return
    known = licences.LICENCES.get(source["licence"])
    if known is None:
        out.append(f"{where}.licence {source['licence']!r} has no analysis (constants/licences.py)")
    elif known.family not in (licences.PUBLIC_DOMAIN, licences.ATTRIBUTION):
        out.append(f"{where}.licence {source['licence']} is {known.family}: not for default packs")
    if source["id"] in licences.DENIED_SOURCES:
        out.append(f"{where}.id {source['id']} is a denied source")
    if hit := REFUSED_UPSTREAM.search(source["upstream"]):
        out.append(f"{where}.upstream names {hit.group()}: its terms refuse the file whatever its label")
    elif source["id"] == COD_AB and (origin := candidates.COD_REFUSED.get(iso3)):
        out.append(f"{where}: HDX says COD-AB's {iso3} comes from {origin}: its terms refuse the file")
    elif source["id"] == COD_AB and (why := candidates.COD_HELD.get(iso3)):
        out.append(f"{where}: COD-AB's {iso3} is held for the maintainer: {why}")


def _layers(out, doc):
    layers, town = doc["layers"], doc["town"]
    if not isinstance(layers, dict) or (set(layers) - set(LAYERS)):
        out.append(f"layers must be an object with keys among {', '.join(LAYERS)}")
        return
    if doc["status"] in BUILDABLE and town not in layers:
        out.append(f"town is {town!r}, which is not one of the record's layers")
    if town and town not in LAYERS:
        out.append(f"town must be one of {', '.join(LAYERS)}, or empty")
    for name, layer in layers.items():
        where = f"layers.{name}"
        if not _keys(out, layer, "layer", where):
            continue
        if layer.get("format") not in FORMATS:
            out.append(f"{where}.format {layer.get('format')!r} is not one of {', '.join(FORMATS)}")
            continue
        if "source" in layer:  # another publisher's file than the record's
            _source(out, layer["source"], doc["status"], f"{where}.source", doc["iso3"])
        if layer["format"] == PACK:
            if not layer.get("pack"):
                out.append(f"{where}: a layer of a published pack names it (pack)")
            continue
        if "member" in layer and layer["format"] not in ("geopackage", "sqlite", "shapefile"):
            out.append(f"{where}.member: only a geopackage, sqlite or shapefile is read in an archive")
        if "pages" in layer and layer["format"] != "geojson":
            out.append(f"{where}.pages: only geojson is read in pages")
        if not all(str(u).startswith("https://") for u in (layer.get("url", ""), *layer.get("pages", ()))):
            out.append(f"{where}.url must be an https URL")
        if not _SHA.fullmatch(str(layer.get("sha256", ""))) or not isinstance(layer.get("size"), int):
            out.append(f"{where}: sha256 (64 hex digits) and size (bytes) say which file was checked")
        if _keys(out, layer.get("id"), "id", f"{where}.id") and not layer["id"]["column"]:
            out.append(f"{where}.id.column is empty")
        if not isinstance(layer.get("member", "-"), str) or layer.get("join", True) is not True:
            out.append(f"{where}: member is the path of a file in the archive, join is true or absent")
        if "member" in layer and not str(layer.get("url", "")).endswith((".zip", ".7z")):
            out.append(f"{where}: a member is read of a .zip or .7z")
        merged = layer.get("merged", {})
        if not isinstance(merged, dict) or set(merged) & set(merged.values()):
            out.append(f"{where}.merged: {{unit's id: the id of the unit it is now a part of}}")
        names = layer.get("names")
        if not isinstance(names, list) or not names:
            out.append(f"{where}.names must list at least one name column")
            continue
        for n in names:
            if _keys(out, n, "name", f"{where}.names") and not _TAG.fullmatch(n["tag"]):
                out.append(f"{where}.names: {n['tag']!r} is not a BCP-47 tag (und: not known)")
            elif "matches" in n and _pattern(out, n["matches"], f"{where}.names.matches"):
                pass
            elif set(n.get("unless", ())) - {o.get("column") for o in names}:
                out.append(f"{where}.names: unless lists columns that are names of this layer")
        if "type" in layer:
            _keys(out, layer["type"], "type", f"{where}.type")


def _rules(out, doc):
    rules = doc.get("filter", {})
    if _keys(out, rules, "filter", "filter"):
        one = rules.get("one_town", {"why": "not used"})
        if _keys(out, one, "one_town", "filter.one_town") and not one.get("why"):
            out.append("filter.one_town: why is missing")
        for kind, found in ((k, v) for k, v in rules.items() if k != "one_town"):
            for rule in found:
                _rule(out, rule, f"filter.{kind}")
    clean = doc.get("clean", {})
    if _keys(out, clean, "clean", "clean"):
        for pattern, _ in clean.get("replace", []):
            _pattern(out, pattern, "clean.replace")
        for rule in clean.get("show_tags", []):
            if not isinstance(rule, dict) or not _TAG.fullmatch(str(rule.get("tag"))):
                out.append("clean.show_tags: a rule with the BCP-47 tag it shows")
                continue
            _rule(out, {k: v for k, v in rule.items() if k != "tag"}, "clean.show_tags")
    for unit, target in doc.get("links", {}).items():
        if target and not _GEONAMES.fullmatch(target):
            out.append(f'links.{unit}: {target!r} is not "geonames:<id>", or "" for no town')
    for k, r in enumerate(doc.get("rollups", [])):
        where = f"rollups[{k}]"
        if not _keys(out, r, "rollup", where):
            continue
        if r.get("as", AS_CITY) not in (AS_CITY, AS_TOWN):
            out.append(f"{where}.as must be {AS_CITY} or {AS_TOWN}")
        if "unit" in r:
            if not ({"pack", "layer"} == set(r["unit"]) and r.get("name") and r.get("why")):
                out.append(f"{where}: unit is {{pack, layer}}, with name (the column naming it) and why")
            continue
        if ("city" in r) == ("by" in r):
            out.append(f"{where}: either city and where, or by (with name, matches)")
        elif "city" in r:
            if not _GEONAMES.fullmatch(r["city"]):
                out.append(f'{where}.city {r["city"]!r} is not "geonames:<id>"')
            _rule(out, r.get("where"), f"{where}.where", why=False)
        elif not r.get("name"):
            out.append(f"{where}: by needs name, the column with the bigger city's name")
        elif r.get("matches"):
            _pattern(out, r["matches"], f"{where}.matches")


def _rule(out, rule, where, why=True):
    if not isinstance(rule, dict):
        out.append(f"{where} must be a rule")
        return
    if not _keys(out, rule if why else {"why": "-", **rule}, "rule", where):
        return
    given = [k for k in ("equals", "in", "matches") if k in rule]
    if len(given) != 1:
        out.append(f"{where}: exactly one of equals, in, matches")
    elif given == ["matches"]:
        _pattern(out, rule["matches"], where)


def _pattern(out, pattern, where):
    """Whether `pattern` is a bad one (which `out` then says)."""
    try:
        re.compile(pattern)
    except re.error as err:
        out.append(f"{where}: bad pattern {pattern!r} ({err})")
        return True
    return False


def matches(rule, value):
    """Whether a filter rule or a roll-up's `where` takes a unit whose column has `value`."""
    value = "" if value is None else str(value).strip()
    if "equals" in rule:
        return value == rule["equals"]
    if "in" in rule:
        return value in rule["in"]
    return re.search(rule["matches"], value) is not None
