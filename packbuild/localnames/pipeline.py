"""The prototype's steps: features → links → candidates → reports."""

import json
import logging
from collections import defaultdict
from pathlib import Path

from . import features, links, tags
from .sources import inputs, readers, wikidata

log = logging.getLogger("packbuild.localnames")


def load_links(feats, lookups=True):
    """The features' links to Wikidata and GeoNames, from the archived GeoNames and Natural Earth
    inputs, and (with `lookups`) the archived Wikidata lookups and what places Natural Earth's
    items where GeoNames links another (links.build's `item_places`, `item_labels` and
    `local_names`)."""
    gn_items = codes = None
    wkdt_ne = _wkdt_and_ne(feats)
    checks = {}
    if lookups:
        gn_items = wikidata.read_lookup(wikidata.locked(wikidata.GEONAMES))
        codes = wikidata.read_lookup(wikidata.locked(wikidata.CODES))
        checks = _item_checks(feats, wkdt_ne[0], wkdt_ne[3], gn_items)
    ne_points = links.natural_earth_points(inputs.path("naturalearth", "populated_places"))
    return links.build(feats, *wkdt_ne, gn_items, codes, ne_points=ne_points, **checks)


def _item_checks(feats, gn_wkdt, ne_places, gn_items):
    """links.build's item_places, item_labels and local_names for the features whose Natural
    Earth place names another item than GeoNames does."""
    disputed = {gn: q for gn, q in ne_places.items() if gn_wkdt.get(gn, q) != q}
    rows = [r for r, k in enumerate(feats.keys) if k.get("gn") in disputed]
    qids = {disputed[feats.keys[r]["gn"]] for r in rows}
    claims = readers.geonames_claims(inputs.path("geonames", "alternate_names"), qids)
    for gn, q in gn_items.items():
        if q in qids:
            claims.setdefault(q, set()).add(gn)
    located = readers.geonames_places(inputs.path("geonames", "cities"), set().union(*claims.values()))
    item_places = {q: [located[g] for g in sorted(gns) if g in located] for q, gns in claims.items()}
    item_labels = defaultdict(set)
    for q, kind, lang, name in inputs.wikidata_labels():
        if q in qids and kind in ("label", "native", "official"):
            item_labels[q].add((tags.language(lang), links.plain(name)))
    _, local, _ = canon_and_languages()
    langs = {r: {tags.language(t) for t in local.get(feats.admin1[r]) or local.get(feats.country[r], ())}
             for r in rows}  # fmt: skip
    by_gn = defaultdict(list)
    for r in rows:
        by_gn[feats.keys[r]["gn"]].append(r)
    local_names = defaultdict(set)
    alternates = inputs.path("geonames", "alternate_names")
    for gn, lang, name, *_ in readers.geonames_alternates(alternates, set(by_gn)):
        for r in by_gn[gn]:
            if lang.split("-")[0].lower() in langs[r]:
                local_names[feats.fid[r]].add((lang.split("-")[0].lower(), links.plain(name)))
    for r in rows:
        for tag, name, _ in feats.stored[r]:
            if tags.language(tag) in langs[r]:
                local_names[feats.fid[r]].add((tags.language(tag), links.plain(name)))
    return {"item_places": item_places, "item_labels": item_labels, "local_names": local_names}


def fetch_wikidata(pack_dirs, refresh=False):
    """Fetch the lookups (GeoNames ids and national codes without an item yet), then the names of
    every linked item: `labels`, and `labels-more` for the items linked since `labels` was archived
    (the folder returned is the last one fetched). Each folder is fetched once and then read from
    the archive; run `python -m packbuild.sources lock` after each new folder (the next step reads
    only locked bytes)."""
    feats = features.load(pack_dirs)
    lnk = load_links(feats, lookups=False)
    missing_gn = sorted(
        {k["gn"] for fid, k in zip(feats.fid, feats.keys, strict=True) if k.get("gn") and fid not in lnk.qid}
    )
    codes = sorted(
        {
            f"{prop} {k[kind]}"
            for k in feats.keys
            for kind, prop in wikidata.CODE_PROPERTIES.items()
            if k.get(kind)
        }
    )
    log.info("%d features; %d GeoNames ids and %d codes to look up", len(feats), len(missing_gn), len(codes))
    gn_folder = wikidata.fetch(wikidata.GEONAMES, missing_gn, refresh=refresh)
    code_folder = wikidata.fetch(wikidata.CODES, codes, refresh=refresh)
    lnk = links.build(
        feats,
        *_wkdt_and_ne(feats),
        gn_items=wikidata.read_lookup(gn_folder),
        codes=wikidata.read_lookup(code_folder),
    )
    qids = lnk.qids()
    log.info("%d features linked to %d Wikidata items", len(lnk.qid), len(qids))
    folder = wikidata.fetch(wikidata.LABELS, qids, refresh=refresh)
    missing = sorted(set(qids) - wikidata.asked(folder))
    if missing:  # linked since `labels` was archived: asked for alone, in `labels-more`
        log.info("%d linked items not in %s", len(missing), folder)
        more = wikidata.fetch(wikidata.LABELS_MORE, missing, refresh=refresh)
        if not set(missing) <= wikidata.asked(more):
            more = wikidata.fetch(wikidata.LABELS_MORE, missing, refresh=True)
        return more
    return folder


