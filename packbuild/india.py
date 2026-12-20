"""The India pack: PIN code areas and post offices (Department of Posts, GODL-India), states and
districts drawn as unions of PIN areas as the India Post directory files them, and the curated
regions (Delhi NCR ...). No Local Government Directory (LGD) input is read: its licence is refused
(placewise-data research/sources/lgd-directory.md), so the pack has no cities or neighbourhoods.

    uv run python -m packbuild.india --version 2026.12
    uv run python -m packbuild.india --version 2026.12 \\
        --pincode-boundaries All_India_pincode_Boundary-19312.geojson --pincode-directory pincode.csv

Downloads land once in ~/.placewise/packbuild/ (packbuild.fetch.DEFAULT_CACHE, $PACKBUILD_CACHE);
the pack is written to --out. data.gov.in can't be fetched automatically (see the registry notes),
so by default the registry's mirror copies are fetched; a file downloaded by hand from data.gov.in
replaces its mirror. State and district boundaries (--states, --districts) are read only once
their source has a registry file, which needs its licence cleared first (packbuild/sources/ind/nwdp.py).

How the derived layers are drawn (packbuild/docs/packs.md, "India pack"):

1. every PIN area gets the state and district the directory files most of its offices under,
   with the curated district names (packbuild.ind.districts);
2. PIN areas reaching ground a neighbour administers (Natural Earth's de facto countries) are cut
   along it; the pieces there are `india_view_only` (packbuild.ind.defacto);
3. `states` and `districts` are exact unions of the pieces (packbuild.ind.layers).
"""

import argparse
import datetime as dt
import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import lockfile, names, regions_layer
from .fetch import DEFAULT_CACHE, add_keep_downloads, delete_downloads, fetch, unzip
from .ind import defacto
from .ind import districts as ind_districts
from .ind import layers as ind_layers
from .ind import names as ind_names
from .layer import write_pack
from .regions_layer import feature_rings
from .sources import SOURCES, naturalearth, url
from .sources.ind import indiapost, nwdp

log = logging.getLogger(__name__)
NE_SOURCE = "naturalearth"


def build_layers(
    cache_dir,
    refresh=False,
    pincode_boundaries=None,
    pincode_directory=None,
    states=None,
    districts=None,
    regions=None,
    names_dataset=None,
    countries=None,
):
    """The India layers. Each source is the given file if any, else the registry download:
    `names_dataset` the curated names file (None: datasets/names/ind.json), `countries` Natural
    Earth's countries as a LayerData (None: read from the registry download). `regions` None
    reads datasets/regions."""
    layers = []
    for path, loader in ((states, nwdp.states), (districts, nwdp.districts)):
        if path is not None:
            if nwdp.SOURCE not in SOURCES:
                raise ValueError(
                    f"{nwdp.SOURCE} has no file in the source registry (src/placewise/sources/): "
                    "its licence must be cleared before state and district boundaries go in a pack"
                )
            layers.append(loader(path))
    if pincode_boundaries is None:
        pincode_boundaries = fetch(
            url(indiapost.BOUNDARY_SOURCE, "boundary_mirror"), cache_dir, refresh=refresh
        )
    else:  # a copy downloaded by hand is read only if the lockfile accepts its bytes
        lockfile.verify(pincode_boundaries, None, indiapost.BOUNDARY_SOURCE)
    if pincode_directory is None:
        pincode_directory = fetch(
            url(indiapost.DIRECTORY_SOURCE, "directory_mirror"), cache_dir, refresh=refresh
        )
    else:
        lockfile.verify(pincode_directory, None, indiapost.DIRECTORY_SOURCE)
    pincodes = indiapost.pincodes(pincode_boundaries, pincode_directory)
    # an office keeps its coordinates only in or near its own PIN area (indiapost.OFFICE_BUFFER_KM)
    offices, _ = indiapost.keep_placed_offices(indiapost.post_offices(pincode_directory), pincodes)
    curated_names = ind_names.load(names_dataset)
    if countries is None:
        countries = _countries(cache_dir, refresh)
    d = derive(pincodes, curated_names, countries)
    layers.extend([*d.layers, d.pincodes, offices])
    curated = regions_layer.for_country(regions, "IN")
    c = pincodes.columns
    regions_layer.check_districts(curated, zip(c["id"], c["state_code"], c["district"], strict=True))
    layers.append(regions_layer.from_features(curated, regions_layer.by_id(pincodes), pincodes.sources))
    return layers


@dataclass(frozen=True)
class Derived:
    """What derive() makes."""

    layers: list  # states, districts
    pincodes: object  # the PIN areas as pieces (LayerData)
    assignment: object  # districts.Assignment


def derive(pincodes, names, countries):
    """The states and districts from the pincodes layer, the curated names and the countries
    (module docstring, steps 1-3)."""
    c = pincodes.columns
    rings = [feature_rings([f]) for f in pincodes.features]
    indiapost_districts = list(zip(c["district"], c["state_code"], strict=True))
    a = ind_districts.assign(c["pincode"], rings, indiapost_districts, names)
    log.info("district rules: %s", dict(Counter(r or "none" for r in a.rule)))
    pieces = defacto.pieces(rings, defacto.Neighbours(countries))
    split = len({p.pin for p in pieces if p.view_only})
    log.info("de facto: %d of %d PIN areas reach a neighbour's ground", split, len(rings))
    sources = (*pincodes.sources, ind_names.SOURCE, NE_SOURCE)
    return Derived(
        layers=[
            ind_layers.states_layer(pieces, a.state, names, sources),
            ind_layers.districts_layer(pieces, a.district, a.districts, sources),
        ],
        pincodes=ind_layers.pincodes_layer(pincodes, pieces, {}, (*pincodes.sources, NE_SOURCE)),
        assignment=a,
    )


def _countries(cache_dir, refresh):
    archive = fetch(url(NE_SOURCE, "countries"), cache_dir, refresh=refresh)
    return naturalearth.countries(unzip(archive) / f"{archive.stem}.shp")


def build_india(cache_dir, out_dir, version, refresh=False, **paths):
    """Build the layers (see build_layers for the optional file paths); write `<out_dir>/ind-<version>/`."""
    layers = build_layers(cache_dir, refresh=refresh, **paths)
    for layer in layers:
        log.info("%s: %d features", layer.name, len(layer.columns["id"]))
    return write_pack(Path(out_dir), "ind", version, layers, names=names.for_pack("ind", layers))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.india", description=__doc__.split("\n")[0])
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache")
    parser.add_argument("--out", type=Path, default=DEFAULT_CACHE / "out", help="output directory")
    parser.add_argument("--version", default=dt.date.today().strftime("%Y.%m"), help="CalVer, e.g. 2026.12")
    parser.add_argument("--refresh", action="store_true", help="download the sources again")
    parser.add_argument("--pincode-boundaries", type=Path, help="All India Pincode Boundary GeoJSON")
    parser.add_argument("--pincode-directory", type=Path, help="All India Pincode Directory CSV")
    parser.add_argument("--states", type=Path, help="state boundaries, WGS84 (needs a cleared licence)")
    parser.add_argument("--districts", type=Path, help="district boundaries, WGS84 (needs a cleared licence)")
    add_keep_downloads(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    path = build_india(
        args.cache_dir,
        args.out,
        args.version,
        refresh=args.refresh,
        pincode_boundaries=args.pincode_boundaries,
        pincode_directory=args.pincode_directory,
        states=args.states,
        districts=args.districts,
    )
    print(path)
    delete_downloads(args)  # the raw downloads, once the pack is written


if __name__ == "__main__":
    main()
