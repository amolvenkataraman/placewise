"""Which GeoNames town each unit is: one unit, one town.

A town is a candidate for the unit it lies in, and for one whose border it lies within NEAR_KM of
(points are often a little off). Candidates are taken in this order, each town and each unit once:

1. `name`: inside, and the town's own name is one of the unit's;
2. `near`: the same, just outside (Lima's point lies in Rímac, a district that is also an old name
   of Lima: Lima is the town of the district Lima);
3. `alias`: inside, and any of the town's names in any language is one of the unit's;
4. `near alias`: the same, just outside;
5. `spelling`: inside, and the names are alike (names.similarity);
6. `stem`: inside, and the names start alike, where the record gives the number of letters
   (`clean.stem`): a hromada is named by an adjective of its town, Yaltynska of Yalta.

Among a unit's candidates of one step the seat of a higher level wins, then the bigger town. A unit
without a candidate stays unlinked: its own name and id answer. The record's `links` decide what
this can't, and its `rollups` name the bigger city people say instead (Tokyo for its wards).
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from math import ceil

import numpy as np

from .. import record as rec
from . import one_town
from .names import FUZZY, QUALIFIED, key, script, similarity, unlike, without
from .towns import NEVER, SECTION

NEAR_KM = 5.0
STEPS = ("name", "near", "alias", "near alias", "spelling", "stem")
NAME, NEAR, ALIAS, SPELLING, STEM = 0, 1, 2, 4, 5  # an alias step is its own-name step + ALIAS
RIVAL = 0.5  # a second candidate with this share of the first one's people makes the link ambiguous


@dataclass
class Links:
    how: dict = field(default_factory=dict)  # unit number -> step, or "record"
    ambiguous: list = field(default_factory=list)  # (unit number, chosen town, other towns)
    unlinked: list = field(default_factory=list)  # (unit number, biggest town inside or -1)
    rollups: list = field(default_factory=list)  # (city town number, units, why)
    problems: list = field(default_factory=list)
    dropped: list = field(default_factory=list)  # (unit number, the wrong name, town): unlink_misnamed


def link(level, towns, doc):
    """Fill `geonames` and `city_geonames` of a Level's units; returns the Links report."""
    out = Links()
    index = towns.index()
    if words := [key(w) for w in doc.get("clean", {}).get("ignore", ())]:
        towns.keys = [without(keys, words) for keys in towns.keys]
        for unit in level.units:
            unit.keys = frozenset(without(unit.keys, words))
    inside = level.locate(towns.lat, towns.lon)
    pairs = _pairs(level, towns, inside, doc.get("clean", {}).get("stem", 0), words)
    used_units, used_towns = set(), set()
    unit_of = {u.id: k for k, u in enumerate(level.units)}
    for ident, target in doc.get("links", {}).items():
        if ident not in unit_of:
            if doc["town"] == level.name:
                out.problems.append(f"links: no unit {ident}")
            continue
        k = unit_of[ident]
        used_units.add(k)
        if not target:
            continue
        if target not in index:
            out.problems.append(f"links: {target} is not in world/cities in this country")
            continue
        level.units[k].geonames = target
        used_towns.add(index[target])
        out.how[k] = "record"
    by_unit = defaultdict(list)
    for step, _, _, _, t, k in pairs:
        by_unit[k].append((step, t))
        if k in used_units or t in used_towns:
            continue
        used_units.add(k)
        used_towns.add(t)
        level.units[k].geonames = towns.ids[t]
        out.how[k] = STEPS[step]
    if doc.get("clean", {}).get("accents_from_geonames"):
        _accents(level, towns, index)
    _review(out, level, towns, inside, by_unit, index)
    if doc.get("clean", {}).get("unlink_misnamed"):
        _unlink_misnamed(out, level, towns, doc["clean"].get("town_names", False))
    if doc["town"] == level.name:
        lost = sorted(set(doc.get("clean", {}).get("english", ())) - set(unit_of))
        out.problems += [f"clean.english: no unit {ident}" for ident in lost]
        _rollups(out, level, towns, inside, doc, index)
        one_town.keep(level, towns, doc, inside)
    if doc.get("clean", {}).get("town_names"):
        for unit in level.units:
            show_own(unit, towns, index, doc["clean"].get("english", ()))
    return out


