"""What a country's official states change, and whether they are right: who changes state against the
world pack's own outlines (the check that catches a wrong state line, packbuild/docs/states.md), and
what an independent witness says, the first-level division GeoNames files each city under.

Both are asked of the engine, as a user would: the world pack alone, and with the states' pack."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA3
from placewise.constants.naming import STATES_LAYER

from .. import quality_states
from ..municipal_borders.measure import people
from ..municipal_borders.read import files

BATCH = 200_000
ROWS = 25


def run(iso3, pack, cache, packs):
    """The report on one country's states pack, as a dict."""
    from placewise.packs import open_pack

    world = files.pack_path(packs, "world")
    code = BY_ALPHA3[iso3].alpha2
    old, new = _admin([world]), _admin([world, pack])
    cells = people.cells(cache, world, code)
    before, after = at(old, cells.lat, cells.lon), at(new, cells.lat, cells.lon)
    cities = _cities(open_pack(world)["cities"], code)
    ground = compare(before, after, cells)
    layer = open_pack(pack)[STATES_LAYER]
    held = np.asarray(layer.query(cells.lat, cells.lon)) >= 0
    names = dict([*before, *after])
    town_before, town_after = (at(x, cities["lat"], cities["lon"]) for x in (old, new))
    return {
        "iso3": iso3,
        "people": round(float(cells.people.sum())),
        "change_state": round(sum(g["people"] for g in ground)),
        "unknown": unknown(after, cells, {str(i) for i in layer.column("id")}),
        "uncovered": [g | _place(g, cities) for g in uncovered(held, after, cells)],
        "borders": [g | _named(g, names) | _place(g, cities) for g in ground],
        "cities": witness(cities, town_before, town_after),
    }


def _admin(paths):
    from placewise.engine import Geocoder
    from placewise.model import Settings
    from placewise.packs import open_pack

    return Geocoder(packs=[open_pack(p) for p in paths], settings=Settings()).admin


def at(admin, lat, lon):
    """Per point (state, its name), ("", "") where there is none, in batches."""
    out = []
    for k in range(0, len(lat), BATCH):
        found = quality_states.answered(admin, lat[k : k + BATCH], lon[k : k + BATCH])
        out += [(state, name) for state, name, _ in found]
    return out


def compare(before, after, cells):
    """The people who change state, by (from, to), most first, with the cell most of them live in."""
    found = defaultdict(lambda: [0.0, 0.0, 0])
    for i, ((a, _), (b, _), p) in enumerate(zip(before, after, cells.people.tolist(), strict=True)):
        if a != b:
            g = found[a, b]
            g[0] += p
            if p > g[1]:
                g[1], g[2] = p, i
    out = []
    for (a, b), (total, _, i) in sorted(found.items(), key=lambda x: (-x[1][0], x[0])):
        at = [round(float(cells.lat[i]), 4), round(float(cells.lon[i]), 4)]
        out.append({"from": a, "to": b, "people": round(total), "at": at})
    return out


def unknown(answers, cells, ids):
    """{name: people} still answered with an admin1 of the world pack that no state of the country's
    own is: one left out, or an old one the record doesn't say is `replaced`. (A state the world
    pack doesn't have is answered as its code and name, with a "/".)"""
    found = defaultdict(float)
    for (state, name), p in zip(answers, cells.people.tolist(), strict=True):
        if state and "/" not in state and state not in ids:
            found[f"{name} ({state})"] += p
    return {n: round(p) for n, p in sorted(found.items(), key=lambda x: (-x[1], x[0]))}


def uncovered(held, answers, cells):
    """The people no official state holds, by the state answered (a coast's cells, or a hole in the
    pack: ground whose units the build lost), most first, with the cell most of them live in."""
    found = defaultdict(lambda: [0.0, 0.0, 0])
    for i in np.flatnonzero(~held).tolist():
        g, p = found[answers[i][1]], float(cells.people[i])
        g[0] += p
        if p > g[1]:
            g[1], g[2] = p, i
    return [
        {
            "state": name, "people": round(total),
            "at": [round(float(cells.lat[i]), 4), round(float(cells.lon[i]), 4)],
        }
        for name, (total, _, i) in sorted(found.items(), key=lambda x: (-x[1][0], x[0]))
    ][:ROWS]  # fmt: skip


