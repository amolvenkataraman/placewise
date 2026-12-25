"""The world pack: countries and admin-1 polygons (Natural Earth), cities (GeoNames), airports
(OurAirports, with the city each one serves: packbuild.served), the names people type for cities,
admin-1 units and countries (alias columns: packbuild.world_aliases, from datasets/names and
GeoNames alternate names), country facts (GeoNames, Unicode CLDR, Wikidata:
packbuild.country_profiles) and time zones (datasets/timezones/world.json as a `tz` column on the
Natural Earth units, plus the hand-drawn shapes: packbuild.timezones). Natural Earth's disputed
areas are the `worldviews` layer. Matsu (Lienchiang County) and the Kinmen islands Natural Earth
does not draw come from a built `twn` pack (packbuild.offshore_islands, `--twn-pack`), and land
borders are corrected by the countries' own published lines (packbuild.borders, `--border-packs`).

    uv run --group borders python -m packbuild.world --version 2026.11 --twn-pack <twn-VERSION.pw> \
        --border-packs <packs with official admin units>

Downloads land once in ~/.placewise/packbuild/ (packbuild.fetch.DEFAULT_CACHE, $PACKBUILD_CACHE);
the pack is written to --out.
"""

import argparse
import dataclasses
import datetime as dt
import json
import logging
from collections import Counter
from pathlib import Path

from placewise.constants._keys import city_key
from placewise.constants.lookup import CITY_EXCLUDED_FEATURE_CODES

from . import (
    country_profiles,
    datasets,
    excluded_names,
    names,
    offshore_islands,
    served,
    state_names,
    timezones,
    world_aliases,
)
from .fetch import DEFAULT_CACHE, add_keep_downloads, delete_downloads, fetch, unzip
from .layer import write_pack
from .sources import geonames, naturalearth, ourairports, url
from .sources.geonames import read_tsv
from .worldviews import path as worldviews_path

log = logging.getLogger(__name__)
UNIT = "unit"  # the worldviews column: a country unit is the same place (same_as_units)


def build_layers(cache_dir, refresh=False, twn_pack=None, border_packs=None, border_cod_ab=False):
    """The world layers, fetching (or reusing) the source files in `cache_dir`. `twn_pack`: a built
    twn pack whose Lienchiang and Kinmen counties complete Natural Earth's Taiwan
    (packbuild.offshore_islands); None leaves Matsu undrawn, with a warning. `border_packs`: the built
    packs whose admin units correct the land borders (packbuild.borders); None leaves Natural Earth's
    borders, with a warning. `border_cod_ab`: COD-AB's original country files too."""

    def get(url):
        return fetch(url, cache_dir, refresh=refresh)

    def shapefile(url):
        archive = get(url)
        return unzip(archive) / f"{archive.stem}.shp"

    countries_shp = shapefile(url("naturalearth", "countries"))
    countries = naturalearth.countries(countries_shp)
    admin1 = naturalearth.admin1(shapefile(url("naturalearth", "admin1")), admin1_english())
    worldviews = naturalearth.disputed_areas(shapefile(url("naturalearth", "disputed_areas")))
    if twn_pack is not None:
        countries, admin1 = offshore_islands.add(countries, admin1, offshore_islands.read_twn(twn_pack))
    else:
        log.warning("no --twn-pack: Matsu (Lienchiang) is not drawn and answers as the sea off Fujian")
    cities_zip = get(url("geonames", "cities"))
    cities_txt = unzip(cities_zip) / f"{cities_zip.stem}.txt"
    country_info = get(url("geonames", "country_info"))
    admin1_codes = get(url("geonames", "admin1_codes"))
    cities = geonames.cities(cities_txt, admin1_codes, country_info, excluded_places())
    admin1, moved = state_names.relabel(admin1, state_names.read_witness(admin1, cities))
    log.info("states Natural Earth labels as one another, put right: %s", moved)
    admin1 = admin1_population(admin1, cities, admin1_codes)
    country_ids = {
        code: int(facts["geonameid"])
        for code, facts in geonames.read_country_facts(country_info).items()
        if facts["geonameid"].isdigit()
    }
    counts = world_aliases.add(
        cities,
        admin1,
        countries,
        get(url("geonames", "alternate_names")),
        country_ids,
        *world_aliases.curated(),
        excluded=excluded_names.load(),
    )
    log.info("features with aliases: %s", counts)
    country_overrides(countries)
    area_names(worldviews)
    same_as_units(worldviews, countries)
    if border_packs is not None:
        origins = cache_dir if border_cod_ab else None
        countries, admin1 = corrected_borders(countries, admin1, worldviews, cities, origins, border_packs)
    else:
        log.warning("no --border-packs: land borders are Natural Earth's, a kilometre or two off")
    airports = ourairports.airports(get(url("ourairports", "airports")))
    log.info("airports with a served city: %d", served.add(airports, cities, served.load()))
    facts = country_profiles.country_facts(
        cache_dir,
        cities_txt,
        countries_shp,
        refresh=refresh,
        fetcher=lambda u, d, refresh: fetch(u, d, refresh),
    )
    countries, admin1, shapes = timezones.world_tables(timezones.load("world"), countries, admin1)
    return [countries, admin1, worldviews, cities, airports, facts, *([shapes] if shapes else [])]


