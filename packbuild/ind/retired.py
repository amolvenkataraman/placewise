"""India's retired ids: what each id of the 2026.11.1 `ind` pack that data 2026.12 no longer has is
now (docs/pack-format.md, "Retired ids"; CHANGELOG 0.3.0, "India's ids").

    uv run python -m packbuild.ind.retired derive --old 2026.11.1/ind-2026.11.1 \\
        --release 2026.12.1/release-2026.12.1 --out packbuild/ind/retired.json
    uv run python -m packbuild.ind.retired check

Data 2026.12 stopped reading the Local Government Directory (LGD), so every `lgd:state:*`,
`lgd:district:*` and `lgd:ulb:*` id went. The table was derived once, from the 2026.11.1 pack and
the final 2026.12 release (2026.12.1), and is kept here (TABLE); `packbuild.pack3` writes it into
every `ind` pack up to its `until` release, and the clients follow it in `get()` and override rules.
It holds ids, the rule that gave each successor and a note, and no LGD data: LGD's names and
outlines are only read from the published 2026.11.1 pack to find the successors.

Each retired id has one successor or none (`to` null), never a guess:

- `iso`, a state (`lgd:state:29`): `iso:<its ISO 3166-2 code>` (`iso:IN-KA`).
- `pin-areas`, a district (`lgd:district:525`): the 2026.12 district holding at least PARENT_SHARE
  of the PIN areas 2026.11.1 filed under it. A district India Post's list doesn't have (one of the 56
  created since) is drawn from its parent's PIN areas, so it goes to that parent; one carved from
  several has none.
- `name-state`, a city (`lgd:ulb:<code>`): the GeoNames city in the same state whose name, folded,
  is the city's, nearest the city's point and within CITY_KM of it. None where there is no such city,
  or where another is nearly as near (within AMBIGUOUS_RATIO of the nearest's distance): two towns
  of one name are not told apart by a guess.

A piece shown only in India's view (`lgd:state:1#india-view`) goes to its successor's piece of the
same suffix where the release has one, else to the successor itself.
"""

import argparse
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

TABLE = Path(__file__).with_name("retired.json")
FORMAT = 1
RULES = ("iso", "pin-areas", "name-state")
PARENT_SHARE = 0.9
CITY_KM = 15.0
AMBIGUOUS_RATIO = 2.0
SEARCH_LIMIT = 20
CALVER = re.compile(r"^\d{4}\.\d{2}(\.\d+)?$")
_KEYS = {"format", "pack", "since", "release", "until", "entries"}
_ENTRY_KEYS = {"id", "to", "rule", "note"}


def version_key(version):
    """ "2026.12" -> (2026, 12, 0), so CalVers compare as releases do."""
    if not CALVER.match(version or ""):
        raise ValueError(f"{version!r} is not a data version (YYYY.MM or YYYY.MM.N)")
    return tuple(int(x) for x in [*version.split("."), "0"][:3])


def check(table):
    """The table, or ValueError naming what is wrong with it: its keys, versions, rules, and its
    entries unique, in ascending id order, each with a successor or a note saying why it has none."""
    if not isinstance(table, dict) or set(table) != _KEYS:
        raise ValueError(f"a retired-id table has exactly the keys {sorted(_KEYS)}")
    if table["format"] != FORMAT:
        raise ValueError(f"format {table['format']!r}; this code reads {FORMAT}")
    if not isinstance(table["pack"], str) or not table["pack"]:
        raise ValueError("pack: the name of the pack that carries the table")
    since, release, until = (version_key(table[k]) for k in ("since", "release", "until"))
    if not since < release <= until:
        raise ValueError(
            "since < release <= until: the ids went after `since`, and are redirected up to `until`"
        )
    ids = []
    for n, e in enumerate(table["entries"]):
        where = f"entries[{n}]"
        if not isinstance(e, dict) or set(e) != _ENTRY_KEYS:
            raise ValueError(f"{where}: an entry has exactly the keys {sorted(_ENTRY_KEYS)}")
        if not isinstance(e["id"], str) or not e["id"] or "\0" in e["id"]:
            raise ValueError(f"{where}: id must be a non-empty string")
        if e["to"] is not None and (not isinstance(e["to"], str) or not e["to"] or "\0" in e["to"]):
            raise ValueError(f"{where} ({e['id']}): to is an id or null")
        if e["rule"] not in RULES:
            raise ValueError(f"{where} ({e['id']}): rule {e['rule']!r}; known: {', '.join(RULES)}")
        if not isinstance(e["note"], str) or "\0" in e["note"]:
            raise ValueError(f"{where} ({e['id']}): note is a string")
        if e["to"] is None and not e["note"]:
            raise ValueError(f"{where} ({e['id']}): an id with no successor says why in its note")
        ids.append(e["id"].encode())
    if ids != sorted(set(ids)):
        raise ValueError("entries: ids must be unique and in ascending (UTF-8 byte) order")
    return table


