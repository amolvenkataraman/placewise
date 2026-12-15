# Changelog

## Unreleased (0.3.0)

### Breaking: the India pack without the Local Government Directory (data 2026.12)

The India pack (`ind`) no longer reads the Local Government Directory (LGD): the bytes it read are
lgdirectory.gov.in's own reports, whose terms placewise's licence gate refuses (placewise-data
`research/sources/lgd-directory.md`). Its states and districts are now unions of PIN code areas as
the India Post directory (GODL-India) files them (packbuild/README.md, "India pack").

- **Ids.** India's states and districts change id; code that stored them must map them.

  | Feature | Up to 2026.11.1 | From 2026.12 |
  |---|---|---|
  | state | `lgd:state:29` | `iso:IN-KA` (the world pack's admin1 id) |
  | district | `lgd:district:525` | `indiapost:district:IN-KA:bengaluru-urban` |
  | city | `lgd:ulb:<code>` | none: the GeoNames city (`geonames:<id>`) |
  | neighbourhood | `indiapost:<pin>:<office>` (`neighbourhoods`) | none |
  | PIN area, post office | `pin:560001`, `indiapost:<pin>:<office>` | unchanged |

  A district id is `indiapost:district:<ISO 3166-2>:<slug>`, the slug being the shown name in
  lower-case ASCII with hyphens; it changes only when the district's name does. `#india-view` rows
  keep their suffix (`iso:IN-LA#india-view`).
- **Layers.** `cities` and `neighbourhoods` are gone: India's locality and city come from the
  world rules (GeoNames' city score), its sublocality from the PIN area's own post office.
  `pincodes` lost `lgd_district`, `lgd_subdistrict` and `city`; `states` lost `lgd`; `districts`
  lost `lgd`, `lgd_name` and `census2011` and gained `indiapost_name`.
- **Districts** are India Post's (733; LGD had 786): 56 districts created since the directory's
  lists answer as the district they came from (Nandyal as Kurnool, Nubra as Leh Ladakh). Curated
  names correct the directory's outdated ones (Aurangabad -> Chhatrapati Sambhajinagar).
- **Regions.** The Mumbai Metropolitan Region lists its PIN areas instead of LGD talukas: 7,101 to
  7,290 km² (two PIN areas more). The regions dataset no longer takes `lgd_units`.
