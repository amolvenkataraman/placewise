# Metro areas and curated regions outside the US, Canada and India

Two optional packs. The engine answers both in `Result.regions` (docs/naming.md, "Regions").

```
uv run python -m packbuild.metros --version 2026.12.2 --fua <GHS-FUA .gpkg> --packs <pack folders> --out <dir>
```

`--packs` takes several folders; the first with a pack wins. `--drafts` uses draft lists too, for a trial.

## world-metro

One layer, `metros`: `id`, `name`, `type`, `country`, `geonames` (the city it is named after), `method`,
`year`, `source`, `population`.

- **Official lists** (`official.py`): placewise-data `datasets/metros/<iso3>.json`, each with its
  definition cited, drawn as the union of finished packs' units. `name` and `type` are as published. A
  list has a `status`: `draft` until the maintainer approves it, and drafts are never built by default.
  A metro area's `counted` is how many units its source says it has; a list that differs is refused.
  `complete` says whether the list names every metro area of the country; if so no modelled area is
  used there. If not (Spain has a law for Barcelona only), a modelled area stays unless an official one
  holds its city.
- **Modelled areas** (`fua.py`): GHS-FUA R2019A, 9,031 areas on a 1 km grid, epoch 2015. Kept: those of
  250,000 people or more with a city to name them, outside the US and Canada. `method` is "derived". The
  file's names are often a far city's, so each is named after a GeoNames place inside it, with the words
  for "metro area" in 34 languages (`terms.py`), which no native speaker has reviewed.

**Not released.** No licence statement for GHS-FUA itself has been read, only the one of its sister
dataset GHS-SMOD (CC BY 4.0). It is not in the source registry until that is settled.

In the coverage map only official areas count (packbuild/docs/coverage.md).

## world-regions

One layer, `regions` (`curated.py`): the regions of `datasets/regions` whose file names `units`, the
layers its members are rows of. The usa, can and ind packs draw their own. A region that is a metro area
by law or official list (Barcelona's, Seoul's) belongs in world-metro, not here as well.

## Limits

- Official areas follow their law, not the city: the Città metropolitana di Milano leaves out Monza, and
  Turin's reaches the Alps.
- Borders are those of the units: a simplified pack's, with gaps and overlaps under 0.5 km² closed.
