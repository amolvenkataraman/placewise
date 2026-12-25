"""`new`: a first record for a country, from what COD-AB (Source Cooperative's GeoParquet copy) and
the published packs have. It fills in files, digests and name columns; the person or agent who
takes it on fills in the rest: the level, the upstream, the rules."""

import json
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from placewise.constants.countries.countries import BY_ALPHA3

from ... import archive
from .. import record as rec
from ..read import files

HOST = "https://s3.us-west-2.amazonaws.com/us-west-2.opendata.source.coop/"
CODAB = HOST + "hdx/cod-ab/original/{iso3}/latest/{stem}/"
GEOBOUNDARIES = (
    "https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/releaseData/gbOpen/"
    "{iso3}/{level}/geoBoundaries-{iso3}-{level}.geojson"
)
TODO = "TODO"


def codab(iso3, levels=(1, 2, 3, 4)):
    """{layer: spec} of a country's COD-AB levels, each file's digest from its versions.json."""
    out = {}
    for n in levels:
        stem = f"{iso3.lower()}_admin{n}"
        base = CODAB.format(iso3=iso3.lower(), stem=stem)
        try:
            versions = json.loads(_get(base + "versions.json"))
        except urllib.error.HTTPError as err:
            if err.code in (403, 404):
                continue
            raise
        now = next(v for v in versions["versions"] if v["version"] == versions["current_version"])
        asset = now["assets"][f"{stem}.parquet"]
        spec = {
            "url": f"{base}{stem}.parquet",
            "sha256": asset["sha256"],
            "size": asset["size_bytes"],
            "format": "geoparquet",
            "id": {"column": f"adm{n}_pcode", "prefix": "codab:"},
            "names": [],
        }
        out[f"admin{n}"] = spec
    return out


def geoboundaries(iso3, level):
    """The spec of a geoBoundaries (gbOpen) layer; the file is read once for its digest."""
    url = GEOBOUNDARIES.format(iso3=iso3, level=level)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "file"
        path.write_bytes(_get(url))
        sha, size = archive.digest(path)
    names = [{"column": "shapeName", "tag": "und"}]
    ident = {"column": "shapeID", "prefix": "geoboundaries:"}
    return {"url": url, "sha256": sha, "size": size, "format": "geojson", "id": ident, "names": names}


def name_columns(path, level):
    """The name columns of a COD-AB level with their languages, from its `lang` columns."""
    import pyarrow.parquet as pq

    have = pq.read_schema(path).names
    langs = [c for c in ("lang", "lang1", "lang2", "lang3") if c in have]
    columns = [c for c in (f"adm{level}_name{n}" for n in ("", 1, 2, 3)) if c in have]
    table = pq.read_table(path, columns=[*langs, *columns])
    first = table.slice(0, 1).to_pylist()[0]
    filled = {c for c in columns if any(table[c].to_pylist())}  # some declare a language and leave it out
    out = []
    for i, c in enumerate(langs):
        column = f"adm{level}_name{i or ''}"
        if first[c] and column in filled:
            out.append({"column": column, "tag": first[c]})
    return out


def draft(iso3, cache, packs, gb=(), levels=(2, 3)):
    """The draft record of a country, with COD-AB's `levels`; `gb` are geoBoundaries levels to add
    ("ADM3")."""
    layers = {}
    for name, spec in codab(iso3, levels).items():
        spec["names"] = name_columns(files.local(spec, cache), int(name[-1]))
        layers[name] = spec
    for level in gb:
        spec = geoboundaries(iso3, level)
        spec["source"] = {"id": "geoboundaries", "licence": TODO, "upstream": TODO, "date": TODO}
        layers[f"admin{min(int(level[-1]), 4)}"] = spec  # the engine's finest layer is admin4
    if pack := files.shipped(packs, BY_ALPHA3[iso3].alpha2):
        layers["admin2"] = {"format": rec.PACK, "pack": pack, "layer": "admin2"}
    return {
        "schema": rec.SCHEMA,
        "iso3": iso3,
        "status": rec.DRAFT,
        "reasons": [f"{TODO}: why this level is what people call their town"],
        "source": {
            "id": "ocha-cod-ab",
            "licence": "CC-BY-3.0-IGO",
            "upstream": f"{TODO}: who made these borders (placewise-data research/admin2-sources.md)",
            "date": TODO,
        },
        "layers": dict(sorted(layers.items())),
        "town": max(layers, key=lambda n: (n == "admin3", n == "admin2"), default=""),
        "known_limits": [],
    }


def left_to_do(doc):
    """What a record still leaves as TODO."""
    return sorted(set(re.findall(TODO + r"[^\"]*", json.dumps(doc, ensure_ascii=False))))


def _get(url):
    with urllib.request.urlopen(url, timeout=300) as r:
        return r.read()