def _wkdt_and_ne(feats):
    """(gn_wkdt, ne countries, ne admin1, ne places, country_gn) for links.build."""
    alternates = inputs.path("geonames", "alternate_names")
    country_gn = links.country_geonames(inputs.path("geonames", "country_info"))
    wanted = {k["gn"] for k in feats.keys if k.get("gn")} | set(country_gn.values())
    gn_wkdt = readers.geonames_wikidata(alternates, wanted)
    ne = links.natural_earth_qids(
        inputs.path("naturalearth", "countries"),
        inputs.path("naturalearth", "admin1"),
        inputs.path("naturalearth", "populated_places"),
    )
    return (gn_wkdt, *ne, country_gn)


def canon_and_languages():
    """(tags.Canon with CLDR's tables, {iso2 or ISO 3166-2: [local language tags]}, {key: how they
    were chosen}). Local languages are placewise-data's language policy (datasets/languages,
    data#1: a country's list, and a first-level region's where its file gives one) when the
    datasets folder has it; else CLDR territoryInfo's official ones (official, de facto official,
    official regional or minority), most spoken first, and a territory with none gets its most
    spoken language."""
    from .. import datasets
    from .sources.readers import OFFICIAL as STATUSES

    cldr_zip = inputs.path("cldr", "common")
    canon = tags.Canon(readers.cldr_language_aliases(cldr_zip), readers.cldr_likely(cldr_zip))
    policy = datasets.path("languages", "world.json")
    if policy.exists():
        return (canon, *language_policy(policy.parent))
    local, basis = {}, {}
    for territory, rows in readers.cldr_territory_languages(cldr_zip).items():
        official = [canon(t) for t, _, status in rows if status in STATUSES]
        if official:
            local[territory], basis[territory] = list(dict.fromkeys(official)), "cldr-official"
        elif rows:
            local[territory], basis[territory] = [canon(rows[0][0])], "cldr-most-spoken"
    return canon, local, basis