def corrected_borders(countries, admin1, worldviews, cities, origins, packs):
    """(countries, admin1) with their land borders corrected (packbuild.borders, which needs the
    `borders` dependency group, so it is imported here); `origins`: the cache for COD-AB's original
    files, None to do without."""
    from .borders import correct, lines

    official = lines.read(origins and lines.fetch_origins(origins), packs)
    countries, admin1, _ = correct(countries, admin1, worldviews, cities, official)
    return countries, admin1


def admin1_english():
    """{admin1 id: English name} from the curated datasets/names/admin1.json ({} without it)."""
    found = datasets.path("names", "admin1.json")
    if not found.is_file():
        log.warning("no %s: admin-1 names are Natural Earth's name_en alone", found)
        return {}
    return {row["id"]: row["name"] for row in json.loads(found.read_text(encoding="utf-8"))["names"]}


def excluded_places():
    """The ids of the curated datasets/names/excluded_places.json (none without it)."""
    found = datasets.path("names", "excluded_places.json")
    if not found.is_file():
        log.warning("no %s: every GeoNames city is kept", found)
        return frozenset()
    return frozenset(p["id"] for p in json.loads(found.read_text(encoding="utf-8"))["places"])


def country_overrides(countries):
    """Name `countries` in place by the curated datasets/names/overrides.json where it replaces
    Natural Earth's own English name: the stored name is what a unit without local languages (the
    Spratly Islands, Northern Cyprus) shows by default, and what search finds it by. The name
    replaced stays as an alias, unless it was a data error (rule 2c: "Wake Island" for the Spratly
    Islands unit)."""
    found = datasets.path("names", "overrides.json")
    if not found.is_file():
        log.warning("no %s: countries keep Natural Earth's names", found)
        return
    rows = json.loads(found.read_text(encoding="utf-8"))["overrides"]
    mine = {r["id"]: r for r in rows if r["lang"] == "en" and r.get("source") == "naturalearth-countries"}
    names_, aliases = countries.columns["name"], countries.columns["aliases"]
    for i, ident in enumerate(countries.columns["id"]):
        row = mine.get(ident)
        if row is None or names_[i] != row["replaces"]:
            continue
        if row["rule"] != "2c":
            aliases[i] = "|".join(filter(None, (names_[i], aliases[i])))
        names_[i] = row["name"]


def area_names(worldviews):
    """Add to the disputed areas' `aliases` the names placewise-data's datasets/worldviews/names.json
    gives them, its `default` (the name a lookup shows: "Southern Kuril Islands" for Natural Earth's
    "Kuril Is.") and its `aliases`, so search finds an area by every name it is shown under. A view's
    own names ("Zangnan") stay labels (docs/worldviews.md, "Search")."""
    found = worldviews_path("names")
    if not found.is_file():
        log.warning("no %s: disputed areas are found by Natural Earth's names alone", found)
        return
    entries = json.loads(found.read_text(encoding="utf-8"))["names"]
    names_, aliases = worldviews.columns["name"], worldviews.columns["aliases"]
    for i, ident in enumerate(worldviews.columns["id"]):
        if (entry := entries.get(ident)) is not None:
            texts = (*aliases[i].split("|"), entry["default"], *entry.get("aliases", ()))
            aliases[i] = "|".join(t for t in dict.fromkeys(texts) if t and t != names_[i])


