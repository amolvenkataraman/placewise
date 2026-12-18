"""The pack planner (docs/pack-planning.md): units in, packs out, under the release asset budget.

Location units are placed first, one family (kind, name suffix, share-alike) at a time. Names and
worldview units are then placed per (target pack, language or view, share-alike), so a names pack
refers to exactly one location pack; whole families too thin for a pack of their own are pooled
across languages (or views) along the region tree."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from placewise.constants.packs import NAME_PATTERN, SHARE_ALIKE_SUFFIX

from .place import Item, bins, place
from .regions import ROOT, default_tree, scope_name
from .units import LOCATION, NAMES, NAMES_PACK_BYTES, WORLDVIEW, PlanError, Policy

_CLASS_RANK = {LOCATION: 0, WORLDVIEW: 1, NAMES: 2}
_MULTI = "*"  # the family of a pack pooling several languages or views


class BudgetError(PlanError):
    """The plan needs more release assets than the budget allows."""


@dataclass(frozen=True)
class PlannedPack:
    name: str
    kind: str
    cls: str
    family: str  # location: the name suffix; names: the language; worldview: the view; "*": several
    scope: str  # the region-tree node the pack's units share
    units: tuple[str, ...]
    covers: tuple[str, ...]
    bytes: int
    installed_bytes: int
    features: int
    languages: tuple[tuple[str, int], ...]
    worldviews: tuple[str, ...]
    requires: tuple[str, ...]
    fallback: tuple[str, ...]
    targets: tuple[tuple[str, str], ...]  # layer -> pack
    sources: tuple[str, ...]
    share_alike: bool
    bbox: tuple[float, float, float, float] | None
    provenance: tuple[tuple[str, int], ...]  # provenance -> bytes


@dataclass(frozen=True)
class Plan:
    version: str
    policy: Policy
    packs: tuple[PlannedPack, ...]  # dependencies first

    @property
    def assets(self):
        return len(self.packs) + len(self.policy.extra_assets)

    def pack_of(self, unit_id):
        return next(p.name for p in self.packs if unit_id in p.units)


def plan(version, units, policy=None, tree=None, check_budget=True, previous=None):
    """`previous`: the last plan's {pack name: its unit ids} (plan-<version>.json's packs). Names
    and worldview pools it made are kept while they still fit (place.bins), so replanning with
    units measured against that plan settles."""
    policy = policy or Policy()
    policy.check()
    tree = tree or default_tree()
    by_id = _index(units)
    drafts = _place_location(units, policy, tree)
    pack_of = _name(drafts, tree, {})
    was = {u: name for name, ids in (previous or {}).items() for u in ids}
    later = _place_refs(units, policy, tree, pack_of, NAMES, was) + _place_refs(
        units, policy, tree, pack_of, WORLDVIEW, was
    )
    pack_scope = {pack_of[d["units"][0].id]: d["scope"] for d in drafts}
    pack_of.update(_name(later, tree, pack_scope, taken=set(pack_of.values())))
    packs = [_record(d, pack_of, by_id) for d in drafts + later]
    result = Plan(version, policy, _ordered(packs))
    if too_big := [p.name for p in packs if p.bytes > policy.max_asset_bytes]:
        raise PlanError(f"pack(s) over GitHub's per-asset limit: {', '.join(too_big)}")
    if check_budget and result.assets > policy.budget:
        raise BudgetError(_over_budget(result, units, tree))
    return result


def _index(units):
    by_id = {}
    for unit in units:
        if unit.id in by_id:
            raise PlanError(f"unit {unit.id!r} given twice")
        by_id[unit.id] = unit
    for unit in units:
        refs = (*unit.requires, *unit.fallback, *((unit.target,) if unit.target else ()))
        if missing := [r for r in refs if r not in by_id]:
            raise PlanError(f"unit {unit.id!r} refers to unknown unit(s) {', '.join(missing)}")
        if unit.target and by_id[unit.target].cls != LOCATION:
            raise PlanError(f"unit {unit.id!r}: its target {unit.target!r} is not a location unit")
    return by_id


def _item(unit):
    return Item(unit.region, unit.bytes, unit.id, (unit,))


def _draft(cls, kind, family, sa, group, tree, target=None):
    units = tuple(sorted((u for item in group for u in item.units), key=lambda u: u.id))
    scope = tree.lca(u.region for u in units)
    return {
        "cls": cls,
        "kind": kind,
        "family": family,
        "sa": sa,
        "units": units,
        "scope": scope,
        "target": target,
    }


def _place_location(units, policy, tree):
    families = defaultdict(list)
    for unit in units:
        if unit.cls == LOCATION:
            families[(unit.kind, unit.family, unit.share_alike)].append(unit)
    drafts = []
    for (kind, family, sa), members in sorted(families.items()):
        groups, _ = place([_item(u) for u in members], tree, policy.location)
        drafts += [_draft(LOCATION, kind, family, sa, g, tree) for g in groups]
    return drafts


def _place_refs(units, policy, tree, pack_of, cls, was):
    """Names or worldview units: one family per (target pack, language or view, share-alike);
    families too small for a pack of their own pooled per (target pack, share-alike)."""
    thresholds = policy.thresholds(cls)
    kind = "names" if cls == NAMES else "worldview"
    families = defaultdict(list)
    for unit in units:
        if unit.cls == cls:
            label = unit.language if cls == NAMES else unit.worldview
            families[(pack_of[unit.target], label, unit.share_alike)].append(unit)
    drafts, thin = [], defaultdict(list)
    for (target, label, sa), members in sorted(families.items()):
        items = [_item(u) for u in members]
        total = sum(u.bytes for u in members)
        if total < thresholds.own:  # thin: pooled with other thin languages (views) below
            node = tree.lca(u.region for u in members)
            thin[(target, sa)].append(Item(node, total, label, tuple(members)))
            continue
        # one language (view) over its target's whole extent, unless the last plan split it: its
        # parts measure smaller than the whole they would make (a whole pack's search index shares
        # less), so whole and split would trade places every round
        split_before = len({was.get(u.id) for u in members} - {None}) > 1
        if total <= thresholds.pool and not split_before:
            drafts.append(_draft(cls, kind, label, sa, items, tree, target))
            continue
        prev = _previous(items, was)
        groups, rest = place(items, tree, thresholds, emit_root=False, in_key_order=True, previous=prev)
        groups += bins(rest, thresholds.pool, in_key_order=True, previous=prev) if rest else []
        drafts += [_draft(cls, kind, label, sa, g, tree, target) for g in groups]
    for (target, sa), items in sorted(thin.items()):
        # in key order and kept from the last plan (place.bins): a language's units are measured
        # against that plan, so binning by size alone would trade languages between the -misc
        # pools every round
        groups, _ = place(items, tree, thresholds, in_key_order=True, previous=_previous(items, was))
        for g in groups:
            family = g[0].key if len(g) == 1 else _MULTI
            drafts.append(_draft(cls, kind, family, sa, g, tree, target))
    return drafts


def _previous(items, was):
    """{item key: the pack all its units were in last time}, for the items wholly in one."""
    out = {}
    for item in items:
        packs = {was.get(u.id) for u in item.units}
        if len(packs) == 1 and None not in packs:
            out[item.key] = packs.pop()
    return out


def _name(drafts, tree, pack_scope, taken=frozenset()):
    """Name every draft, numbering drafts that would share a name; unit id -> pack name."""
    for d in drafts:
        d["name"] = _base_name(d, tree, pack_scope)
    counts = Counter(d["name"] for d in drafts)
    seen = Counter()
    for d in sorted(drafts, key=lambda d: (d["name"], d["units"][0].id)):
        if counts[d["name"]] > 1:
            seen[d["name"]] += 1
            d["name"] = f"{d['name']}-{seen[d['name']]}"
    names = [d["name"] for d in drafts]
    if clash := sorted({n for n in names if names.count(n) > 1 or n in taken}):
        raise PlanError(f"pack name(s) planned twice: {', '.join(clash)}")
    if bad := [n for n in names if not re.fullmatch(NAME_PATTERN, n)]:
        raise PlanError(f"pack name(s) not portable: {', '.join(bad)}")
    return {u.id: d["name"] for d in drafts for u in d["units"]}


def _base_name(d, tree, pack_scope):
    sa = SHARE_ALIKE_SUFFIX if d["sa"] else ""
    scope = d["scope"]
    if d["cls"] == LOCATION:
        suffix = d["family"] or ("country" if d["kind"] == "country" and scope == ROOT else "")
        return f"{scope_name(scope)}{'-' + suffix if suffix else ''}{sa}"
    what = "names" if d["cls"] == NAMES else "view"
    label = ("misc" if what == "names" else "views") if d["family"] == _MULTI else d["family"].lower()
    name = f"{d['target']}-{what}-{label}"
    if not tree.contains(scope, pack_scope[d["target"]]):  # narrower than its target: say where
        name += f"-{scope_name(scope)}"
    return name + sa


def _record(d, pack_of, by_id):
    units = d["units"]
    own = pack_of[units[0].id]
    requires = {pack_of[r] for u in units for r in u.requires} | ({d["target"]} if d["target"] else set())
    requires.discard(own)
    fallback = [pack_of[f] for u in units for f in u.fallback]
    fallback = [f for f in dict.fromkeys(fallback) if f != own and f not in requires]
    regions = {u.region for u in units}
    # a subdivision says nothing its country doesn't
    covers = (
        (ROOT,)
        if ROOT in regions
        else tuple(sorted(r for r in regions if r.split("-")[0] not in regions - {r}))
    )
    languages, provenance = Counter(), Counter()
    for u in units:
        languages.update(dict(u.languages) or ({u.language: u.features} if u.language else {}))
        provenance[u.provenance] += u.bytes
    targets = sorted({(layer, d["target"]) for u in units for layer in u.layers}) if d["target"] else []
    # a names unit is measured as its share of its language's sections: the pack's own bytes once
    own_bytes = NAMES_PACK_BYTES if d["cls"] == NAMES and units[0].provenance == "measured" else 0
    views = {v for u in units for v in u.worldviews} | {u.worldview for u in units if u.worldview}
    return PlannedPack(
        name=own,
        kind=d["kind"],
        cls=d["cls"],
        family=d["family"],
        scope=d["scope"],
        units=tuple(u.id for u in units),
        covers=covers,
        bytes=sum(u.bytes for u in units) + own_bytes,
        installed_bytes=sum(u.installed_bytes for u in units) + own_bytes,
        features=sum(u.features for u in units),
        languages=tuple(sorted(languages.items())),
        worldviews=tuple(sorted(views)),
        requires=tuple(sorted(requires)),
        fallback=tuple(fallback),
        targets=tuple(targets),
        sources=tuple(sorted({s for u in units for s in u.sources})),
        share_alike=d["sa"],
        bbox=_bbox(units),
        provenance=tuple(sorted(provenance.items())),
    )


def _bbox(units):
    boxes = [u.bbox for u in units]
    if not boxes or any(b is None for b in boxes):
        return None
    south, north = min(b[0] for b in boxes), max(b[2] for b in boxes)
    if any(b[1] > b[3] for b in boxes):  # one crosses the antimeridian: keep every longitude
        return (south, -180.0, north, 180.0)
    return (south, min(b[1] for b in boxes), north, max(b[3] for b in boxes))


def _ordered(packs):
    """Dependencies first (Kahn's algorithm), ties by class (location, worldview, names), then
    world-wide before regional, then name;
    a cycle in `requires` is an error."""
    by_name = {p.name: p for p in packs}
    waiting = {p.name: set(p.requires) for p in packs}
    out = []
    while waiting:
        ready = sorted(
            (n for n, deps in waiting.items() if not deps),
            key=lambda n: (_CLASS_RANK[by_name[n].cls], by_name[n].scope != ROOT, n),
        )
        if not ready:
            raise PlanError(f"requires form a cycle among: {', '.join(sorted(waiting))}")
        name = ready[0]
        out.append(by_name[name])
        del waiting[name]
        for deps in waiting.values():
            deps.discard(name)
    return tuple(out)


def _over_budget(result, units, tree):
    budget = result.policy.budget
    per_family = Counter(f"{p.cls}:{p.kind}:{p.family}" for p in result.packs)
    top = ", ".join(f"{k} {n}" for k, n in per_family.most_common(5))
    hint = "no threshold scaling up to 64x fits"
    for factor in (2, 4, 8, 16, 32, 64):
        trial = plan(result.version, units, result.policy.scaled(factor), tree, check_budget=False)
        if trial.assets <= budget:
            hint = f"scaling every threshold {factor}x would give {trial.assets} assets"
            break
    return (
        f"{result.assets} release assets over the budget of {budget} ({len(result.packs)} packs, "
        f"{len(result.policy.extra_assets)} other assets). "
        f"Most packs: {top}. {hint}."
    )
