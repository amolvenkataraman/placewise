"""OpenStreetMap, measured before any pack may use it (placewise-data#10).

OpenStreetMap is under the ODbL (share-alike): its data may only ever go in a pack named `<name>-sa`
(placewise.constants.packs.SHARE_ALIKE_SUFFIX; packbuild.release refuses it anywhere else). This
package measures what it would add, country by country, over the attribution-only sources:

- extract: a country extract (source `openstreetmap`, archived and locked like every input) cut down
  to its administrative boundaries and places, assembled into polygons and points;
- levels: which OpenStreetMap admin_level is which placewise admin level, per country;
- study: the study packs (`<cc>-sa` from OpenStreetMap, `<cc>-attr` from the attribution-only
  sources), built locally and never released, and the comparison: `packbuild coverage`'s own
  metrics over them, and boundary agreement with the national references.

`python -m packbuild.osm ...` runs it (packbuild/docs/coverage.md, "OpenStreetMap study"). Needs the `osm`
dependency group (pyosmium; pyogrio for the attribution-only files): `uv sync --group osm`.
"""