def show_own(unit, towns, index, english=()):
    """Let a linked town show the unit's names first (`clean.town_names`). Where the world pack's English
    name is only a label ("Selçuk district"), or the record says it is wrong (`clean.english`: Karviná is
    "Fryštát"), the unit's own name is the English one too."""
    tagged = any(tag != "und" for tag in unit.names)
    unit.town_names = bool(tagged and unit.geonames and unit.geonames != unit.city_geonames)
    town = index.get(unit.geonames) if towns.english else None
    if not unit.town_names or town is None or "en" in unit.names or script(unit.name) != "LATIN":
        return
    given = towns.english[town]
    label = QUALIFIED.search(given) and unlike(given, (unit.name, *unit.names.values(), *unit.published))
    if label or unit.id in english:
        unit.names["en"] = unit.name


def _accents(level, towns, index):
    """Show a linked town's GeoNames spelling where the source's lost only its accents (Peru's file
    has "Jesus Maria"); the source's spelling stays an alias."""
    for unit in level.units:
        if unit.geonames in index and unit.name.isascii():
            better = towns.name[index[unit.geonames]]
            if better.isascii() or key(better) != key(unit.name) or better.count(" ") != unit.name.count(" "):
                continue
            old = unit.name
            unit.names = {tag: better if text == old else text for tag, text in unit.names.items()}
            unit.name = better
            unit.published = tuple(dict.fromkeys((*unit.published, old)))


def _pairs(level, towns, inside, stem=0, words=()):
    """Every (step, -likeness, -rank, -population, town, unit), best first."""
    out = []
    near = _near(level, towns)
    for t in range(len(towns)):
        if towns.kind[t] in NEVER:
            continue
        weight = (-towns.rank(t), -int(towns.population[t]), t)
        own = without({key(towns.name[t])}, words)
        k = int(inside[t])
        if k >= 0:
            unit = level.units[k]
            if towns.keys[t] & unit.keys:
                out.append((NAME if own & unit.keys else ALIAS, -1.0, *weight, k))
            else:
                like = max((similarity(a, b) for a in towns.keys[t] for b in unit.keys), default=0.0)
                if like >= FUZZY:
                    out.append((SPELLING, -like, *weight, k))
                elif stem and any(_starts(a, b, stem) for a in towns.keys[t] for b in unit.keys):
                    out.append((STEM, 0.0, *weight, k))
        if towns.kind[t] == SECTION:
            continue
        for k in near.get(t, ()):
            if towns.keys[t] & level.units[k].keys:
                own_name = own & level.units[k].keys
                out.append((NEAR if own_name else NEAR + ALIAS, -1.0, *weight, k))
    return sorted(out)


def _starts(town, unit, stem):
    """Whether two keys share their first `stem` letters and most of the town's."""
    return town[: max(stem, ceil(0.7 * len(town)))] == unit[: max(stem, ceil(0.7 * len(town)))]


def _near(level, towns):
    """{town: units whose border is within NEAR_KM and which don't hold it}."""
    pts, rows, _ = level.layer.near_boundary(towns.lat, towns.lon, NEAR_KM)
    held = set(zip(*(a.tolist() for a in level.every(towns.lat, towns.lon)), strict=True))
    out = defaultdict(set)
    for t, r in zip(np.asarray(pts).tolist(), np.asarray(rows).tolist(), strict=True):
        k = int(level.row_unit[r])
        if k >= 0 and (t, k) not in held:
            out[t].add(k)
    return {t: sorted(ks) for t, ks in out.items()}


def _review(out, level, towns, inside, by_unit, index):
    biggest = {}
    for t in range(len(towns)):
        k = int(inside[t])
        if k >= 0 and (k not in biggest or towns.population[t] > towns.population[biggest[k]]):
            biggest[k] = t
    for k, unit in enumerate(level.units):
        if not unit.municipal:
            continue
        if not unit.geonames:
            out.unlinked.append((k, biggest.get(k, -1)))
        elif out.how[k] != "record":
            chosen = index[unit.geonames]
            step = STEPS.index(out.how[k])
            others = [
                t
                for s, t in by_unit[k]
                if s == step and t != chosen and towns.population[t] >= RIVAL * towns.population[chosen] > 0
            ]
            if others:
                out.ambiguous.append((k, chosen, others))


