"""`check`: what a country's record gives, level by level, so that whoever prepares it can choose
the level people call their town and find what is wrong before anyone else does."""

import json
import logging
import time
from pathlib import Path

import numpy as np

from placewise.constants.countries.countries import BY_ALPHA3

from ..naming import city_units, link, towns
from ..read import files, geometry, units
from . import agree, people, places, suggest

log = logging.getLogger(__name__)
SAMPLE = 60_000  # places a level is judged on
TODAY = 15_000  # of them, how many today's packs are asked
SMALL_UNIT = 200  # people: a "town" with fewer is probably a zone, a lake or a park


def run(doc, cache, packs, sliver_check=True):
    """The report of a record, a JSON-able dict."""
    code = BY_ALPHA3[doc["iso3"]].alpha2
    world = files.pack_path(packs, "world")
    cells = people.cells(cache, world, code)
    known = towns.load(world, code)
    lat, lon, text = places.load(cache, code, SAMPLE)
    written = agree.Written(text, doc.get("clean", {}))
    w, covered = agree.weights(cells, lat, lon)
    out = {
        "iso3": doc["iso3"],
        "status": doc["status"],
        "town": doc["town"],
        "people": round(float(cells.people.sum())),
        "geonames_towns": len(known),
        "places": {"count": len(text), "people_near_one": _r(covered)},
        "levels": {},
    }
    if len(text):
        out["today"] = _r(_today(packs, code, known, text, lat, lon, w, doc))
    for name in doc["layers"]:
        started = time.monotonic()
        level = units.load(doc, name, cache, packs)
        links = link.link(level, known, doc)
        links.problems += city_units.fill(level, doc, packs)
        found = _level(level, links, known, cells, written, lat, lon, w, covered, sliver_check)
        cities, seats = suggest.find(level, known, written, lat, lon) if len(text) else ([], [])
        found["suggested_rollups"] = suggest.as_rules(cities, level, known, doc["layers"][name])
        found["suggested_detail"] = [
            [known.name[c], [[level.units[k].name, n, _r(a), _r(b)] for k, n, a, b in ks]] for c, ks in cities
        ]
        found["suggested_spelling"] = suggest.spellings(level, written, lat, lon) if len(text) else {}
        found["suggested_links"] = {
            level.units[k].id: [known.ids[t], level.units[k].name, known.name[t], n, _r(a), _r(b)]
            for k, t, n, a, b in seats
        }
        out["levels"][name] = found
        log.info("%s %s: %.0f s", doc["iso3"], name, time.monotonic() - started)
    return out


def _r(x):
    return round(float(x), 4)


def _today(packs, code, known, text, lat, lon, w, doc):
    """The share right in the published packs, on a sample of the same places."""
    from placewise.engine import Geocoder

    n = min(TODAY, len(text))
    pick = np.sort(np.random.default_rng(1).choice(len(text), n, replace=False))
    names = ["world", "world-towns", *filter(None, (files.shipped(packs, code),))]
    geo = Geocoder(packs=[files.pack_path(packs, p) for p in dict.fromkeys(names)])
    results = geo.lookup_many(lat[pick], lon[pick], near=False)
    written = agree.Written(text[pick], doc.get("clean", {}))
    return agree.answers(list(results), known, written, w[pick])


