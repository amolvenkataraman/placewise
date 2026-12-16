"""The worldview dataset compiled into schema 3's worldview tables (docs/pack-format.md, "Worldview
tables"): what the engine answers per view, every entry naming its decision.

    tables = compile_tables(load())                    # every entry, keyed by pack ids
    manifest, sections = tables.sections(ids)         # the entries about features with these ids

`compile_tables` turns each file's entries into rows (key id, view, role, target id, decision):

- `areas.json` (Natural Earth's disputed areas), `units.json` (countries rows) and
  `subdivisions.json` (admin-1 rows): the de facto answer (view `de_facto`: `country`, or
  `suppress` for no country; `admin1` where the entry names one or none; `disputed`; each
  `claimant`) and each view's (`country` or `suppress`, `admin1`, `demote`, `admin2`).
- `subdivisions.json` `view_only`: admin-1 units only a view has (Hong Kong under CN), in the
  manifest's `worldview_units` with their names; an `admin1` row targets one by its id's fid.
- `names.json`: per feature the default name (view `de_facto`) and each view's name, language
  `en`, and each view's names in other languages (`languages`: China under TW), tagged.

Targets are pack ids: a dataset country `CN` is the countries row `iso:CN`, `ne:SOL` stays. A
target of None is written as fid 0 ("none at that level"). `disputed` targets 1 (flagged) or 0.

`sections` keeps the entries whose key is one of the pack's features (the `countries`,
`worldviews` and `admin1` layers of the world pack, the water layers of world-water), sorted by the
key's fid, and returns the manifest keys (`worldviews`: the views, whose entries' `view` is 1 + the
position in it, 0 being de facto; `worldview_roles`, `worldview_tags`, `decisions`,
`worldview_units`) and the `worldview/*` sections. The release gate
(packbuild.decisions) refuses a pack whose manifest names a decision that is not approved.
"""

import hashlib
from dataclasses import dataclass, field

import numpy as np

from . import DE_FACTO

# the manifest's `worldview_roles`, in this order (a new role is appended)
COUNTRY, ADMIN1, ADMIN2, SUPPRESS, DEMOTE, DISPUTED, CLAIMANT = ROLES = (
    "country",
    "admin1",
    "admin2",
    "suppress",
    "demote",
    "disputed",
    "claimant",
)
TAG = "en"
# the layers whose features the tables are about
LAYERS = ("countries", "worldviews", "admin1", "marine", "lakes", "reservoirs", "rivers")


def fid(text):
    """A feature's stable id: the first 8 bytes, big-endian, of SHA-256 of its UTF-8 id."""
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


def country_id(code):
    """The countries row id of a dataset country code: `CN` -> `iso:CN`, `ne:SOL` as is."""
    if code is None:
        return None
    return code if code.startswith("ne:") else f"iso:{code}"


@dataclass
class Tables:
    """Every row of the worldview tables, keyed by pack ids."""

    views: list  # de_facto first, then every view an entry names
    assign: list = field(default_factory=list)  # (key, view, role, target id or None, decision)
    names: list = field(default_factory=list)  # (key, view, tag, text, decision)
    units: list = field(default_factory=list)  # view-only admin-1 units: {id, name, country, decision}

    def add(self, key, view, role, target, decision):
        if view not in self.views:
            self.views.append(view)
        self.assign.append((key, view, role, target, decision))

    def name(self, key, view, text, decision, tag=TAG):
        if view not in self.views:
            self.views.append(view)
        self.names.append((key, view, tag, text, decision))

    def decisions(self):
        """Every decision id an entry names, sorted."""
        return sorted(
            {r[4] for r in self.assign} | {r[4] for r in self.names} | {u["decision"] for u in self.units}
        )

    def strings(self):
        """Every contested string the tables carry, with its decision: [(text, decision)]."""
        return [(r[3], r[4]) for r in self.names] + [(u["name"], u["decision"]) for u in self.units]

    def sections(self, ids):
        """(manifest keys, {section name: array or bytes}) for the entries about features whose
        ids are in `ids`; ({}, {}) when none is."""
        ids = set(ids)
        assign = [r for r in self.assign if r[0] in ids]
        names = [r for r in self.names if r[0] in ids]
        if not assign and not names:
            return {}, {}
        units = self.units if any(r[2] == ADMIN1 for r in assign) else []
        decisions = sorted({r[4] for r in assign} | {r[4] for r in names} | {u["decision"] for u in units})
        views = sorted({r[1] for r in (*assign, *names)} - {DE_FACTO})
        view_at = {DE_FACTO: 0, **{v: i + 1 for i, v in enumerate(views)}}  # 0: de facto
        dec_at = {d: i for i, d in enumerate(decisions)}
        role_at = {r: i for i, r in enumerate(ROLES)}
        # `en` first (an engine reading no tags reads every name as English: it takes the first)
        tags = [TAG, *sorted({r[2] for r in names} - {TAG})]
        tag_at = {g: i for i, g in enumerate(tags)}

        def target(role, value):
            if role == DISPUTED:
                return 1 if value else 0
            return fid(value) if value else 0

        rows = sorted(
            (fid(k), view_at[v], role_at[role], target(role, t), dec_at[d]) for k, v, role, t, d in assign
        )
        sections = {}
        if rows:
            a = np.array(rows, dtype=np.uint64).reshape(-1, 5)
            sections["worldview/assign/key"] = a[:, 0].astype("<u8")
            sections["worldview/assign/view"] = a[:, 1].astype("<u1")
            sections["worldview/assign/role"] = a[:, 2].astype("<u1")
            sections["worldview/assign/target"] = a[:, 3].astype("<u8")
            sections["worldview/assign/decision"] = a[:, 4].astype("<u2")
        if names:
            blob, at = bytearray(b"\0"), {"": 0}
            entries = []
            for k, v, tag, text, d in names:
                if text not in at:
                    if "\0" in text:
                        raise ValueError(f"worldview name {text!r} holds NUL")
                    at[text] = len(blob)
                    blob.extend(text.encode("utf-8") + b"\0")
                entries.append((fid(k), view_at[v], tag_at[tag], at[text], dec_at[d]))
            entries.sort()
            n = np.array(entries, dtype=np.uint64).reshape(-1, 5)
            sections["worldview/names/key"] = n[:, 0].astype("<u8")
            sections["worldview/names/view"] = n[:, 1].astype("<u1")
            sections["worldview/names/tag"] = n[:, 2].astype("<u2")
            sections["worldview/names/text"] = n[:, 3].astype("<u4")
            sections["worldview/names/decision"] = n[:, 4].astype("<u2")
            sections["worldview/names/strings"] = bytes(blob)
        manifest = {
            "worldviews": views,
            "worldview_roles": list(ROLES),
            "worldview_tags": tags,
            "decisions": decisions,
        }
        if units:
            manifest["worldview_units"] = [dict(u) for u in units]
        return manifest, sections


