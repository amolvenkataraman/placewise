"""Pooling along the region tree (docs/pack-planning.md, "Boundaries"): an item at least `own`
bytes is a pack of its own; smaller items are pooled at the lowest tree node where they add up
to `own` (or at the root), and a pool is packed into bins of at most `pool` bytes."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise

from .regions import ROOT


@dataclass(frozen=True)
class Item:
    """What the planner places: one unit, or a whole thin family (all its units) at its units'
    lowest common node."""

    node: str
    bytes: int
    key: str  # sorts items; unique within one placement
    units: tuple  # the Units it carries


def place(items, tree, thresholds, emit_root=True, in_key_order=False, previous=None):
    """(groups, rest): groups is a list of item lists, one per pack, in a deterministic order.
    With emit_root=False the root's pool is not emitted but returned as `rest`. `in_key_order`
    and `previous`: how pools are binned (bins)."""
    at = defaultdict(list)
    kids = defaultdict(set)
    for item in items:
        at[item.node].append(item)
        path = tree.path(item.node)
        for child, parent in pairwise(path):
            kids[parent].add(child)
    groups = []

    def visit(node):
        rest = []
        for item in sorted(at[node], key=_order):
            if item.bytes >= thresholds.own:
                groups.append([item])
            else:
                rest.append(item)
        for child in sorted(kids[node]):
            rest += visit(child)
        if not rest:
            return []
        if node == ROOT and not emit_root:
            return rest
        if node == ROOT or sum(i.bytes for i in rest) >= thresholds.own:
            groups.extend(bins(rest, thresholds.pool, in_key_order, previous))
            return []
        return rest

    return groups, visit(ROOT)


SLACK = 0.02  # a new key-ordered bin is filled to (1 - SLACK) of its capacity: room to grow
# a previous bin is kept up to (1 + KEEP_OVER) of its capacity: a names pool's measured size moves
# with its members (a search key several languages give is charged once among them), by up to 7%
# in the 2026.12 dry run, so a pool filled to the brim broke up again and again
KEEP_OVER = 0.10


def bins(items, capacity, in_key_order=False, previous=None):
    """Bins of at most `capacity` bytes each (an item bigger than that gets a bin of its own; a
    bin kept from `previous` up to (1 + KEEP_OVER) of it), in the order they were opened (key
    order with `in_key_order`), their items sorted by key.

    By default first-fit decreasing: the fewest bins, but which items share one turns on their
    exact sizes. `in_key_order`: consecutive keys, each new bin filled to (1 - SLACK) of
    `capacity` (unless that would take more bins); and `previous` ({key: the bin it was in last
    time}) keeps every earlier bin whose items are all here and fit (1 + KEEP_OVER) of
    `capacity`, binning only the rest anew, unless that takes more bins than binning them all
    anew. The names packs'
    units are measured against the previous plan (packbuild.localnames units --plan), so their
    sizes move a little every round: with first-fit decreasing, or bins filled to the brim, the
    -misc pools traded languages every round and the plan never settled."""
    if in_key_order:
        items = sorted(items, key=lambda i: i.key)
        fresh = _consecutive(items, capacity * (1 - SLACK))
        if len(brim := _consecutive(items, capacity)) < len(fresh):  # the slack only when free
            fresh = brim
        kept, keys = [], {i.key for i in items}
        before = defaultdict(list)
        for item in items:
            if (b := (previous or {}).get(item.key)) is not None:
                before[b].append(item)
        for b, members in before.items():
            whole = all(k in keys for k, b2 in previous.items() if b2 == b)
            if whole and sum(i.bytes for i in members) <= capacity * (1 + KEEP_OVER):
                kept.append(members)
        taken = {i.key for b in kept for i in b}
        rest = [i for i in items if i.key not in taken]
        again = kept + min(_consecutive(rest, capacity * (1 - SLACK)), _consecutive(rest, capacity), key=len)
        # the earlier bins only while they cost no more bins than binning afresh
        return sorted(again if kept and len(again) <= len(fresh) else fresh, key=lambda b: b[0].key)
    opened = []
    for item in sorted(items, key=_order):
        for b in opened:
            if b[1] + item.bytes <= capacity:
                b[0].append(item)
                b[1] += item.bytes
                break
        else:
            opened.append([[item], item.bytes])
    return [sorted(b[0], key=lambda i: i.key) for b in opened]


def _consecutive(items, fill):
    """`items` (in key order) in bins of consecutive items, each filled to `fill` bytes."""
    opened = []
    for item in items:
        if opened and opened[-1][1] + item.bytes <= fill:
            opened[-1][0].append(item)
            opened[-1][1] += item.bytes
        else:
            opened.append([[item], item.bytes])
    return [b[0] for b in opened]


def _order(item):
    return (-item.bytes, item.key)