def load(path=TABLE):
    """The table at `path`, checked."""
    return check(json.loads(Path(path).read_text(encoding="utf-8")))


def sections(table, pack, version):
    """(manifest keys, sections) for schema-3 pack `pack` at data `version`: the `retired/*` sections
    (docs/pack-format.md, "Retired ids"), or ({}, {}) when the table is another pack's or `version`
    is past its `until`."""
    if table is None or table["pack"] != pack or version_key(version) > version_key(table["until"]):
        return {}, {}
    import numpy as np

    blob, offsets = bytearray(b"\0"), {"": 0}

    def offset(s):
        if s not in offsets:
            offsets[s] = len(blob)
            blob.extend(s.encode() + b"\0")
        return offsets[s]

    entries = table["entries"]
    cols = {
        "retired/id": [offset(e["id"]) for e in entries],
        "retired/to": [offset(e["to"] or "") for e in entries],
        "retired/note": [offset(e["note"]) for e in entries],
    }
    out = {k: np.asarray(v, dtype=np.uint32) for k, v in cols.items()}
    out["retired/strings"] = bytes(blob)
    keys = {"retired": {k: table[k] for k in ("since", "release", "until")} | {"count": len(entries)}}
    return keys, out


# --- deriving the table ----------------------------------------------------------------------------


def fold(name):
    """A name for matching: accents dropped, upper case, letters and digits only ("Kāraikkudi" =
    "KARAIKKUDI")."""
    ascii_name = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", "", ascii_name.upper().replace("&", " AND "))


