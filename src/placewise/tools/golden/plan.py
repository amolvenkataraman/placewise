"""Which queries the corpus asks, in order: a plan of (op, set, params, items) entries.

Reverse lookups (items are (lat, lon) points):
- `e2e`: each point by `lookup`, then by `lookup_many` with and without `near`, then under every
  worldview the world pack knows;
- `edges`, `borders`: `lookup_many`;
- `disputed`: `lookup_many` by default and under every worldview;
- `uniform`: `lookup_many`, last (it is most of the corpus).

Search (items are (text, options) pairs), set `search`: `find` for each search-quality case, and
`suggest` for every prefix of each case's text (with its options).
"""

from placewise.tools.golden import points
from placewise.tools.golden.corpus import read

SETS = ("e2e", "edges", "borders", "disputed", "search", "uniform")


def build(packs, e2e_dir, *, sets=SETS, uniform=1_000_000, seed=20261215, borders=70_000, disputed=1000):
    """The plan for these packs; `borders` and `disputed` count samples (each makes three points)."""
    by_name = {_pack_name(p): p for p in packs}
    world = by_name["world"]
    views = points.worldview_codes(world)
    plan = []
    if "e2e" in sets:
        e2e = points.e2e_points(e2e_dir)
        plan += [
            ("lookup", "e2e", {}, e2e),
            ("lookup_many", "e2e", {}, e2e),
            ("lookup_many", "e2e", {"near": False}, e2e),
            *(("lookup_many", "e2e", {"worldview": v}, e2e) for v in views),
        ]
    if "edges" in sets:
        plan.append(("lookup_many", "edges", {}, points.edge_points()))
    if "borders" in sets:
        found = []
        for pack, layer, share in points.BORDER_LAYERS:
            if pack in by_name:
                found += points.ring_samples(by_name[pack] / layer, round(borders * share))
        plan.append(("lookup_many", "borders", {}, found))
    if "disputed" in sets:
        found = points.ring_samples(world / points.DISPUTED_LAYER[1], disputed)
        plan.append(("lookup_many", "disputed", {}, found))
        plan += [("lookup_many", "disputed", {"worldview": v}, found) for v in views]
    if "search" in sets:
        cases = points.search_cases(e2e_dir)
        plan.append(("find", "search", {}, cases))
        plan.append(("suggest", "search", {}, prefixes(cases)))
    if "uniform" in sets and uniform:
        plan.append(("lookup_many", "uniform", {}, points.uniform_points(uniform, seed)))
    return plan


def _pack_name(path):
    from placewise.store.paths import parse_pack_dir

    return parse_pack_dir(path.name)[0]


def prefixes(cases):
    """Every prefix of each case's text, with the case's options, deduplicated in order."""
    seen, found = set(), []
    for text, options in cases:
        for end in range(1, len(text) + 1):
            key = (text[:end], tuple(sorted((k, str(v)) for k, v in options.items())))
            if key not in seen:
                seen.add(key)
                found.append((text[:end], options))
    return found


def from_corpus(path):
    """The plan that asks exactly the queries of an existing corpus, in its order."""
    _header, records = read(path)
    plan = []
    for query, _answer in records:
        op, name = query["op"], query["set"]
        if op in ("find", "suggest"):
            params, item = {}, (query["text"], query["options"])
        else:
            params = {k: v for k, v in query.items() if k not in ("op", "set", "lat", "lon")}
            item = (query["lat"], query["lon"])
        if plan and plan[-1][:3] == (op, name, params):
            plan[-1][3].append(item)
        else:
            plan.append((op, name, params, [item]))
    return plan
