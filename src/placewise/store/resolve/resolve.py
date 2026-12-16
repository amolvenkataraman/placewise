"""resolve(index, preferences, installed) -> the ordered pack set (docs/pack-planning.md, "Resolver").

A pure function: no I/O, no clock, no randomness, and every output sorted, so the same inputs give
the same resolution on every platform. It is the reference the Rust `placewise-store` port is held
to. How each pack is kept once installed (compressed or inflated) is the storage policy's choice,
not the resolver's: a resolution carries both sizes."""

from collections import defaultdict
from dataclasses import dataclass

from .errors import MixedVersionError, ResolveError
from .index import COVERS_WORLD, NAMES, WORLDVIEW, Index, parse_index
from .preferences import DE_FACTO, LOCAL, Preferences, code_overlap, describe, tag_matches, touches

DOWNLOAD, KEEP, REPLACE = "download", "keep", "replace"


@dataclass(frozen=True)
class Choice:
    name: str
    kind: str
    size_bytes: int
    installed_bytes: int
    head_bytes: int
    action: str  # download, keep (installed at this version) or replace (installed at another)
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Gap:
    """Something asked for that no pack provides; `note` says what answers instead."""

    what: str  # kind, language or worldview
    value: str
    region: str
    note: str


@dataclass(frozen=True)
class Resolution:
    version: str
    packs: tuple[Choice, ...]  # what the preferences need, dependencies first
    optional: tuple[Choice, ...]  # fallbacks: consulted when a pack has no answer; the caller decides
    gaps: tuple[Gap, ...]
    stale: tuple[tuple[str, str], ...]  # installed packs of another version outside the set

    @property
    def download_bytes(self):
        return sum(c.size_bytes for c in self.packs if c.action != KEEP)

    @property
    def installed_bytes(self):
        return sum(c.installed_bytes for c in self.packs)


def resolve(index, preferences=None, installed=None, allow_replace=True):
    """`index`: the parsed index-v3.json document. `installed`: pack name -> version on disk.
    With allow_replace=False (a locked store, which may not download), a set that would mix
    versions is refused with MixedVersionError instead of planning replacements."""
    idx = parse_index(index)
    prefs = preferences or Preferences.make()
    if not prefs.share_alike:  # share-alike packs are opt-in: without it, as if not listed
        idx = Index(idx.version, {n: p for n, p in idx.packs.items() if not p.share_alike})
    installed = dict(installed or {})
    why = defaultdict(set)
    gaps = []
    _location(idx, prefs, why, gaps)
    _close(idx, why)
    _refs(idx, prefs, why, gaps, WORLDVIEW, _view_wishes(prefs))
    _refs(idx, prefs, why, gaps, NAMES, _language_wishes(idx, prefs, why))
    _close(idx, why)
    gaps += _view_gaps(idx, prefs, why)
    optional = defaultdict(set)
    for name in sorted(why):
        for fb in idx.packs[name].fallback:
            if fb not in why:
                optional[fb].add(f"fallback of {name}")
    _close(idx, optional, exclude=why)
    choices = _choices(idx, why, installed)
    stale = tuple(sorted((n, v) for n, v in installed.items() if n not in why and v != idx.version))
    if not allow_replace and (stale or any(c.action == REPLACE for c in choices)):
        mixed = sorted({*(c.name for c in choices if c.action == REPLACE), *(n for n, _ in stale)})
        raise MixedVersionError(
            f"installed pack(s) {', '.join(mixed)} are not version {idx.version}; packs of two data "
            "releases can't be used together, and this store may not replace them"
        )
    return Resolution(
        idx.version, choices, _choices(idx, optional, installed), tuple(sorted(gaps, key=_gap_key)), stale
    )


def _location(idx, prefs, why, gaps):
    """Every pack of a wanted kind that touches a wanted region; world-wide ones always."""
    for kind in prefs.kinds:
        packs = [p for p in idx.packs.values() if p.kind == kind]
        for pack in packs:
            if pack.worldwide:
                why[pack.name].add(f"{kind}: world-wide")
        for region in prefs.regions:
            hits = [p for p in packs if not p.worldwide and touches(p, region)]
            for pack in hits:
                why[pack.name].add(f"{kind}: covers {describe(region)}")
            if not hits and not any(p.worldwide for p in packs):
                gaps.append(Gap("kind", kind, describe(region), _instead(idx, why, region)))