def _level(level, links, known, cells, written, lat, lon, w, covered, sliver_check):
    pts, holders = level.every(cells.lat, cells.lon)
    municipal = np.array([u.municipal for u in level.units], dtype=bool)
    count = len(cells.lat)
    held = np.bincount(pts, minlength=count)
    town = np.bincount(pts[municipal[holders]], minlength=count)
    total = float(cells.people.sum()) or 1.0
    of_unit = np.bincount(holders, weights=cells.people[pts], minlength=len(level.units))
    linked = np.array([bool(u.geonames) for u in level.units])
    out = {
        "units": len(level.units),
        "municipal": int(municipal.sum()),
        "dropped": level.dropped,
        "without_a_name": sum(not u.name for u in level.units),
        "people_in_a_town": _r(cells.people[town > 0].sum() / total),
        "people_in_no_unit": _r(cells.people[held == 0].sum() / total),
        "people_in_two_units": _r(cells.people[held > 1].sum() / total),
        "people_per_unit": {
            f"p{q}": round(float(np.percentile(of_unit[municipal], q))) if municipal.any() else 0
            for q in (5, 50, 95)
        },
        "units_under_200_people": int((of_unit[municipal] < SMALL_UNIT).sum()),
        "linked": _r(linked[municipal].mean()) if municipal.any() else 0.0,
        "linked_people": _r(of_unit[municipal & linked].sum() / total),
        "linked_by": link.summary(links),
        "rolled_up": sum(bool(u.city_geonames or u.city_unit) for u in level.units),
    }
    number, share, people_share = agree.seats(level, known)
    out["geonames_seats"] = {"count": number, "named_right": _r(share), "people": _r(people_share)}
    if len(lat):
        a = agree.places(level, known, written, lat, lon, w, covered)
        out["agreement"] = {k: _r(v) for k, v in a.share.items()}
        out["disagreements"] = [list(x) for x in a.worst]
    if sliver_check and level.feats is not None:
        s = geometry.slivers(level.feats)
        out["slivers_km2"] = {
            "overlap": round(s.overlap_km2, 3),
            "gap": round(s.gap_km2, 3),
            "of": round(s.area_km2),
        }
    out.update(_lists(level, links, known, of_unit))
    return out


def _lists(level, links, known, of_unit):
    def town(t):
        return f"{known.name[t]} {known.ids[t]}"

    us = level.units
    wrong, cities = link.misnamed(links, level, known)
    wrong.sort(key=lambda x: (-of_unit[x[0]], x[0]))
    unlinked = sorted(links.unlinked, key=lambda x: (-of_unit[x[0]], x[0]))[:60]
    return {
        "ambiguous": [
            [us[k].id, us[k].name, town(t), [town(o) for o in more]] for k, t, more in links.ambiguous
        ],
        "misnamed": [
            [us[k].id, official, shown, known.ids[t], round(float(of_unit[k]))]
            for k, shown, official, t in wrong
        ],
        "unlinked_misnamed": [
            [us[k].id, us[k].name, shown, known.ids[t], round(float(of_unit[k]))]
            for k, shown, t in links.dropped
        ],
        "respelled": [
            [us[k].id, us[k].name, shown, known.ids[t], round(float(of_unit[k]))]
            for k, shown, t in link.respelled(level, known)
        ],
        "misnamed_cities": [[known.ids[c], stored, shown] for c, shown, stored in cities],
        "unlinked": [
            [us[k].id, us[k].name, round(float(of_unit[k])), town(t) if t >= 0 else ""] for k, t in unlinked
        ],
        "rollups": [[known.name[c], known.ids[c], len(ks)] for c, ks, _ in links.rollups],
        "problems": links.problems,
        "shared_names": dict(list(agree.shared_names(level).items())[:20]),
    }


ROWS = (
    ("units", lambda v: v["units"]),
    ("municipal units", lambda v: v["municipal"]),
    ("without a name", lambda v: v["without_a_name"]),
    ("people in a town", lambda v: _pct(v["people_in_a_town"])),
    ("people in no unit", lambda v: _pct(v["people_in_no_unit"])),
    ("people in two units", lambda v: _pct(v["people_in_two_units"])),
    ("people per unit (median)", lambda v: f"{v['people_per_unit']['p50']:,}"),
    ("units under 200 people", lambda v: v["units_under_200_people"]),
    ("linked to GeoNames", lambda v: _pct(v["linked"])),
    ("... of the people", lambda v: _pct(v["linked_people"])),
    ("rolled up to a city", lambda v: v["rolled_up"]),
    ("GeoNames towns named right", lambda v: _pct(v["geonames_seats"]["named_right"])),
)


def text(report, worst=25):
    """The report for a terminal."""
    levels, rows = report["levels"], list(ROWS)
    if any("agreement" in v for v in levels.values()):
        rows += [
            (f"places: {what}", lambda v, o=o: _pct(v["agreement"][o])) for o, what in agree.OUTCOMES.items()
        ]
        rows.append(("PLACES RIGHT (unit or city)", lambda v: _pct(right(v))))
    width = max(len(r[0]) for r in rows) + 2
    near = _pct(report["places"]["people_near_one"])
    lines = [
        f"{report['iso3']} ({report['status']}): {report['people']:,} people, "
        f"{report['geonames_towns']:,} GeoNames towns, {report['places']['count']:,} places near {near}",
        "".ljust(width) + "".join(n.rjust(12) for n in levels),
        *(label.ljust(width) + "".join(str(f(v)).rjust(12) for v in levels.values()) for label, f in rows),
    ]
    if "today" in report:
        lines.append(f"Today's packs are right for {_pct(report['today'])} of the same places.")
        lines.append(f"The record says town = {report['town'] or 'none'}; the places say {best(report)}.")
    if chosen := levels.get(report["town"]):
        lines += _details(chosen, worst)
    return "\n".join(lines)


