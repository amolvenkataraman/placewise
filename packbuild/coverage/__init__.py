"""Coverage of the packs (placewise#23): how much of the world, and of its people, they answer.

- metrics: the definition of every number (population-weighted, area-weighted, feature-count,
  reference agreement), with its formula;
- grid: the cells measured on (GHS-POP, summed into blocks);
- layers: which pack layer answers which coverage key (layer, admin level, name language), and
  the references checked against;
- compute: the run over cells, countries and worldviews;
- report: placewise-data's coverage/computed/<version>.json and .md, and coverage/manual.csv's seed.

`python -m packbuild.coverage PACK_DIR ...` runs it (packbuild/docs/coverage.md, "Coverage").
"""
