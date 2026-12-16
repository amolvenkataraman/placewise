"""Names units measured for the planner (docs/pack-planning.md, "Names"): what each unit adds to the
names pack it will be written into, search index included.

A unit alone is too small to measure: written as a pack of its own, a few names cost their
sections' framing and compress worse than they do among their language's other names, and a
unit's share of the search index isn't written at all. So each **family** (a target pack's names
in one language key, the planner's family) is written once as a names pack, with its search index
when the target packs are given (`search_from`, as `localnames packs --search-from` writes them),
and its sections' stored and raw bytes are shared out among its units: the names sections by the
bytes of each unit's entries, the search sections by the index entries each unit's names give
(packbuild.searchnames.names_pack_sections' `counts`; a key several languages give is shared
among them, so a country named in 500 languages charges each its own keys, not the 500 languages'
together). Families too thin for a pack of their own (under the planner's names `own`) are pooled
by the planner, so they are written again, together with the other thin families of their target,
and shared out from that pool. A pack's fixed bytes (its header, directory and manifest) are not
a unit's: the planner adds them once per names pack (`NAMES_PACK_BYTES`, packbuild.planner.units).
"""

import json
import logging
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ...pack3 import names as nm
from ...planner.units import Policy
from . import packs

log = logging.getLogger("packbuild.localnames")
ENTRY_BYTES = 8  # an entry's fixed columns (tag, kind, source, text offset), for sharing out


def families(units):
    """{(target pack, language): [unit ids]} of gathered units."""
    out = defaultdict(list)
    for uid, (target, lang, _, _) in sorted(units.items()):
        out[(target.split("/")[0], lang)].append(uid)
    return out


def _share(total, weights):
    """`total` shared out in proportion to `weights` (whole numbers summing to `total`: largest
    remainders)."""
    s = sum(weights)
    if not s:
        weights, s = [1] * len(weights), len(weights)
    exact = [total * w / s for w in weights]
    out = [int(x) for x in exact]
    for i in sorted(range(len(out)), key=lambda i: out[i] - exact[i])[: total - sum(out)]:
        out[i] += 1
    return out


def _names_weight(layers):
    return sum(
        len(text.encode("utf-8")) + ENTRY_BYTES
        for table in layers.values()
        for _, entries in table.values()
        for _, text, _, _ in entries
    )


def _search_weight(layers, counts):
    """The index entries a unit's names give (`counts`, names_pack_sections')."""
    return sum(
        counts.get((layer, ident, tag), 0)
        for layer, table in layers.items()
        for ident, (_, entries) in table.items()
        for tag in {e[0] for e in entries}
    )


def measure_family(uids, units, version, tmp, target=None):
    """The planner units of one family's `uids`, measured by writing the family as a names pack
    (with its search index over `target`, a packbuild.searchnames.Target, when given)."""
    tpack, layers = packs.merged(units[u] for u in uids)
    enc, sections = packs._sections(layers)
    counts = {}
    if target is not None:
        _, extra = packs._search(target, layers, counts=counts)
        sections.update(extra)
    manifest = packs._manifest(
        "unit", version, enc, covers=["*"], requires=[], targets=dict.fromkeys(layers, tpack), decisions={}
    )
    path = Path(tmp) / f"{abs(hash(tuple(uids)))}.pw"
    report = packs._write(manifest, sections, path)
    path.unlink()
    parts = {"names": [0, 0], "search": [0, 0]}
    for s in report["sections"]:
        if s["name"] != "manifest":
            part = parts["search" if s["name"].startswith("search/") else "names"]
            part[0] += s["stored_bytes"]
            part[1] += s["raw_bytes"]
    w_names = [_names_weight(units[u][3]) for u in uids]
    w_search = [_search_weight(units[u][3], counts) for u in uids]
    shares = [
        _share(parts[part][i], w) for part, w in (("names", w_names), ("search", w_search)) for i in (0, 1)
    ]
    out = []
    for k, uid in enumerate(uids):
        target_unit, lang, country, unit_layers = units[uid]
        unit_enc = nm.Encoder()
        for layer, table in sorted(unit_layers.items()):
            unit_enc.add(layer, table)
        out.append(
            {
                "id": uid,
                "kind": packs.KIND,
                "region": country,
                "bytes": shares[0][k] + shares[2][k],
                "installed_bytes": shares[1][k] + shares[3][k],
                "language": lang,
                "target": target_unit,
                "layers": sorted(unit_layers),
                "features": sum(len(t) for t in unit_layers.values()),
                "languages": dict(sorted(unit_enc.counts.items())),
                "sources": nm.attributed(unit_enc.sources),
                "provenance": "measured",
                "notes": "measured: its share of the names pack written with it, search index "
                + ("included" if target is not None else "left out")
                + " (packbuild.localnames.ship.measure)",
            }
        )
    return out


def write_units(names_path, index_path, out, threads=4, search_from=None, thin=None):
    """Measure every names unit into `out` (a JSON list for `planner estimate --names`); returns how
    many. `search_from`: the target packs as schema-2 directories (`<name>-<version>`), whose
    search indexes the names packs will carry; without it the index is left out of the sizes.
    `thin`: the bytes under which a family is pooled with others (the planner's names `own`)."""
    from packbuild.searchnames import Target

    thin = Policy().names.own if thin is None else thin
    version, covers = packs._covers(index_path)
    units = packs.gather(names_path, covers)
    fams = families(units)
    log.info("%d names units in %d families", len(units), len(fams))
    targets = {}
    if search_from is not None:
        for tpack in sorted({t for t, _ in fams}):
            targets[tpack] = Target(Path(search_from) / f"{tpack}-{version}")

    with tempfile.TemporaryDirectory(dir=Path(out).parent) as tmp, ThreadPoolExecutor(threads) as pool:

        def run(item):
            (tpack, _), uids = item
            return measure_family(uids, units, version, tmp, targets.get(tpack))

        # big families first, so one doesn't finish alone at the end
        work = sorted(fams.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        found = dict(zip((k for k, _ in work), pool.map(run, work), strict=True))
        # thin families share a pack with the other thin families of their target (the
        # planner's pools): measured apart, each would pay for framing and compression the pool
        # shares, so they are measured again together
        pools = defaultdict(list)
        for (tpack, lang), measured in sorted(found.items()):
            if sum(u["bytes"] for u in measured) < thin:
                pools[tpack] += fams[(tpack, lang)]
                del found[(tpack, lang)]
        pooled = pool.map(run, [((t, None), us) for t, us in pools.items()])
        for tpack, measured in zip(pools, pooled, strict=True):
            found[(tpack, None)] = measured
    measured = sorted((u for us in found.values() for u in us), key=lambda u: u["id"])
    Path(out).write_text(json.dumps(measured, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(measured)