def _details(v, worst):
    lines = [f"PROBLEM {p}" for p in v["problems"]]
    if "slivers_km2" in v:
        s = v["slivers_km2"]
        lines.append(
            f"Between neighbours: {s['overlap']} km² twice, {s['gap']} km² in no unit, of {s['of']:,}"
        )
    lines.append("\nRolled up: " + (", ".join(f"{n} ({c})" for n, _, c in v["rollups"]) or "nothing"))
    if v["misnamed"] or v["misnamed_cities"]:
        lines.append("\nShown under a name unlike the official one (people, unit | shown | town):")
        lines += [f"  {p:>10,}  {i} {n} | {s} | {t}" for i, n, s, t, p in v["misnamed"][: 2 * worst]]
        lines += [f"  city  {name} | {s} | {t}" for t, name, s in v["misnamed_cities"]]
    if v["unlinked_misnamed"]:
        big = sorted(v["unlinked_misnamed"], key=lambda x: -x[4])[:worst]
        more = "; ".join(f"{name} ({shown})" for _, name, shown, *_ in big)
        lines.append(f"\nNot linked, for the town's wrong name ({len(v['unlinked_misnamed'])}): {more}")
    if v["respelled"]:
        big = sorted(v["respelled"], key=lambda x: -x[4])[:worst]
        more = "; ".join(f"{shown} for {name}" for _, name, shown, *_ in big)
        lines.append(f"\nShown in another spelling ({len(v['respelled'])}): {more}")
    if v["shared_names"]:
        more = ", ".join(f"{n} ({c})" for n, c in v["shared_names"].items())
        lines.append(f"\nNames of several units (a mistake, or two places?): {more}")
    if v["suggested_detail"]:
        lines.append("\nPerhaps roll up (city: unit, its places, writing its own name / the city):")
        for city, us in v["suggested_detail"][:worst]:
            rows = "; ".join(f"{n} {c} {_pct(a)}/{_pct(b)}" for n, c, a, b in us[:8])
            lines.append(f"  {city}: {rows}" + (f"; and {len(us) - 8} more" if len(us) > 8 else ""))
    if v["suggested_spelling"]:
        more = [f"{a} -> {b}" for a, b in v["suggested_spelling"].items()]
        lines.append(f"\nPerhaps spell ({len(more)}): " + "; ".join(more[: 2 * worst]))
    if v["suggested_links"]:
        lines.append("\nPerhaps link (unit: town, its places, writing the unit's name / the town's):")
        for ident, (town, unit, name, n, a, b) in list(v["suggested_links"].items())[:worst]:
            lines.append(f"  {ident} {unit}: {name} {town}, {n} {_pct(a)}/{_pct(b)}")
    if "disagreements" in v:
        lines.append("\nBiggest disagreements (people, unit | written | why | point):")
        for p, u, t, o, la, lo in v["disagreements"][:worst]:
            lines.append(f"  {p:>10,}  {u or '-'} | {t} | {o} | {la}, {lo}")
    lines.append("\nBiggest unlinked units (people, unit, biggest town inside):")
    lines += [f"  {p:>10,}  {i} {n} ({t or 'none'})" for i, n, p, t in v["unlinked"][:worst]]
    lines.append(f"\nAmbiguous links ({len(v['ambiguous'])}):")
    lines += [f"  {i} {n} -> {t}, or {', '.join(o)}" for i, n, t, o in v["ambiguous"][:worst]]
    return lines


def right(level):
    return level["agreement"][agree.RIGHT] + level["agreement"][agree.CITY]


def best(report):
    """The level whose units (or their cities) are most often what people wrote."""
    scored = {n: right(v) for n, v in report["levels"].items() if "agreement" in v}
    return max(scored, key=lambda n: (scored[n], n)) if scored else ""


def _pct(x):
    return f"{100 * x:.1f}%"


def save(report, folder):
    path = Path(folder) / f"{report['iso3']}.check.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path
