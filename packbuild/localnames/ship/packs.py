"""Names packs (docs/pack-planning.md, "Names"; docs/pack-format.md, "Names tables"): the entries a
location pack doesn't keep (`where` = names in packbuild.localnames.ship.tables' file), measured as
planner units (packbuild.localnames.ship.measure), then written as the planned packs.

A **names unit** is one target location unit's names in one language key (the tag without its
region: `zh-Hant-HK` and `zh-Hant` are both `zh-Hant`) for the features of one country (`*` for
features in none): `names/<target>/<language>/<country>`. A location pack covering several
countries (`eur-parks`) is split per country by the estimate, so its names target
`<pack>/<country>`.
"""

import json
import logging
import re
from collections import defaultdict
from pathlib import Path

from ...pack3 import convert as pw_convert
from ...pack3 import names as nm
from ...planner.units import REGION_PATTERN
from ..analysis import language_key

log = logging.getLogger("packbuild.localnames")
KIND = "names"


def _covers(index_path):
    doc = json.loads(Path(index_path).read_text(encoding="utf-8"))
    return doc["version"], {n: list(e.get("covers") or ["*"]) for n, e in doc["packs"].items()}


def target_pw(index_path, name):
    """The `.pw` index-v3.json at `index_path` lists for pack `name`, None when it isn't there: the
    target a names pack's `search/row` is written for."""
    entry = json.loads(Path(index_path).read_text(encoding="utf-8"))["packs"].get(name) or {}
    path = Path(index_path).parent / entry.get("url", f"{name}.missing")
    return path if path.is_file() else None


def target_of(pack, country, covers):
    """The location unit a feature's names refer to (packbuild.planner.estimate's unit ids)."""
    cov = covers.get(pack)
    if cov is None:
        raise ValueError(f"pack {pack!r} is not in the location index")
    if len(cov) == 1:
        return pack
    return f"{pack}/{country if country in cov else cov[0]}"


def country_of(region):
    country = region.split("-")[0] if region else ""
    return country if country and re.fullmatch(REGION_PATTERN, country) else "*"


def unit_language(tag):
    """A tag's language key (analysis.language_key: without its region); a private-use tag
    (`it-x-tara`) is its own key."""
    return tag if "-x-" in tag else language_key(tag)


def gather(names_path, covers):
    """{unit id: (target, language, country, {layer: {id: (region, entries)}})} of the names-pack
    entries."""
    units = {}
    tables = nm.read(names_path, where="names")
    for pack in sorted(tables):
        for layer, table in sorted(tables[pack].items()):
            for ident, (region, entries) in table.items():
                country = country_of(region)
                target = target_of(pack, country, covers)
                per = defaultdict(list)
                for e in entries:
                    per[unit_language(e[0])].append(e)
                for lang, es in per.items():
                    uid = f"names/{target}/{lang}/{country if country != '*' else 'world'}"
                    if uid not in units:
                        units[uid] = (target, lang, country, defaultdict(dict))
                    units[uid][3][layer][ident] = (region, es)
    return units


def _sections(layers):
    """A names pack's sections and manifest pieces for {layer: {id: (region, entries)}}."""
    enc = nm.Encoder()
    for layer, table in sorted(layers.items()):
        enc.add(layer, table)
    sections = {}
    for layer, table in sorted(layers.items()):
        for rel, data in enc.keyed(table, pw_convert.fids).items():
            sections[f"{layer}/{rel}"] = data
    return enc, sections


def _manifest(name, version, enc, *, covers, requires, targets, decisions):
    languages, names = enc.manifest({}, decisions)
    names["regions"], names["policy"] = [""], {}  # a names pack's rows take their target's
    return {
        "schema": 3,
        "name": name,
        "version": version,
        "kind": KIND,
        "covers": list(covers),
        "requires": list(requires),
        "fallback": [],
        "sources": nm.attributed(names["sources"]),
        "targets": dict(targets),
        "layers": {},
        "languages": languages,
        "names": names,
    }


def _write(manifest, sections, out, threads=1):
    from placewise import _core

    report = _core.write_pw(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        pw_convert.section_list(sections),
        str(out),
        level=19,
        threads=threads,
        dictionaries=False,
    )
    return json.loads(report)


def write_packs(names_path, plan_path, index_path, out, threads=4, search_from=None):
    """Write each names pack of the plan into `out` as <name>-<version>.pw; returns the paths.
    `search_from`: a folder of the target packs as schema-2 directories (`<name>-<version>`); each
    names pack then carries a search index of its names (packbuild.localnames.ship.search.names_pack_sections,
    docs/search.md "Names packs")."""
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    version, covers = _covers(index_path)
    if plan["version"] != version:
        raise ValueError(f"plan {plan['version']} and location packs {version} are not one release")
    from packbuild.localnames.ship.search import Target

    units = gather(names_path, covers)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    targets = {}  # each target read once: its schema-2 directory and its published .pw
    for name, p in plan["packs"].items():
        if p["class"] != KIND:
            continue
        target, layers = merged(units[uid] for uid in p["units"])
        if target is None:
            raise ValueError(f"names pack {name} refers to several target packs: one each")
        enc, sections = _sections(layers)
        decisions = nm.decisions(names_path, target)
        search = None
        if search_from is not None:
            if target not in targets:
                targets[target] = Target(
                    Path(search_from) / f"{target}-{version}", pw=target_pw(index_path, target)
                )
            search, extra = _search(targets[target], layers)
            sections.update(extra)
        manifest = _manifest(
            name,
            version,
            enc,
            covers=p["covers"],
            requires=p["requires"],
            targets={layer: target for layer in sorted(layers)},
            decisions=decisions,
        )
        if search is not None:
            manifest["search"] = search
        path = out / f"{name}-{version}.pw"
        if path.exists():
            raise ValueError(f"{path} exists")
        _write(manifest, sections, path, threads)
        paths.append(path)
    return paths


def merged(units):
    """(target pack, {layer: {id: (region, entries)}}) of several units' names, as one names pack
    holds them: a feature's entries in one run, grouped by tag; target None when the units refer
    to more than one pack."""
    layers = defaultdict(dict)
    targets = set()
    for target, _, _, unit_layers in units:
        targets.add(target.split("/")[0])
        for layer, table in unit_layers.items():
            for ident, (region, es) in table.items():
                if ident in layers[layer]:  # the same feature in two units: one run
                    layers[layer][ident] = (region, layers[layer][ident][1] + es)
                else:
                    layers[layer][ident] = (region, es)
    for table in layers.values():
        for ident, (region, es) in table.items():
            table[ident] = (region, sorted(es, key=_tag_order(es)))
    return (targets.pop() if len(targets) == 1 else None), layers


def _search(target_dir, layers, counts=None):
    """(manifest `search`, sections) of a names pack's search index over its names."""
    from packbuild.localnames.ship.search import names_pack_sections

    rows = (
        {"layer": layer, "id": ident, "tag": tag, "text": text, "kind": kind}
        for layer, table in sorted(layers.items())
        for ident, (_region, entries) in sorted(table.items())
        for tag, text, kind, _source in entries
    )
    return names_pack_sections(target_dir, rows, counts=counts)


def _tag_order(entries):
    """Sort key keeping a feature's entries grouped by tag, ascending, each group in its order."""
    pos = {id(e): i for i, e in enumerate(entries)}
    return lambda e: (e[0], pos[id(e)])