def language_policy(folder):
    """({iso2 or ISO 3166-2: [tags]}, {key: "datasets/languages"}) from the language policy's
    world.json and per-country files (their `subdivisions`, keyed "iso:CN-XZ")."""
    world = json.loads((folder / "world.json").read_text(encoding="utf-8"))
    local = {c: list(e["languages"]) for c, e in world["countries"].items()}
    for path in sorted(folder.glob("[a-z][a-z][a-z].json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for key, e in doc.get("subdivisions", {}).items():
            local[key.removeprefix("iso:")] = list(e["languages"])
    return local, dict.fromkeys(local, "datasets/languages")


def build(pack_dirs, out):
    """Write <out>/candidates.tsv.gz and <out>/matches.json; returns the table's path."""
    import json

    from . import candidates, checks
    from .sources import national

    out.mkdir(parents=True, exist_ok=True)
    feats = features.load(pack_dirs)
    lnk = load_links(feats)
    canon, local, _ = canon_and_languages()
    joiner = candidates.Joiner(feats, lnk, canon, local)
    steps = {}
    joiner.stored()
    log.info("stored names: %d", len(joiner.T))
    joiner.geonames(inputs.path("geonames", "alternate_names"))
    log.info("+ GeoNames: %d", len(joiner.T))
    joiner.wikidata(inputs.wikidata_labels())
    log.info("+ Wikidata: %d", len(joiner.T))
    joiner.naturalearth(
        inputs.path("naturalearth", "countries"),
        inputs.path("naturalearth", "admin1"),
        inputs.path("naturalearth", "populated_places"),
    )
    joiner.naturalearth_physical(
        [inputs.path("naturalearth-physical", d) for d in ("marine", "lakes", "rivers")]
    )
    log.info("+ Natural Earth: %d", len(joiner.T))
    joiner.cldr(inputs.path("cldr", "common"))
    log.info("+ CLDR: %d", len(joiner.T))
    steps["jpn"] = national.japan(
        joiner, inputs.path("mlit-ksj-n03", "n03"), inputs.optional("japanpost-ken-all-rome", "ken_all_rome")
    )
    steps["kor"] = national.korea(joiner, inputs.path("molit-legal-dong", "legal_dong"))
    steps["twn"] = national.taiwan(joiner, inputs.path("moi-place-name-romanization", "place_names"))
    gns = inputs.optional("nga-gns", "whole_world")
    steps["gns"] = "not archived (host unreachable)" if gns is None else "archived, no reader yet"
    log.info("+ national gazetteers: %d", len(joiner.T))
    steps["english"] = _nearby(joiner, local)
    log.info("+ English names by name and place: %d", len(joiner.T))
    steps["other_items"] = checks.other_items(joiner)
    log.info("- Wikidata items naming another place: %d features", steps["other_items"])
    dropped = checks.other_labels(joiner)
    steps["other_labels"] = [f"{fid}: {name} (Wikidata: {en})" for fid, en, name in dropped]
    log.info("- Wikidata items whose labels name another place: %d features", len(dropped))
    steps["other_codes"] = checks.other_codes(joiner)
    log.info("- CLDR names of another unit's code: %d features", steps["other_codes"])
    dropped = checks.other_places_ne(joiner)
    steps["other_places_ne"] = [f"{fid}: {name} (Natural Earth: {en})" for fid, name, en in dropped]
    log.info("- Natural Earth populated places naming another place: %d features", len(dropped))
    path = out / "candidates.tsv.gz"
    joiner.T.write(path)
    links_summary = {
        "features": len(feats),
        "qid": _count(m for _, m in lnk.qid.values()),
        "gn": _count(m for _, m in lnk.gn.values()),
        "national": steps,
    }
    (out / "matches.json").write_text(
        json.dumps(links_summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path


def _nearby(joiner, local):
    """english.nearby's English names, when the nearby and classes lookups are archived."""
    from .english import nearby

    found = inputs.optional(wikidata.SOURCE, wikidata.DOWNLOAD, wikidata.NEARBY)
    roots = inputs.optional(wikidata.SOURCE, wikidata.DOWNLOAD, wikidata.CLASSES)
    if found is None or roots is None:
        return {nearby.METHOD: "not archived (python -m packbuild.localnames english)"}
    n = nearby.add(joiner, local, wikidata.read_nearby(found), wikidata.read_classes(roots))
    return {nearby.METHOD: n}


def fetch_english(pack_dirs, candidates_path, refresh=False, pause=None):
    """Fetch the nearby and classes lookups for the features the candidate table (a build without
    them) gives no English name. Run `python -m packbuild.sources lock` after, then build again."""
    from . import candidates
    from .english import nearby

    feats = features.load(pack_dirs)
    lnk = load_links(feats)
    _, local, _ = canon_and_languages()
    table = candidates.Table(feats)
    index = feats.index()
    for row in candidates.read(candidates_path):
        r = index.get(row["fid"])
        if r is not None:
            table.add(r, row["tag"], row["name"], row["kind"], row["source"], row["method"])
    keys = nearby.keys_for(feats, table, local, {index[fid] for fid in lnk.qid})
    wanted = sorted(set().union(*keys.values())) if keys else []
    log.info("%d features without English; %d names to look up", len(keys), len(wanted))
    roots = sorted({q for rs in nearby.ROOTS.values() for q in rs}, key=lambda q: int(q[1:]))
    return (
        wikidata.fetch(wikidata.CLASSES, roots, refresh=refresh, pause=pause or wikidata.PAUSE_S),
        wikidata.fetch(wikidata.NEARBY, wanted, refresh=refresh, pause=pause or wikidata.PAUSE_S),
    )


def _count(values):
    from collections import Counter

    return dict(sorted(Counter(values).items()))


def report(pack_dirs, out, data, block=4, population=True, names=None):
    """From <out>/candidates.tsv.gz: write placewise-data's coverage/names/<version>.json (sources,
    matches, conflicts, characterising terms, feature and population coverage, sizes and a pack
    plan); with `names` (the final names table, packbuild.localnames.ship.tables) also the
    coverage of what ships (`shipped`: display names only, in location and names packs); returns
    the paths written."""
    import json

    from placewise import __version__
    from placewise.packs import open_pack

    from .. import archive
    from ..coverage import grid
    from ..coverage import report as cov_report
    from ..sources import SOURCES
    from . import analysis
    from .coverage import NamesCoverage, shipped_presence
    from .tags import Local

    packs = [open_pack(p) for p in pack_dirs]
    versions = {p.version for p in packs}
    if len(versions) != 1:
        raise ValueError(f"the packs have several versions: {sorted(versions)}")
    version = versions.pop()
    feats = features.load(pack_dirs)
    canon, local, basis = canon_and_languages()
    log.info("reading the candidate table")
    cands = analysis.Data(out / "candidates.tsv.gz")
    loc = Local(local, canon.likely)
    admin1 = dict(zip(feats.fid, feats.admin1, strict=True))
    present = analysis.presence(cands, loc, admin1)
    world = next(p for p in packs if p.name == "world")
    countries = world.layers["countries"]
    continents = {
        c: k for c, k in zip(countries.column("iso2"), countries.column("continent"), strict=True) if c
    }
    log.info("conflicts")
    doc = {
        "schema": 1,
        "data_version": version,
        "generator": f"python -m packbuild.localnames report (placewise {__version__})",
        "status": "prototype: research numbers for placewise#14, nothing here is in a pack",
        "local_languages": {
            "source": (
                "placewise-data datasets/languages (the language policy, data#1): a feature's "
                "first-level region's list where it has one, else its country's"
                if "datasets/languages" in basis.values()
                else "CLDR 49 territoryInfo (official, de facto official, official regional and "
                "minority statuses)"
            ),
            "basis": basis,
            "languages": local,
        },
        "matches": json.loads((out / "matches.json").read_text(encoding="utf-8")),
        "sources": analysis.source_counts(cands),
        "conflicts": analysis.conflicts(cands),
        "characterising": analysis.characterising(cands),
        "ranking": {
            "admin": [f"{s}/{k}" for s, k in analysis.RANK_ADMIN],
            "admin_en": [f"{s}/{k}" for s, k in analysis.RANK_ADMIN_EN],
            "place": [f"{s}/{k}" for s, k in analysis.RANK_PLACE],
        },
        "feature_coverage": {
            "columns": [
                "features",
                "local",
                "local_non_en",
                "en",
                "population",
                "population_local",
                "population_local_non_en",
                "population_en",
            ],
            "countries": analysis.feature_coverage(present, feats),
        },
    }
    log.info("sizes")
    size_rows = analysis.sizes(cands, loc, continents, admin1)
    doc["sizes"] = {
        "definition": analysis.sizes.__doc__.strip(),
        "rows": size_rows,
        "plans": [
            analysis.plan(size_rows, scope, mb) for scope in ("display", "all") for mb in (0.5, 1.0, 2.0)
        ],
    }
    if population:
        pop_path = inputs.path(grid.SOURCE, grid.DOWNLOAD)
        sha, size = archive.digest(pop_path)
        cov = NamesCoverage(packs, present, local)
        cov.run(grid.blocks(grid.open_grid(pop_path), block))
        pop = SOURCES[grid.SOURCE]
        weighted = cov_report.document(
            cov, version,
            {"population": {"source": grid.SOURCE, "file": pop_path.name, "sha256": sha, "size": size,
                            "credit": pop.credit, "url": pop.url, "licence": pop.licence,
                            "licence_url": grid.LICENCE_URL, "changes": grid.CHANGES}},
            block, doc["generator"],
        )  # fmt: skip
        doc["population_coverage"] = {
            k: weighted[k] for k in ("inputs", "grid", "definitions", "keys", "worldviews")
        }
    if names is not None:
        log.info("shipped coverage")
        shipped = shipped_presence(names, loc)
        doc["shipped"] = {
            "names_table": Path(names).name,
            "definition": shipped_presence.__doc__.strip(),
            "feature_coverage": {
                "columns": doc["feature_coverage"]["columns"],
                "countries": analysis.feature_coverage(shipped, feats),
            },
        }
        if population:
            cov = NamesCoverage(packs, shipped, local)
            cov.run(grid.blocks(grid.open_grid(pop_path), block))
            weighted = cov_report.document(cov, version, {}, block, doc["generator"])
            kept = ("definitions", "keys", "worldviews")
            doc["shipped"]["population_coverage"] = {k: weighted[k] for k in kept}
        doc["status"] = (
            "the candidates are research numbers for placewise#14; `shipped` measures the names "
            "tables built into the packs (local builds; their curated rows cite proposed decisions)"
        )
    folder = data / "coverage" / "names"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{version}.json"
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
    return [path]