def _instead(idx, why, region):
    world = sorted(n for n in why if idx.packs[n].worldwide and idx.packs[n].kind not in (NAMES, WORLDVIEW))
    if world:
        return f"no pack of this kind covers it; answers come from {', '.join(world)}"
    return "no pack of this kind covers it"


def _close(idx, chosen, exclude=frozenset()):
    """Add every pack `requires` reaches, transitively."""
    todo = sorted(chosen)
    while todo:
        name = todo.pop()
        for dep in idx.packs[name].requires:
            if dep in exclude:
                continue
            if dep not in chosen:
                todo.append(dep)
            chosen[dep].add(f"required by {name}")


def _view_wishes(prefs):
    regions = prefs.regions or (COVERS_WORLD,)
    return [(v, r) for v in prefs.worldviews if v != DE_FACTO for r in regions]


def _language_wishes(idx, prefs, why):
    """(tag, region) pairs: every requested language over every region, and each operator
    override over the regions it overlaps."""
    regions = prefs.regions or (COVERS_WORLD,)
    wishes = [(t, r) for t in prefs.languages if t != LOCAL for r in regions]
    touched = {c for n in why if not idx.packs[n].worldwide for c in idx.packs[n].covers}
    for scope, tags in prefs.region_languages:
        relevant = any(
            code_overlap(scope, r) if isinstance(r, str) else any(code_overlap(scope, c) for c in touched)
            for r in regions
        )
        if relevant:
            wishes += [(t, scope) for t in tags if t != LOCAL]
    return sorted(set(wishes), key=lambda w: (w[0], describe(w[1])))


def _refs(idx, prefs, why, gaps, kind, wishes):
    """Names (or worldview) packs that answer a wish and whose `requires` (their targets) are all
    chosen already: they add to location packs, never pull new ones in."""
    packs = [p for p in idx.packs.values() if p.kind == kind]
    for value, region in wishes:
        label = "names" if kind == NAMES else "worldview"
        for pack in packs:
            have = pack.languages if kind == NAMES else pack.worldviews
            if not any(tag_matches(h, value) if kind == NAMES else h == value for h in have):
                continue
            if not touches(pack, region):
                continue
            if missing := [r for r in pack.requires if r not in why]:
                gaps.append(
                    Gap(label, value, describe(region), f"{pack.name} needs {', '.join(missing)}, not chosen")
                )
                continue
            why[pack.name].add(f"{label} {value} for {describe(region)}")
        if kind == NAMES and not _named(idx, why, value):
            gaps.append(
                Gap(
                    "language",
                    value,
                    describe(region),
                    "no pack has it; names fall back to local and English",
                )
            )


def _named(idx, why, tag):
    return any(tag_matches(h, tag) for n in why for h in idx.packs[n].languages)


def _view_gaps(idx, prefs, why):
    carried = {v for n in why for v in idx.packs[n].worldviews}
    return [
        Gap("worldview", v, COVERS_WORLD, "no chosen pack carries it; answers follow de facto")
        for v in prefs.worldviews
        if v != DE_FACTO and v not in carried
    ]


def _choices(idx, chosen, installed):
    """Dependencies first (Kahn's algorithm over `requires` inside the set), ties broken by class
    (location, worldview, names), then world-wide before regional, then name."""
    waiting = {n: {d for d in idx.packs[n].requires if d in chosen} for n in chosen}
    out = []
    while waiting:
        ready = sorted((n for n, deps in waiting.items() if not deps), key=lambda n: _tie(idx.packs[n]))
        if not ready:
            raise ResolveError(f"requires form a cycle among: {', '.join(sorted(waiting))}")
        name = ready[0]
        del waiting[name]
        for deps in waiting.values():
            deps.discard(name)
        pack = idx.packs[name]
        have = installed.get(name)
        action = DOWNLOAD if have is None else KEEP if have == idx.version else REPLACE
        out.append(
            Choice(
                name,
                pack.kind,
                pack.size_bytes,
                pack.installed_bytes,
                pack.head_bytes,
                action,
                tuple(sorted(chosen[name])),
            )
        )
    return tuple(out)


def _tie(pack):
    return (pack.rank, not pack.worldwide, pack.name)


def _gap_key(gap):
    return (gap.what, gap.value, gap.region, gap.note)
