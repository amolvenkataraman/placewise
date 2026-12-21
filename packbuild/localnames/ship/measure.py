"""Names units measured for the planner (docs/pack-planning.md, "Names"): what each unit adds to the
names pack it will be written into, search index included.

A unit alone is too small to measure: written as a pack of its own, a few names cost their
sections' framing and compress worse than they do among their language's other names, and a
unit's share of the search index isn't written at all. So each **family** (a target pack's names
in one language key, the planner's family) is written once as a names pack, with its search index
when the target packs are given (`search_from`, as `localnames packs --search-from` writes them),
and its sections' stored and raw bytes are shared out among its units: the names sections by the
raw bytes of each unit's entries, the search sections by the raw index bytes each unit's names
give (packbuild.localnames.ship.search.names_pack_sections' `counts`; a key several languages give is shared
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
# an entry's raw bytes in a names pack's sections beside its text: fid 8, text offset 4, tag 2,
# kind 1, source 1, and the text's terminating zero
ENTRY_BYTES = 17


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
    """The raw index bytes a unit's names give (`counts`, names_pack_sections')."""
    return sum(
        counts.get((layer, ident, tag), 0)
        for layer, table in layers.items()
        for ident, (_, entries) in table.items()
        for tag in {e[0] for e in entries}
    )


def measure_family(uids, units, version, tmp, target=None, ratios=None):
    """(planner units, (names ratio, search ratio)) of `uids`, measured by writing them as one names
    pack (with its search index over `target`, a packbuild.localnames.ship.search.Target, when given). The
    raw bytes are shared out by the units' raw weights, the stored bytes by those weights times
    each unit's compression ratios (`ratios`: uid -> (names, search), stored over raw; None: the
    pack's own, alike for every unit). The ratios returned are the pack's."""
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
    own = tuple(parts[p][0] / parts[p][1] if parts[p][1] else 1.0 for p in ("names", "search"))
    raw = {"names": [_names_weight(units[u][3]) for u in uids]}
    raw["search"] = [_search_weight(units[u][3], counts) for u in uids]
    shares = []
    for k, part in enumerate(("names", "search")):
        ratio = [1.0 if ratios is None else ratios[u][k] for u in uids]
        shares.append(_share(parts[part][0], [w * r for w, r in zip(raw[part], ratio, strict=True)]))
        shares.append(_share(parts[part][1], raw[part]))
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
    return out, own


def write_units(names_path, index_path, out, threads=4, search_from=None, thin=None, plan=None):
    """Measure every names unit into `out` (a JSON list for `planner estimate --names`); returns how
    many. `search_from`: the target packs as schema-2 directories (`<name>-<version>`), whose
    search indexes the names packs will carry; without it the index is left out of the sizes.
    `thin`: the bytes under which a family is pooled with others (the planner's names `own`).
    `plan`: a plan file (plan-<version>.json) from these units: each of its names packs is written
    as planned and its units measured as their shares of it (`planned`)."""
    from packbuild.localnames.ship.search import Target

    thin = Policy().names.own if thin is None else thin
    version, covers = packs._covers(index_path)
    units = packs.gather(names_path, covers)
    fams = families(units)
    log.info("%d names units in %d families", len(units), len(fams))
    targets = {}
    if search_from is not None:
        for tpack in sorted({t for t, _ in fams}):
            targets[tpack] = Target(
                Path(search_from) / f"{tpack}-{version}", pw=packs.target_pw(index_path, tpack)
            )

    with tempfile.TemporaryDirectory(dir=Path(out).parent) as tmp, ThreadPoolExecutor(threads) as pool:

        def run(item, ratios=None):
            (tpack, _), uids = item
            return measure_family(uids, units, version, tmp, targets.get(tpack), ratios)

        def run_all(work, ratios=None):
            return pool.map(lambda item: run(item, ratios), work)

        alone = _alone(fams, run_all)
        ratios = {u: own for key, (_, own) in alone.items() for u in fams[key]}
        if plan is not None:
            found = planned(plan, units, version, lambda work: run_all(work, ratios))
        else:
            found = _pooled(alone, fams, thin, lambda work: run_all(work, ratios))
    measured = sorted((u for us, _ in found.values() for u in us), key=lambda u: u["id"])
    Path(out).write_text(json.dumps(measured, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(measured)


def _alone(fams, run):
    """{family: (units, ratios)}: each family measured as a pack of its own."""
    # big families first, so one doesn't finish alone at the end
    work = sorted(fams.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    return dict(zip((k for k, _ in work), run(work), strict=True))


def _pooled(alone, fams, thin, run):
    """{group: (units, ratios)}: the families measured alone, the thin ones pooled per target."""
    # thin families share a pack with the other thin families of their target (the planner's
    # pools): measured apart, each would pay for framing and compression the pool shares, so they
    # are measured again together, each keeping its own compression ratios (Thai text compresses
    # to a quarter, a pool's to a third)
    found, pools = dict(alone), defaultdict(list)
    for (tpack, lang), (measured, _) in sorted(alone.items()):
        if sum(u["bytes"] for u in measured) < thin:
            pools[tpack] += fams[(tpack, lang)]
            del found[(tpack, lang)]
    pooled = run([((t, None), us) for t, us in pools.items()])
    for tpack, measured in zip(pools, pooled, strict=True):
        found[(tpack, None)] = measured
    return found


def planned(plan_path, units, version, run):
    """{pack: (units, ratios)}: every names pack of the plan at `plan_path` written as planned, its
    units its shares. A pool the planner filled from shares of a bigger pool can come out larger
    or smaller than planned; planned again from these units, every pack whose units stay together
    is planned at the size it is written. Each unit keeps its family's compression ratios."""
    doc = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    if doc["version"] != version:
        raise ValueError(f"plan {doc['version']} and location packs {version} are not one release")
    groups = {n: p["units"] for n, p in doc["packs"].items() if p["class"] == packs.KIND}
    if missing := set(units) - {u for us in groups.values() for u in us}:
        raise ValueError(f"{len(missing)} names units in no names pack of the plan, e.g. {min(missing)}")
    work = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    found = run([((units[us[0]][0].split("/")[0], name), us) for name, us in work])
    return dict(zip((name for name, _ in work), found, strict=True))
