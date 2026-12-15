"""The prototype's steps: features → links → candidates → reports."""

import logging

from . import features, links, tags
from .sources import inputs, readers, wikidata

log = logging.getLogger("packbuild.localnames")


def load_links(feats, lookups=True):
    """The features' links to Wikidata and GeoNames, from the archived GeoNames and Natural Earth
    inputs, and (with `lookups`) the archived Wikidata lookups."""
    gn_items = codes = None
    if lookups:
        gn_items = wikidata.read_lookup(wikidata.locked(wikidata.GEONAMES))
        codes = wikidata.read_lookup(wikidata.locked(wikidata.CODES))
    return links.build(feats, *_wkdt_and_ne(feats), gn_items, codes)


def fetch_wikidata(pack_dirs, refresh=False):
    """Fetch the lookups (GeoNames ids and national codes without an item yet), then the names of
    every linked item. Each folder is fetched once and then read from the archive; run
    `python -m packbuild.sources lock` after each new folder (the next step reads only locked
    bytes)."""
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
    return wikidata.fetch(wikidata.LABELS, qids, refresh=refresh)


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
    """(tags.Canon with CLDR's tables, {iso2: [local language tags]}, {iso2: how they were chosen})
    from the archived CLDR release. Local languages are CLDR territoryInfo's official ones (official,
    de facto official, official regional or minority), most spoken first; a territory with none
    gets its most spoken language. (placewise-data's datasets/languages, data#1, replaces this once
    it lands.)"""
    from .sources.readers import OFFICIAL as STATUSES

    cldr_zip = inputs.path("cldr", "common")
    canon = tags.Canon(readers.cldr_language_aliases(cldr_zip), readers.cldr_likely(cldr_zip))
    local, basis = {}, {}
    for territory, rows in readers.cldr_territory_languages(cldr_zip).items():
        official = [canon(t) for t, _, status in rows if status in STATUSES]
        if official:
            local[territory], basis[territory] = list(dict.fromkeys(official)), "cldr-official"
        elif rows:
            local[territory], basis[territory] = [canon(rows[0][0])], "cldr-most-spoken"
    return canon, local, basis


def build(pack_dirs, out):
    """Write <out>/candidates.tsv.gz and <out>/matches.json; returns the table's path."""
    import json

    from . import candidates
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
    joiner.wikidata(wikidata.read_labels(wikidata.locked(wikidata.LABELS)))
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


def _count(values):
    from collections import Counter

    return dict(sorted(Counter(values).items()))


def report(pack_dirs, out, data, block=4, population=True):
    """From <out>/candidates.tsv.gz: write placewise-data's coverage/names/<version>.json (sources,
    matches, conflicts, characterising terms, feature and population coverage, sizes and a pack
    plan) and <out>/summary.json; returns the paths written."""
    import json

    from placewise import __version__
    from placewise.packs import open_pack

    from .. import archive
    from ..coverage import grid
    from ..coverage import report as cov_report
    from ..sources import SOURCES
    from . import analysis
    from .coverage import NamesCoverage

    packs = [open_pack(p) for p in pack_dirs]
    versions = {p.version for p in packs}
    if len(versions) != 1:
        raise ValueError(f"the packs have several versions: {sorted(versions)}")
    version = versions.pop()
    feats = features.load(pack_dirs)
    canon, local, basis = canon_and_languages()
    log.info("reading the candidate table")
    cands = analysis.Data(out / "candidates.tsv.gz")
    loc = analysis.Local(local, canon.likely)
    present = analysis.presence(cands, loc)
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
            "source": "CLDR 49 territoryInfo (official, de facto official, official regional "
            "and minority statuses); datasets/languages (data#1) replaces it when merged",
            "basis": basis,
            "languages": local,
        },
        "matches": json.loads((out / "matches.json").read_text(encoding="utf-8")),
        "sources": analysis.source_counts(cands),
        "conflicts": analysis.conflicts(cands),
        "characterising": analysis.characterising(cands),
        "ranking": {
            "admin": [f"{s}/{k}" for s, k in analysis.RANK_ADMIN],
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
    size_rows = analysis.sizes(cands, loc, continents)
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
    folder = data / "coverage" / "names"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{version}.json"
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
    return [path]