def same_as_units(worldviews, countries):
    """Mark (`unit` true) each disputed area that a country unit of the same name stands for (Bir
    Tawil, the Scarborough Shoal, Taiwan): search finds that place as the unit, so the area is not
    indexed a second time (packbuild/name_specs.py). A name or alias of either counts."""

    def keys(names, aliases):
        return {city_key(t) for t in (names, *aliases.split("|")) if t}

    columns = countries.columns
    units = set().union(*map(keys, columns["name"], columns["aliases"]))
    worldviews.columns[UNIT] = [
        not keys(n, a).isdisjoint(units)
        for n, a in zip(worldviews.columns["name"], worldviews.columns["aliases"], strict=True)
    ]
    worldviews.types[UNIT] = "bool"


def admin1_population(admin1, cities, admin1_codes_path):
    """admin1 + population: the people of the GeoNames cities in each unit (sections of a city,
    already counted in it, left out), joined by the unit's GeoNames id through admin1CodesASCII;
    null where no city is known. The name index ranks admin-1 units by it, so a small parish
    named Portland doesn't come before Portland, Oregon."""
    code_of = {}
    for row in read_tsv(admin1_codes_path, 4, exact=False):
        code, name, ascii_name, geonameid = row[:4]
        country = code.partition(".")[0]
        code_of[f"geonames:{geonameid}"] = code
        for text in (name, ascii_name):
            code_of.setdefault((country, city_key(text)), code)
    cols = cities.columns
    people = Counter()
    rows = zip(cols["country"], cols["admin1"], cols["feature_code"], cols["population"], strict=True)
    for country, code, feature, population in rows:
        if feature not in CITY_EXCLUDED_FEATURE_CODES and population and population > 0:
            people[f"{country}.{code}"] += int(population)
    a1 = admin1.columns
    keys = zip(a1["geonames"], a1["country"], a1["name"], strict=True)
    codes = [code_of.get(g) or code_of.get((c, city_key(n))) for g, c, n in keys]
    population = [people.get(code, 0) or None for code in codes]
    log.info(
        "admin1 with a population from their cities: %d of %d",
        sum(p is not None for p in population),
        len(population),
    )
    return dataclasses.replace(
        admin1,
        columns={**admin1.columns, "population": population},
        types={**admin1.types, "population": "i8"},
        nulls={**admin1.nulls, "population": -1},
    )


def build_world(
    cache_dir, out_dir, version, refresh=False, twn_pack=None, border_packs=None, border_cod_ab=False
):
    """Fetch the sources, build the layers and write `<out_dir>/world-<version>/`."""
    layers = build_layers(cache_dir, refresh, twn_pack, border_packs, border_cod_ab)
    for layer in layers:
        log.info("%s: %d features", layer.name, len(layer.columns["id"]))
    about = {}
    if border_packs is not None:
        from .borders.lines import caveats

        if found := caveats(layers[0].sources):
            about["about"] = {"caveats": found}
    return write_pack(Path(out_dir), "world", version, layers, names=names.for_pack("world", layers), **about)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.world", description=__doc__.split("\n")[0])
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache")
    parser.add_argument("--out", type=Path, default=DEFAULT_CACHE / "out", help="output directory")
    parser.add_argument("--version", default=dt.date.today().strftime("%Y.%m"), help="CalVer, e.g. 2026.11")
    parser.add_argument("--refresh", action="store_true", help="download the sources again")
    parser.add_argument(
        "--twn-pack",
        type=Path,
        help="a built twn pack (.pw or directory): Matsu and Kinmen's islands from its counties",
    )
    parser.add_argument(
        "--border-packs",
        type=Path,
        nargs="+",
        help="built packs with official admin units (.pw or directories): correct the land borders",
    )
    parser.add_argument(
        "--border-cod-ab",
        action="store_true",
        help="with --border-packs: COD-AB's original country files too, once the maintainer accepts them",
    )
    add_keep_downloads(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    path = build_world(
        args.cache_dir,
        args.out,
        args.version,
        refresh=args.refresh,
        twn_pack=args.twn_pack,
        border_packs=args.border_packs,
        border_cod_ab=args.border_cod_ab,
    )
    print(path)
    delete_downloads(args)  # the raw downloads, once the pack is written


if __name__ == "__main__":
    main()
