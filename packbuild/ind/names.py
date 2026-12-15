"""The curated names of Indian states and districts: placewise-data's datasets/names/ind.json (CC BY
4.0), keyed by kind, state (ISO 3166-2:IN suffix) and name (see the dataset's _comment).

    names = load()                              # or load(path)
    names.state("OD")                           # the entry for Odisha, or None
    names.district("IN-MH", "AURANGABAD")       # the entry for Chhatrapati Sambhajinagar
    names.other_names(entry)                    # ("Aurangabad",): former names, then aliases

India Post's directory (May 2024) still uses names since changed (Aurangabad, Osmanabad,
Ahmednagar, Hoshangabad, Ramanagara, Warangal Urban) and its own spellings (24 PARAGANAS NORTH,
UDAM SINGH NAGAR); a directory district matches a curated district of its state by name, former
name or alias, folded (upper case, letters and digits only), and takes the curated name.

The entries' `lgd` and `lgd_name` are references to the Local Government Directory only; the
build reads neither. The dataset's `ulb` units and `cities` wait for a cities layer (the pack has
none while no accepted source links local bodies to PIN areas).
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .. import datasets

DATASET = datasets.path("names", "ind.json")
SOURCE = "placewise-names"
KINDS = ("state", "district", "ulb")
_STATE = re.compile(r"^[A-Z]{2}$")


def folded(name):
    """A name for matching: upper case, letters and digits only ("Bengaluru Urban" = "BENGALURU URBAN")."""
    name = (name or "").upper().replace("&", " AND ")
    return re.sub(r"[^A-Z0-9]+", "", name)


def other_names(entry):
    """An entry's former names (newest rename first as listed), then its aliases."""
    entry = entry or {}
    former = [f["name"] for f in entry.get("former", ())]
    return tuple(dict.fromkeys([*former, *entry.get("aliases", ())]))


@dataclass(frozen=True)
class Names:
    units: dict  # (kind, state suffix, name) -> entry
    cities: tuple

    def state(self, suffix):
        """The curated entry of a state or union territory ("OD"), or None."""
        return next((e for (k, s, _), e in self.units.items() if k == "state" and s == suffix), None)

    def district(self, state_code, name):
        """The curated district of state `state_code` ("IN-MH") that `name` (any spelling) names,
        or None."""
        return self._districts.get((state_code.partition("-")[2], folded(name)))

    def __post_init__(self):
        found = {}
        for (kind, state, name), entry in self.units.items():
            if kind == "district":
                for n in (name, *other_names(entry)):
                    if found.setdefault((state, folded(n)), entry) is not entry:
                        raise ValueError(f"names/ind.json: {state} {n!r} names two districts")
        object.__setattr__(self, "_districts", found)


def load(path=None):
    """The dataset, validated."""
    path = Path(path) if path is not None else DATASET
    doc = json.loads(path.read_text(encoding="utf-8"))
    units = {}
    for entry in doc.get("units", ()):
        key = (entry.get("kind"), entry.get("state"), entry.get("name"))
        ok = key[0] in KINDS and _STATE.match(str(key[1])) and key[2] and _source_ok(entry.get("source"))
        if not ok:
            raise ValueError(f"{path.name}: unit {key!r} needs a kind, a state (ISO), a name, a source")
        if key in units:
            raise ValueError(f"{path.name}: {key} is listed twice")
        units[key] = entry
    cities = tuple(doc.get("cities", ()))
    for c in cities:
        if not c.get("name") or not _STATE.match(str(c.get("state"))) or not _source_ok(c.get("source")):
            raise ValueError(f"{path.name}: city {c.get('name')!r} needs a name, a state and a source")
    return Names(units, cities)  # fails on a name two districts of a state share


def _source_ok(source):
    return (
        isinstance(source, dict)
        and bool(source.get("title"))
        and str(source.get("url", "")).startswith("https://")
    )