def _km(a, b):
    (la1, lo1), (la2, lo2) = (map(math.radians, p) for p in (a, b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(min(1.0, h)))


def inside(layer, row):
    """(lat, lon) of a point inside feature `row` of polygon layer `layer`, its bbox centre where it
    has no area."""
    import numpy as np

    from packbuild.osm.extract import representative_point

    polygons = [[np.asarray(r, dtype=float)[:, ::-1] for r in o.rings] for o in layer.feature(row).outlines]
    try:
        lon, lat = representative_point(polygons)
    except ValueError:
        s, w, n, e = layer.bbox(row)
        return (s + n) / 2, (w + e) / 2
    return lat, lon


def _split(ident):
    base, _, suffix = ident.partition("#")
    return base, f"#{suffix}" if suffix else ""


def _entry(ident, to, rule, note):
    return {"id": ident, "to": to, "rule": rule, "note": note}


def _states(old, ids):
    out = []
    for ident, iso in zip(old.column("id"), old.column("iso"), strict=True):
        to = f"iso:{iso}" if f"iso:{iso}" in ids else None
        out.append((ident, to, "iso", "" if to else f"no state iso:{iso} in the release"))
    return out


def _names(layer, row, columns):
    out = set()
    for c in columns:
        out.update((layer.value(c, row) or "").split("|"))
    return {fold(n) for n in out} - {""}


def _districts(old_districts, old_pins, new_districts, new_geo):
    """`name-state`, then `pin-areas`: the 2026.12 district of the same name in the same state, else
    the one holding PARENT_SHARE of the PIN areas 2026.11.1 filed under it."""
    named = defaultdict(set)
    for row in range(len(new_districts)):
        ident, _ = _split(new_districts.value("id", row))
        state = new_districts.value("state_code", row)
        for n in _names(new_districts, row, ("name", "indiapost_name", "aliases")):
            named[(n, state)].add(ident)
    rows = [
        row
        for row in range(len(old_pins))
        if "#" not in old_pins.value("id", row) and old_pins.value("lgd_district", row)
    ]
    points = [inside(old_pins, row) for row in rows]
    now = [
        r.admin2.id if r.admin2 else None
        for r in new_geo.lookup_many([p[0] for p in points], [p[1] for p in points])
    ]
    filed = defaultdict(Counter)
    for row, new in zip(rows, now, strict=True):
        filed[f"lgd:district:{old_pins.value('lgd_district', row)}"][new] += 1
    out = []
    for row in range(len(old_districts)):
        ident = old_districts.value("id", row)
        state = old_districts.value("state_code", row)
        same = set().union(
            *(named.get((n, state), ()) for n in _names(old_districts, row, ("name", "lgd_name", "aliases")))
        )
        if len(same) == 1:
            out.append((ident, same.pop(), "name-state", ""))
            continue
        counts = filed.get(_split(ident)[0])
        if not counts:
            out.append(
                (ident, None, "pin-areas", "no district of its name, and no PIN area was filed under it")
            )
            continue
        total = sum(counts.values())
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] or ""))
        (top, n), shares = ranked[0], ", ".join(f"{k or 'no district'} {v}/{total}" for k, v in ranked)
        if top is not None and n >= PARENT_SHARE * total:
            out.append((ident, top, "pin-areas", f"no district of its name; its PIN areas: {shares}"))
        else:
            out.append(
                (
                    ident,
                    None,
                    "pin-areas",
                    f"no district of its name, and no single one holds its PIN areas: {shares}",
                )
            )
    return out


def _searched(geo, states, names, folded, state, here):
    """{GeoNames id: km from `here`} of the cities search finds by `names` in India whose names
    (every name the names tables give them, so "Burdwan" is Bardhaman's) include one of `folded`,
    in `state`."""
    out = {}
    for name in sorted(n for n in names if n):
        for e in geo.find(name, country="IN", limit=SEARCH_LIMIT, kinds=["locality"]):
            texts = {e.place.name, getattr(e.place, "name_en", None), *(n.text for n in e.place.names)}
            point = (e.point.lat, e.point.lon)
            if (
                e.place.id.startswith("geonames:")
                and folded & {fold(t) for t in texts if t}
                and _states_at(states, [point])[0] == state
            ):
                out[e.place.id] = _km(here, point)
    return out


def _states_at(states, points):
    """The ISO 3166-2 code of the `ind` state (`iso:IN-OD#india-view` -> "IN-OD") each point is in,
    None outside them all."""
    import numpy as np

    rows = np.atleast_1d(states.query([p[0] for p in points], [p[1] for p in points]))
    return [None if r < 0 else _split(states.value("id", int(r)))[0].removeprefix("iso:") for r in rows]


def _cities(old_cities, new_geo, new_states, world_cities):
    """`name-state`: GeoNames cities by folded name and state, from the cities layer's names and the
    names search finds them by."""
    india = [k for k in range(len(world_cities)) if world_cities.value("country", k) == "IN"]
    pts = [world_cities.point(k) for k in india]
    by_name = defaultdict(list)
    for k, p, state in zip(india, pts, _states_at(new_states, pts), strict=True):
        names = {world_cities.value("name", k), world_cities.value("asciiname", k)}
        for col in ("aliases", "former_names"):
            names.update((world_cities.value(col, k) or "").split("|"))
        for name in {fold(n) for n in names} - {""}:
            by_name[(name, state)].append((world_cities.value("id", k), p))
    out = []
    for row in range(len(old_cities)):
        ident = old_cities.value("id", row)
        here = inside(old_cities, row)
        state = old_cities.value("state_code", row)
        names = {old_cities.value(c, row) for c in ("name", "official_name")}
        names.update((old_cities.value("aliases", row) or "").split("|"))
        folded = {fold(n) for n in names} - {""}
        found = {gid: _km(here, p) for n in folded for gid, p in by_name.get((n, state), ())}
        found.update(_searched(new_geo, new_states, names, folded, state, here))
        near = sorted((km, gid) for gid, km in found.items() if km <= CITY_KM)
        if not near:
            note = "no GeoNames city of its name in its state"
            if found:
                km = min(found.values())
                note = f"the GeoNames city of its name in its state nearest it is {km:.0f} km away"
            out.append((ident, None, "name-state", note))
        elif len(near) > 1 and near[1][0] <= AMBIGUOUS_RATIO * max(near[0][0], 1.0):
            text = ", ".join(f"{g} {km:.1f} km" for km, g in near[:3])
            out.append((ident, None, "name-state", f"ambiguous: GeoNames cities of its name at {text}"))
        else:
            out.append((ident, near[0][1], "name-state", f"{near[0][0]:.1f} km from the city's point"))
    return out


