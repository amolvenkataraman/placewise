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


def place(items, tree, thresholds, emit_root=True):
    """(groups, rest): groups is a list of item lists, one per pack, in a deterministic order.
    With emit_root=False the root's pool is not emitted but returned as `rest`."""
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
            groups.extend(bins(rest, thresholds.pool))
            return []
        return rest

    return groups, visit(ROOT)


def bins(items, capacity):
    """First-fit decreasing: each bin holds at most `capacity` bytes (an item bigger than that
    gets a bin of its own). Bins in the order they were opened, their items sorted by key."""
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


def _order(item):
    return (-item.bytes, item.key)