def _answers(t, key, entry, decision, *, flag_default):
    """The rows of one area, unit or subdivision entry."""
    holder = entry.get("holder")
    t.add(key, DE_FACTO, COUNTRY if holder else SUPPRESS, country_id(holder), decision)
    if "admin1" in entry:
        t.add(key, DE_FACTO, ADMIN1, entry["admin1"], decision)
    flagged = entry.get("disputed", flag_default)
    if flagged is not None:
        t.add(key, DE_FACTO, DISPUTED, flagged, decision)
    for c in entry.get("claimants", ()):
        t.add(key, DE_FACTO, CLAIMANT, country_id(c), decision)
    for view, answer in entry.get("views", {}).items():
        d = answer.get("decision", decision)
        country = answer.get("country")
        t.add(key, view, COUNTRY if country else SUPPRESS, country_id(country), d)
        if "admin1" in answer:
            t.add(key, view, ADMIN1, answer["admin1"], d)
        if "admin2" in answer:
            t.add(key, view, ADMIN2, answer["admin2"], d)
        if answer.get("demote"):
            t.add(key, view, DEMOTE, None, d)


def compile_tables(docs):
    """The worldview tables of the dataset `docs` (packbuild.worldviews.load())."""
    t = Tables(views=[DE_FACTO])
    areas = docs["areas"]["areas"]
    for key, e in areas.items():
        # every disputed area is flagged unless it says otherwise (0003)
        _answers(t, key, e, e["decision"], flag_default=True)
    for key, e in docs["units"]["units"].items():
        # a unit is flagged only where it says so: the areas drawn over it flag their ground
        _answers(t, key, e, e["decision"], flag_default=None)
    subs = docs["subdivisions"]
    for key, e in subs["subdivisions"].items():
        e = dict(e)
        if "claimants" not in e and e.get("area") in areas:
            e["claimants"] = areas[e["area"]]["claimants"]
        _answers(t, key, e, e["decision"], flag_default=None)
    for uid, u in subs.get("view_only", {}).items():
        t.units.append(
            {"id": uid, "name": u["name"], "country": country_id(u["country"]), "decision": u["decision"]}
        )
    for key, e in docs["names"]["names"].items():
        t.name(key, DE_FACTO, e["default"], e["decision"])
        for view, text in e.get("views", {}).items():
            t.name(key, view, text, e["decision"])
        for view, by_tag in e.get("languages", {}).items():
            for tag, text in by_tag.items():
                t.name(key, view, text, e["decision"], tag)
    return t


# the copy compiled into the engine (crates/placewise-engine, viewtables.rs), used without a pack
# carrying the tables (schema-2 packs)
BUILTIN = "crates/placewise-engine/data/worldviews.pw"


def held_units(docs, country):
    """The ids of the dataset's admin-0 units answered as `country` de facto (Siachen Glacier,
    `ne:KAS`, for "IN")."""
    return frozenset(
        k for k, e in docs["units"]["units"].items() if k != f"iso:{country}" and e.get("holder") == country
    )


def dataset_hashes(root=None):
    """{repo path: SHA-256} of the dataset files the tables are compiled from."""
    from . import FILES, path, repo_path

    return {repo_path(k): hashlib.sha256(path(k, root).read_bytes()).hexdigest() for k in FILES}


def builtin_manifest(tables, hashes):
    """The manifest of the built-in tables pack: no layers, every entry."""
    keys, _ = tables.sections(_all_keys(tables))
    return {
        "schema": 3,
        "name": "worldviews",
        "version": "builtin",
        "kind": "worldviews",
        "covers": [],
        "requires": [],
        "fallback": [],
        "sources": [],
        "datasets": dict(sorted(hashes.items())),
        **keys,
        "layers": {},
    }


def _all_keys(tables):
    return {r[0] for r in tables.assign} | {r[0] for r in tables.names}


def write_builtin(tables, out, hashes):
    """Write the built-in tables pack to `out` (raw sections: a few kilobytes, byte for byte the
    same for the same dataset)."""
    import json

    from placewise import _core

    from ..pack3.convert import section_list

    _, sections = tables.sections(_all_keys(tables))
    manifest = builtin_manifest(tables, hashes)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.unlink(missing_ok=True)
    _core.write_pw(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        section_list(sections),
        str(tmp),
        level=19,
        threads=1,
        compress=False,
        dictionaries=False,
    )
    tmp.replace(out)
    return manifest