def derive(old_dir, release_dir, since="2026.11.1", release="2026.12.1", until="2027.12"):
    """The table: every id of the old `ind` pack's states, districts and cities that the release's
    `ind` and `world` packs don't have, with its successor."""
    from placewise import Geocoder
    from placewise.packs import open_pack

    release_dir = Path(release_dir)
    ind, world = (release_dir / f"{n}-{release}.pw" for n in ("ind", "world"))
    old = open_pack(old_dir)
    new_ind, new_world = open_pack(ind), open_pack(world)
    ids = {i for p in (new_ind, new_world) for layer in p.layers.values() for i in layer.column("id")}
    new_geo = Geocoder(packs=[new_world, new_ind])
    rows = [
        *_states(old["states"], ids),
        *_districts(old["districts"], old["pincodes"], new_ind["districts"], new_geo),
        *_cities(old["cities"], new_geo, new_ind["states"], new_world["cities"]),
    ]
    entries, seen = [], set()
    for ident, to, rule, note in rows:
        if ident in ids or ident in seen:
            continue
        seen.add(ident)
        _, suffix = _split(ident)
        if to is not None and suffix and f"{to}{suffix}" in ids:
            to = f"{to}{suffix}"
        if to is not None and to not in ids:
            to, note = None, f"{to} is not in the release"
        entries.append(_entry(ident, to, rule, note))
    entries.sort(key=lambda e: e["id"].encode())
    table = {
        "format": FORMAT,
        "pack": "ind",
        "since": since,
        "release": release,
        "until": until,
        "entries": entries,
    }
    return check(table)


def dumps(table):
    """The table as the committed file has it: the header keys, then one entry a line."""
    head = {k: v for k, v in table.items() if k != "entries"}
    lines = [json.dumps(e, ensure_ascii=False) for e in table["entries"]]
    body = ",\n  ".join(lines)
    return json.dumps(head, ensure_ascii=False, indent=1)[:-2] + f',\n "entries": [\n  {body}\n ]\n}}\n'


def write(table, path):
    Path(path).write_text(dumps(table), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.ind.retired", description=__doc__.split("\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("derive", help="derive the table from the old pack and the release")
    d.add_argument("--old", type=Path, required=True, help="the 2026.11.1 ind pack directory")
    d.add_argument("--release", type=Path, required=True, help="the folder of the release's .pw packs")
    d.add_argument("--out", type=Path, default=TABLE)
    c = sub.add_parser("check", help="check the table")
    c.add_argument("path", type=Path, nargs="?", default=TABLE)
    args = parser.parse_args(argv)
    if args.command == "check":
        table = load(args.path)
        if dumps(table) != args.path.read_text(encoding="utf-8"):
            sys.exit(f"{args.path} is not as `derive` writes it")
        counts = Counter((e["rule"], e["to"] is not None) for e in table["entries"])
        said = ", ".join(f"{r} {'to an id' if to else 'none'} {n}" for (r, to), n in sorted(counts.items()))
        print(f"retired: ok, {len(table['entries'])} ids; {said}")
        return 0
    table = derive(args.old, args.release)
    write(table, args.out)
    print(f"wrote {args.out}: {len(table['entries'])} ids")
    return 0


if __name__ == "__main__":
    sys.exit(main())