def _named(g, names):
    return {"from_name": names.get(g["from"], ""), "to_name": names.get(g["to"], "")}


def _place(g, cities):
    """The nearest city to a stretch's fullest cell, to find it on a map."""
    if not len(cities["lat"]):
        return {"near": ""}
    lat, lon = g["at"]
    squeeze = np.cos(np.radians(lat))
    d = (cities["lat"] - lat) ** 2 + ((cities["lon"] - lon) * squeeze) ** 2
    return {"near": str(cities["name"][int(np.argmin(d))])}


def _cities(layer, code):
    rows = np.flatnonzero(layer.column("country") == code)
    names = ("id", "name", "admin1", "admin1_name", "population")
    out = {f: np.asarray(layer.column(f))[rows] for f in names}
    return out | {"lat": np.asarray(layer.lat)[rows], "lon": np.asarray(layer.lon)[rows]}


def witness(cities, before, after):
    """How often the state answered at a city is the one GeoNames files it under, before and after.
    What a GeoNames division stands for is packbuild.quality_states'."""
    out = {"cities": len(before), "change_state": sum(a != b for a, b in zip(before, after, strict=True))}
    for name, answers in (("before", before), ("after", after)):
        division = quality_states.divisions(cities["admin1"].tolist(), [i for i, _ in answers])
        told = [(division.get(d), i) for d, (i, _) in zip(cities["admin1"].tolist(), answers, strict=True)]
        told = [(d, i) for d, i in told if d]
        out[f"disagree_{name}"] = sum(d != i for d, i in told)
        out[f"asked_{name}"] = len(told)
        if name == "after":
            out["disagree"] = _biggest(cities, answers, division)
    rows = np.argsort(-cities["population"], kind="stable")
    moved = [i for i in rows.tolist() if before[i] != after[i]][:ROWS]
    out["moved"] = [
        {
            "city": str(cities["name"][i]), "id": str(cities["id"][i]),
            "population": int(cities["population"][i]), "from": before[i][1], "to": after[i][1],
            "geonames": str(cities["admin1_name"][i]),
        }
        for i in moved
    ]  # fmt: skip
    return out


def _biggest(cities, answers, division):
    wrong = [
        i
        for i in np.argsort(-cities["population"], kind="stable").tolist()
        if (d := division.get(cities["admin1"][i])) and d != answers[i][0]
    ]
    return [
        {
            "city": str(cities["name"][i]), "id": str(cities["id"][i]),
            "population": int(cities["population"][i]), "answered": answers[i][1],
            "geonames": str(cities["admin1_name"][i]),
            "at": [round(float(cities["lat"][i]), 4), round(float(cities["lon"][i]), 4)],
        }
        for i in wrong[:ROWS]
    ]  # fmt: skip


def write(report, cache):
    folder = Path(cache) / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{report['iso3']}-states.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def lines(report, rows=8):
    """The report as text: the totals, the biggest borders, and the cities as a cross-check."""
    c = report["cities"]
    share = report["change_state"] / max(report["people"], 1)
    out = [
        f"{report['iso3']}: {report['change_state']:,} of {report['people']:,} people change state "
        f"({share:.2%}); {c['change_state']} of {c['cities']} cities",
        f"  GeoNames files a city under another state: {c['disagree_before']} of {c['asked_before']} "
        f"before, {c['disagree_after']} of {c['asked_after']} after",
    ]
    if old := report["unknown"]:
        most = ", ".join(f"{p:,} in {n}" for n, p in list(old.items())[:4])
        out.append(f"  {sum(old.values()):,} are answered an admin1 that is none of these states: {most}")
    if none := report["uncovered"]:
        most = ", ".join(f"{g['people']:,} in {g['state'] or 'no state'} near {g['near']}" for g in none[:3])
        total = sum(g["people"] for g in none)
        out.append(f"  {total:,} are in no official state ({total / max(report['people'], 1):.2%}): {most}")
    for g in report["borders"][:rows]:
        out.append(f"  {g['people']:>10,}  {g['from_name']} -> {g['to_name']}, near {g['near']} {g['at']}")
    for m in c["moved"][:rows]:
        out.append(
            f"  {m['population']:>10,}  {m['city']}: {m['from']} -> {m['to']} (GeoNames: {m['geonames']})"
        )
    return out
