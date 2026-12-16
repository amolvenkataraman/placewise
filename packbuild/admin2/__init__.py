"""The admin 2 sources study (placewise-data#9, placewise#25): for every country, which licensable
source answers its second-level subdivisions, and for what share of its people.

Candidate sources, by class (packbuild.admin2.candidates):

- `national`: a national portal under an analysed attribution-only licence (the shipped usa and can
  packs, the ind pack's India Post districts, and study layers read from the archive for JPN, DEU,
  FRA, GBR, AUS and TWN);
- `codab`: OCHA COD-AB's edge-matched global admin 2 (CC BY 3.0 IGO), countries whose upstream is a
  national agency, an IGO or an NGO;
- `geoboundaries`: geoBoundaries gbOpen ADM2 files under an accepted licence with a credible upstream;
- `blocked`: COD-AB countries contributed by FAO with no national source named ("HDX COD-AB
  (OCHA)"), publish-blocked until the maintainer signs them off;
- `refused`: COD-AB countries whose upstream is GADM, UN SALB, OpenStreetMap or geoBoundaries, and
  geoBoundaries China's ADM2 "PDDL": measured for comparison only.

One packbuild.coverage run over every cell of the world measures each class and the unions `attr`
(national, codab or geoboundaries) and `attr+blocked`, so the shares are packbuild coverage's own
(packbuild/coverage/metrics.py: population- and land-weighted, GHS-POP cells, de facto countries).
Each country's chosen source is the first class it has in CHOICE. The study packs are built locally
and never released.
"""