def _rollups(out, level, towns, inside, doc, index):
    for rule in doc.get("rollups", ()):
        if "unit" in rule:
            continue  # city_units.fill
        if "city" in rule:
            units = [
                k
                for k, u in enumerate(level.units)
                if rec.matches(rule["where"], u.attributes.get(rule["where"]["column"], u.name))
            ]
            _roll(out, level, towns, index.get(rule["city"], -1), units, rule, rule["city"])
            continue
        groups, pattern = defaultdict(list), re.compile(rule.get("matches", "^(.+)$"))
        for k, u in enumerate(level.units):
            if m := pattern.search(u.attributes[rule["name"]]):
                groups[u.attributes[rule["by"]], (m[1] if pattern.groups else m[0])].append(k)
        for (_, name), units in sorted(groups.items()):
            _roll(out, level, towns, _city(towns, inside, set(units), name), units, rule, name)


def _city(towns, inside, units, name):
    """The town named `name` inside a group of units, the highest seat and then the biggest; -1."""
    want = key(name)
    found = [
        t
        for t in range(len(towns))
        if int(inside[t]) in units and want in towns.keys[t] and towns.kind[t] not in NEVER
    ]
    return max(found, key=lambda t: (towns.rank(t), int(towns.population[t]), -t), default=-1)


def _roll(out, level, towns, city, units, rule, what):
    if city < 0 and units and rule.get("optional"):
        return  # a group without a town of its name keeps its units' own names
    if city < 0 or not units:
        out.problems.append(f"rollups: {what}: " + ("no such town" if units else "no unit matches"))
        return
    own = set(rule.get("except", ()))
    if rule.get("unlinked"):  # a town in its own right (Ella) isn't its district's town (Badulla)
        units = [k for k in units if level.units[k].geonames in ("", towns.ids[city])]
    units = [k for k in units if level.units[k].id not in own]
    for k in units:
        level.units[k].city_geonames = towns.ids[city]
        if rule.get("as") == rec.AS_TOWN:
            level.units[k].geonames = towns.ids[city]
    out.rollups.append((city, units, rule.get("why", "")))


def summary(out):
    """How many units each step linked."""
    return dict(sorted(Counter(out.how.values()).items()))


def _unlink_misnamed(out, level, towns, town_names):
    """Drop the links that would show a wrong name; the record's own stay, and so does, where the
    unit's names are shown (`town_names`), one that only has a label ("Buca district")."""
    for k, shown, _, t in misnamed(out, level, towns)[0]:
        unit = level.units[k]
        plain = QUALIFIED.sub("", shown).strip()
        if town_names and plain and unlike(plain, (unit.name, *unit.names.values())) is False:
            continue
        if out.how[k] != "record":
            out.dropped.append((k, shown, t))
            out.how.pop(k)
            level.units[k].geonames = ""


def misnamed(links, level, towns):
    """Links whose town an answer would show under a name unlike the official one: [(unit number,
    the name shown, the official one, town)], and [(city, the name shown, its stored one)] for
    roll-ups. GeoNames has such mistakes: Lima's Miraflores is "san borja" in its Spanish names."""
    index, out = towns.index(), []
    for k, unit in enumerate(level.units):
        if unit.municipal and unit.geonames in index:
            t = index[unit.geonames]
            official = (unit.name, *unit.names.values(), *unit.published)
            english = towns.english[t] if towns.english else ""
            if unlike(towns.shown[t], official):
                out.append((k, towns.shown[t], unit.name, t))
            elif QUALIFIED.search(english) and unlike(english, official):
                out.append((k, english, unit.name, t))
    cities = [(c, towns.shown[c], towns.name[c]) for c, *_ in links.rollups]
    return out, [x for x in cities if unlike(x[1], (x[2],))]


def respelled(level, towns):
    """Links whose town an answer shows in another spelling than the official name, though it is the
    same name: [(unit number, the name shown, town)]. "Paranaque City" for Parañaque: a curated name
    in placewise-data puts that right and keeps the town's id and its names in other languages."""
    index, out = towns.index(), []
    for k, unit in enumerate(level.units):
        if unit.municipal and unit.geonames in index:
            t = index[unit.geonames]
            official = (unit.name, *unit.names.values())
            same_script = script(towns.shown[t]) in {script(o) for o in official}
            if same_script and towns.shown[t] not in official and not unlike(towns.shown[t], official):
                out.append((k, towns.shown[t], t))
    return out
