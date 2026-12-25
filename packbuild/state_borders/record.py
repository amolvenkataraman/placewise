"""A country's state record: `packbuild/state_records/<ISO3>.json`, which official units make up its
states and which admin1 of the world pack each state is (packbuild/docs/states.md has the format)."""

import json
import re
from pathlib import Path

from ..municipal_borders import record as municipal

FOLDER = Path(__file__).resolve().parent.parent / "state_records"
SCHEMA = 1
RecordError = municipal.RecordError
STATE_ID = re.compile(  # the last: the publisher's own number, as istat:113 or rpe:obcina:92
    r"(iso:[A-Z]{2}-[A-Z0-9]{1,3}|ne:[A-Z]{3}[-+0-9?]+|codab:[A-Z0-9]+|(?!iso:|ne:)[a-z]+(:[a-z]+)?:\d+)"
)

_KEYS = {
    "record": {"schema", "iso3", "status", "reasons", "source", "units", "filter", "state", "moves",
               "states", "type", "left_out", "replaced", "contested", "known_limits"},
    "state": {"column", "matches", "within"},
    "move": {"units", "to", "why"},
    "replaced": {"ids", "why"},
    "entry": {"id", "name", "names", "code", "type", "why"},
}  # fmt: skip
_REQUIRED = {
    "record": {"schema", "iso3", "status", "reasons", "source", "units", "state", "states", "known_limits"},
    "state": set(),
    "move": {"units", "to", "why"},
    "replaced": {"ids", "why"},
    "entry": {"id"},
}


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


def as_municipal(doc, spec=None):
    """The record as packbuild.municipal_borders reads one, over the units (or another layer
    `spec`): the same file, licence and outline rules. `filter` is of the units alone."""
    rules = {"filter": doc["filter"]} if spec is None and "filter" in doc else {}
    spec = dict(spec or doc["units"])
    level = spec.pop("level")
    out = {k: doc[k] for k in ("schema", "iso3", "status", "reasons", "source", "known_limits")}
    return out | rules | {"layers": {level: spec}, "town": level}


def problems(doc, iso3=None):
    """What is wrong with a record, as a list of sentences; empty when it is fine."""
    out = []
    if not _keys(out, doc, "record", "record"):
        return out
    layers = [None]  # the units
    if _keys(out, doc["state"], "state", "state"):
        if ("column" in doc["state"]) == ("within" in doc["state"]):
            out.append("state: either column (of the units), or within (another layer of the publisher)")
        layers += [doc["state"]["within"]] if "within" in doc["state"] else []
        if "within" in doc["state"] and not doc["state"]["within"].get("source"):
            out.append("state.within.source must say whose file it is")
    for spec in layers:
        if "level" not in (spec or doc["units"]):
            out.append("a layer says its level (admin2)")
        else:
            out += [p for p in municipal.problems(as_municipal(doc, spec), iso3) if p not in out]
    seen = {}
    for key, entry in doc["states"].items():
        if not _keys(out, entry, "entry", f"states.{key}"):
            continue
        if not STATE_ID.fullmatch(entry["id"]):
            out.append(f"states.{key}: {entry['id']!r} is no state's id")
        if other := seen.get(entry["id"]):
            out.append(f"states.{key} and {other} are both {entry['id']}")
        seen[entry["id"]] = key
    if "replaced" in doc and _keys(out, doc["replaced"], "replaced", "replaced"):
        for ident in doc["replaced"]["ids"]:
            if not STATE_ID.fullmatch(ident) or ident in seen:
                out.append(f"replaced: {ident!r} is {'still a state' if ident in seen else 'no id'}")
    for k, move in enumerate(doc.get("moves", ())):
        if _keys(out, move, "move", f"moves[{k}]") and move["to"] not in doc["states"]:
            out.append(f"moves[{k}].to {move['to']!r} is not one of the states")
    return out


def _keys(out, value, kind, where):
    if not isinstance(value, dict):
        out.append(f"{where} must be an object")
        return False
    if unknown := sorted(set(value) - _KEYS[kind]):
        out.append(f"{where}: unknown {', '.join(unknown)}")
    if missing := sorted(_REQUIRED[kind] - set(value)):
        out.append(f"{where}: missing {', '.join(missing)}")
        return False
    return True
