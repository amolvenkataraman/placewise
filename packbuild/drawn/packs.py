"""Drawn units as pack layers: `municipalities` and `postal_areas`, every row `method` "derived".

| Column | |
|---|---|
| `id` | `drawn:<country>:<GeoNames number>` (else a slug and place), `postal:<country>:<code>` |
| `name`, `name_<tag>` | the GeoNames name (its local ones too), else the commonest spelling in the evidence |
| `country`, `type` | alpha-2; `town` or `postcode` |
| `method` | `derived`, always: a shape inferred from addresses and places, not an official border |
| `accuracy` | how often the drawing was right on withheld blocks, weighted by people: percent, as text |
| `geonames`, `city_geonames` | the world pack's city this town is; the bigger city people name (empty) |
"""

import json
import struct
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from placewise.constants.countries.countries import BY_ALPHA2

from .. import archive, lockfile
from ..layer import LayerData, write_pack
from ..names import LayerNames, Rank
from ..names import build as build_names
from .draw import TOWNS
from .names import gazetteer as gz

LAYERS = {"towns": "municipalities", "postcodes": "postal_areas"}
METHOD = "derived"
VERSION = "2026.12"
CREATED = "2026-12-16T00:00:00Z"
SOURCE_PLACES, GEONAMES, PEOPLE = "overture-places", "geonames", "ghsl-pop"
SOURCE_OF_KIND = {"place": SOURCE_PLACES, "address": "overture-addresses"}  # evidence's `kind`


def unit_id(country, what, units, row):
    if what != TOWNS:
        return f"postal:{country}:{units.ids[row]}"
    if units.ids[row]:
        return f"drawn:{country}:{units.ids[row].rpartition(':')[2]}"
    slug = gz.key(units.names[row]).replace(" ", "-")
    return f"drawn:{country}:{slug}@{units.lat[row]:.2f},{units.lon[row]:.2f}"


def layer(drawing, country, what, also=()):
    """The LayerData of a Drawing, by id. `also`: source ids to credit besides its own."""
    units = drawing.points.units
    rows = sorted(drawing.features, key=lambda r: drawing.features[r].id)
    columns = {
        "id": [drawing.features[r].id for r in rows],
        "name": [units.names[r] for r in rows],
        "country": [country] * len(rows),
        "type": ["town" if what == TOWNS else "postcode"] * len(rows),
        "method": [METHOD] * len(rows),
        "accuracy": [f"{100 * drawing.accuracy[r]:.1f}".removesuffix(".0") for r in rows],
    }
    if what == TOWNS:
        columns["geonames"] = [units.ids[r] for r in rows]
        columns["city_geonames"] = [""] * len(rows)
    sources = [SOURCE_PLACES, *([GEONAMES] if what == TOWNS else []), *also]
    return LayerData(
        LAYERS[what],
        "polygon",
        columns,
        tuple(dict.fromkeys(sources)),
        features=[drawing.features[r] for r in rows],
        types=dict.fromkeys(columns, "str"),
    )


def write_polygons(path, drawing, country, what, names=None):
    """The units as parquet: iso2, name (towns) or postcode, geometry as WKB in lon/lat. `names`: {GeoNames
    id: other names}, as `names`: what the engine finds by the pack's `geonames` link."""
    rows = sorted(drawing.features, key=lambda r: drawing.features[r].id)
    units = drawing.points.units
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({
        "iso2": pa.array([country] * len(rows), pa.string()),
        "name" if what == TOWNS else "postcode": pa.array([units.names[r] for r in rows], pa.string()),
        **({"names": pa.array([sorted(names.get(units.ids[r], ())) for r in rows], pa.list_(pa.string()))}
           if names is not None else {}),
        "geometry": pa.array([_wkb(drawing.features[r]) for r in rows], pa.binary()),
    }), path)  # fmt: skip
    return Path(path)


def _wkb(feature):
    """A MultiPolygon, little-endian."""
    out = [struct.pack("<BII", 1, 6, len(feature.outlines))]
    for outline in feature.outlines:
        rings = [np.asarray(r, dtype="<f8")[:, ::-1] for r in outline.rings]
        out.append(struct.pack("<BII", 1, 3, len(rings)))
        for ring in rings:
            ring = ring if (ring[0] == ring[-1]).all() else np.concatenate([ring, ring[:1]])
            out += [struct.pack("<I", len(ring)), ring.tobytes()]
    return b"".join(out)


def path(out_dir, name, version):
    return Path(out_dir) / f"{name}-{version}.pw"


def inputs(country, evidence, people):
    """The rows of the inputs record (packbuild.lockfile): the evidence files, each under the source of
    every kind of point in it, and the country's population squares, which set where a border is drawn.
    A release takes the pack only if sources.lock.json lists these very bytes."""
    parts, rows = [BY_ALPHA2[country].alpha3], []
    for file in evidence:
        sha = archive.digest(file)[0]
        if "kind" not in pq.read_schema(file).names:
            raise ValueError(
                f"{file}: no kind column, so its source is unknown (packbuild.drawn.sources.evidence)"
            )
        for kind in sorted(set(pq.read_table(file, columns=["kind"])["kind"].to_pylist())):
            source = SOURCE_OF_KIND[kind]
            rows.append(lockfile.input_row(source, f"extract/{Path(file).name}", sha, parts))
    sha = archive.digest(people)[0]
    return [*rows, lockfile.input_row(PEOPLE, f"squares/{Path(people).name}", sha, parts)]


def write(out_dir, name, version, layers, inputs, about=None):
    """The layers as `<out_dir>/<name>-<version>.pw`, through the schema-2 folder pack3 converts, with
    the record of its `inputs`."""
    from ..pack3.convert import convert

    out_dir = Path(out_dir)
    folder = out_dir / "schema2"
    kinds = {LAYERS["towns"]: "locality", LAYERS["postcodes"]: "postal_code"}
    specs = [LayerNames(la.name, kinds[la.name], rank=Rank(base=0.4)) for la in layers]
    made = write_pack(folder, name, version, layers, created=CREATED, names=build_names(layers, specs),
                      about={"kind": "drawn", **(about or {})})  # fmt: skip
    lockfile.write_inputs(made, inputs)
    out = path(out_dir, name, version)
    report = convert(made, out, level=19, threads=2)
    (out.with_suffix(".report.json")).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return out
