# Data attribution

**Disclaimer.** placewise and its data packs are provided "as is" and "where is", without warranty
of any kind and with no legal liability for their use. The data may be wrong, incomplete or out of
date, and is not an official determination of any place's name, boundaries or status. See
[DISCLAIMER.md](DISCLAIMER.md).

Generated from the source registry (`src/placewise/sources/`) by `placewise attribution --all`; do
not edit by hand. It lists every dataset placewise data packs are built from, with its licence and
the credit line to show. An app that ships or displays placewise data can link to this file, and
should still read each licence for its own obligations.

| Source | Licence | Used in |
|---|---|---|
| [OurAirports](https://ourairports.com/data/) | LicenseRef-public-domain | world/airports |
| [Natural Earth 1:10m Cultural Vectors](https://www.naturalearthdata.com) | LicenseRef-public-domain | world/countries, world/admin1, world/worldviews, ind/states, ind/districts, ind/cities, ind/pincodes, chn/provinces, hkg/districts, world/country_facts, world/timezones |
| [OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX)](https://data.humdata.org/dataset/cod-ab-global) | CC-BY-3.0-IGO | world-admin2/admin2, world/countries, world/admin1, world-views/disputed, chn/admin2, kor/sigungu, bra/municipios, mex/municipios, idn/kabupaten, ukr/raions, pak/districts |
| [geoBoundaries gbOpen (William & Mary geoLab)](https://www.geoboundaries.org) | CC-BY-4.0 | world-admin2/admin2, world/countries, world/admin1, lva-municipal/admin2, lva-states/states |
| [geoBoundaries gbOpen, boundaries under CC BY 3.0 IGO (William & Mary geoLab)](https://www.geoboundaries.org) | CC-BY-3.0-IGO | world-admin2/admin2, world/countries, world/admin1 |
| [geoBoundaries gbOpen, boundaries stated to be in the public domain (William & Mary geoLab)](https://www.geoboundaries.org) | LicenseRef-public-domain | world-admin2/admin2, world/countries, world/admin1 |
| [geoBoundaries gbOpen China ADM2 (county level, stated PDDL)](https://www.geoboundaries.org) | PDDL-1.0 | - |
| [Large Scale International Boundaries (LSIB), U.S. Department of State](https://geodata.state.gov/geonetwork/srv/api/records/3bdb81a0-c1b9-439a-a0b1-85dac30c59b2) | LicenseRef-public-domain | world-views/usa |
| [placewise curated datasets: worldviews (datasets/worldviews)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | world/countries, world/admin1, world/worldviews, world-water/marine, world-water/lakes |
| [OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik)](https://www.openstreetmap.org/) | ODbL-1.0 | world-country-sa/admin2, world-country-sa/admin3, ind-sa/admin2, ind-sa/admin3, chn-sa/admin3, rus-sa/admin2, dza-sa/admin2, dza-sa/admin3 |
| [US Census Bureau cartographic boundaries, gazetteer, population estimates and metro delineations](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) | LicenseRef-public-domain | usa/states, usa/counties, usa/places, usa/cbsa, usa/csa, usa/postal_cities, usa-zip/zcta, world/countries, world/admin1, usa/regions, usa/timezones |
| [Statistics Canada, 2021 Census Boundary Files (cartographic)](https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/boundary-limites/index2021-eng.cfm?year=21) | LicenseRef-StatCan-Open-Licence | can/provinces, can/cd, can/csd, can/cma, world/countries, world/admin1, can/regions |
| [Local Government Directory (LGD), Ministry of Panchayati Raj](https://lgdirectory.gov.in/) | LicenseRef-GODL-India | - |
| [All India Pincode Boundary (Department of Posts, Open Government Data Platform India)](https://www.data.gov.in/catalog/all-india-pincode-boundary-geo-json) | LicenseRef-GODL-India | ind/states, ind/districts, ind/pincodes, ind/regions |
| [All India Pincode Directory (Department of Posts, Open Government Data Platform India)](https://www.data.gov.in/catalog/all-india-pincode-directory) | LicenseRef-GODL-India | ind/states, ind/districts, ind/pincodes, ind/post_offices, ind/regions |
| [placewise curated datasets: names and airports (datasets/names, datasets/airports)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | ind/states, ind/districts, hkg/districts, world/cities (alias columns), world/admin1 (alias columns), world/countries (alias columns), world/airports (served_city), package: constants/countries/city_aliases.py (generated) |
| [National Land Numerical Information: Administrative Areas (N03), MLIT Japan](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html) | CC-BY-4.0 | jpn/admin2, jpn/prefectures, jpn/municipalities, jpn-states/states |
| [Statistical sectors of Belgium 2026, Statbel](https://statbel.fgov.be/en/open-data/statistical-sectors-2026) | CC-BY-4.0 | bel-municipal/admin4, bel-states/states |
| [Verwaltungsgebiete 1:250 000 (VG250), Ebenen, Stand 01.01., BKG](https://gdz.bkg.bund.de/index.php/default/verwaltungsgebiete-1-250-000-ebenen-stand-01-01-vg250-ebenen-01-01.html) | DL-DE-BY-2.0 | deu/admin2, deu/laender, deu/kreise, deu/gemeinden, deu-municipal/admin3, deu-states/states, world/countries, world/admin1 |
| [ADMIN EXPRESS COG CARTO, IGN](https://geoservices.ign.fr/adminexpress) | etalab-2.0 | fra/admin2, fra/regions, fra/departements, fra/communes, fra-municipal/admin4, fra-states/states, world/countries, world/admin1 |
| [Woonplaatsen of the Basisregistratie Adressen en Gebouwen (BAG), Kadaster](https://service.pdok.nl/lv/bag/wfs/v2_0?service=WFS&request=GetCapabilities) | CC0-1.0 | nld-municipal/admin3 |
| [Bestuurlijke Gebieden 2026, Kadaster](https://service.pdok.nl/kadaster/brk-bestuurlijke-gebieden/atom/bestuurlijke_gebieden.xml) | CC-BY-4.0 | nld-states/states |
| [Local Authority Districts (December 2025) Boundaries UK BGC, ONS Open Geography](https://geoportal.statistics.gov.uk/) | OGL-UK-3.0 | gbr/admin2, gbr/lad, world/countries, world/admin1 |
| [Australian Statistical Geography Standard (ASGS) Edition 3 digital boundary files, ABS](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files) | CC-BY-4.0 | aus/admin2, aus/states, aus/lga |
| [Administrative boundaries of Taiwan (county, township and village), National Land Surveying and Mapping Center, MOI](https://data.gov.tw/dataset/7441) | OGDL-Taiwan-1.0 | twn/counties, twn/admin2, twn/villages |
| [Confini delle unità amministrative a fini statistici, 1 January 2026, Istat](https://www.istat.it/it/archivio/222527) | CC-BY-4.0 | ita-municipal/admin3, ita-states/states |
| [RÚIAN, the register of territorial identification, addresses and real estate, ČÚZK](https://services.cuzk.cz/shp/stat/) | CC-BY-4.0 | cze-municipal/admin3, cze-states/states |
| [Administrative enheter kommuner, Kartverket](https://www.kartverket.no) | CC-BY-4.0 | nor-municipal/admin2, nor-states/states |
| [Register prostorskih enot (register of spatial units), GURS](https://www.e-prostor.gov.si) | CC-BY-4.0 | svn-municipal/admin2, svn-states/states |
| [Gliederung Österreichs in Gemeinden, 1 January 2026, Statistik Austria](https://data.statistik.gv.at/web/meta.jsp?dataset=OGDEXT_GEM_1) | CC-BY-4.0 | aut-municipal/admin3, aut-states/states |
| [Limites administratives du Grand-Duché de Luxembourg, Administration du cadastre et de la topographie](https://data.public.lu/en/datasets/limites-administratives-du-grand-duche-de-luxembourg/) | CC0-1.0 | lux-municipal/admin2 |
| [Municipality-based statistical units 2026, Statistics Finland](https://stat.fi/en/services/statistical-data-services/open-data-and-interfaces/interface-use-of-geographic-data) | CC-BY-4.0 | fin-municipal/admin2, fin-states/states |
| [Carta Administrativa Oficial de Portugal 2025 (CAOP2025), Direção-Geral do Território](https://www.dgterritorio.gov.pt/cartografia/cartografia-tematica/caop) | CC-BY-4.0 | prt-municipal/admin2, prt-states/states |
| [IS 50V Mörk (boundaries), Náttúrufræðistofnun](https://gatt.natt.is/geonetwork/srv/eng/catalog.search#/metadata/A1919501-BA1F-4AEE-ABB8-00A3217258AA) | CC-BY-4.0 | isl-municipal/admin2, isl-states/states |
| [GeoNames](https://www.geonames.org) | CC-BY-4.0 | world/country_facts, world/cities, world-towns/towns (names), world/admin1 (alias columns), world/countries (alias columns), package: constants/countries/<country>/cities.py (generated), world-postal/postal, usa-zip/zcta |
| [Unicode CLDR (Common Locale Data Repository), cldr-json 49.0.0](https://cldr.unicode.org) | Unicode-3.0 | world/country_facts, package: constants/countries/currency_codes.py (generated) |
| [Wikidata](https://www.wikidata.org) | CC0-1.0 | world/country_facts, world-notable/notable, eur-parks/parks_national, eur-parks/parks_state, eur-parks/parks_regional, world-parks/park_points, world-water/lakes |
| [placewise curated datasets: country groups (datasets/country_groups)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | package: constants/countries/groups.py (generated) |
| [GHSL population grid (GHS-POP R2023A), European Commission Joint Research Centre](https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php) | CC-BY-4.0 | - |
| [Natural Earth 1:10m Physical Vectors](https://www.naturalearthdata.com) | LicenseRef-public-domain | world-water/marine, world-water/lakes, world-water/rivers |
| [GEOnet Names Server (GNS), US National Geospatial-Intelligence Agency](https://geonames.nga.mil/geonames/GNSHome/welcome.html) | LicenseRef-public-domain | - |
| [Postal code data in romaji (郵便番号データ（ローマ字）, KEN_ALL_ROME), Japan Post](https://www.post.japanpost.jp/service/search/zipcode/download/roman-zip.html) | LicenseRef-public-domain | - |
| [전국 법정동 (legal-dong code list), Ministry of Land, Infrastructure and Transport, Korea](https://www.data.go.kr/data/15063424/fileData.do) | LicenseRef-public-domain | - |
| [地名譯寫資料 (place name romanization data), Department of Land Administration, Ministry of the Interior (Taiwan)](https://data.gov.tw/dataset/7064) | OGDL-Taiwan-1.0 | - |
| [QRank](https://qrank.toolforge.org) | CC0-1.0 | world-notable/notable |
| [National Park Service Administrative Boundaries of National Park System Units](https://irma.nps.gov/DataStore/Reference/Profile/2321443) | LicenseRef-public-domain | usa-parks/parks_national, usa-parks/parks_regional, usa-parks-local/parks_local |
| [USDA Forest Service Administrative Forest Boundaries](https://data.fs.usda.gov/geodata/edw/datasets.php) | LicenseRef-public-domain | usa-parks/parks_state |
| [Protected Areas Database of the United States (PAD-US) 4.1](https://www.sciencebase.gov/catalog/item/652d4fc5d34e44db0e2ee45e) | LicenseRef-public-domain | usa-parks/parks_state, usa-parks/parks_regional, usa-parks-local/parks_local |
| [Canadian Protected and Conserved Areas Database (CPCAD), December 2025](https://open.canada.ca/data/en/dataset/6c343726-1e92-451a-876a-76e17d398a1c) | OGL-Canada-2.0 | can-parks/parks_national, can-parks/parks_state, can-parks/parks_regional, can-parks/parks_local |
| [Nationally designated areas for public access (vector data), July 2026 (version 24)](https://sdi.eea.europa.eu/catalogue/srv/eng/catalog.search#/metadata/028003e7-7585-4d69-92fc-7f81e0cc2340) | CC-BY-4.0 | eur-parks/parks_national, eur-parks/parks_state, eur-parks/parks_regional |
| [Overture Maps places: business and public places with their address text](https://overturemaps.org) | CDLA-Permissive-2.0 | world-drawn/municipalities, world-drawn/postal_areas |
| [GHSL Settlement Model grid (GHS-SMOD R2023A), European Commission Joint Research Centre](https://human-settlement.emergency.copernicus.eu/ghs_smod2023.php) | CC-BY-4.0 | world-towns/towns |
| [Statistics Canada, 2021 Census of Population, population and dwelling counts](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810000201) | LicenseRef-StatCan-Open-Licence | can/provinces, can/cd, can/csd, can/cma, can/fsa |
| [Canadian Geographical Names Database (CGNDB), Natural Resources Canada](https://open.canada.ca/data/en/dataset/e27c6eba-3c5d-4051-9db2-082dc6411c2c) | OGL-Canada-2.0 | can/populated_places |
| [Statistics Canada, 2021 Census Forward Sortation Area Boundary File (cartographic)](https://www150.statcan.gc.ca/n1/en/catalogue/92-179-X) | LicenseRef-StatCan-Open-Licence | can/fsa |
| [placewise curated datasets: regions (datasets/regions)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | usa/regions, package: constants/countries/regions.py (generated), can/regions, ind/regions |
| [placewise curated datasets: time zones (datasets/timezones)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | world/countries, world/admin1, world/timezones, usa/counties, usa/timezones, can/csd |
| [HydroLAKES v1.0](https://www.hydrosheds.org/products/hydrolakes) | CC-BY-4.0 | world-water/lakes |
| [Global Dam Watch (GDW) database v1.0](https://www.globaldamwatch.org) | CC-BY-4.0 | world-water/reservoirs |
| [Maritime Boundaries Geodatabase (EEZ v12, territorial seas v4 and related zones), Flanders Marine Institute](https://www.marineregions.org/eez.php) | CC-BY-4.0 | world-water/maritime |

## Coverage

| Purpose | Region | Sources |
|---|---|---|
| airports | world | OurAirports |
| boundaries | world | Natural Earth 1:10m Cultural Vectors, OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX), geoBoundaries gbOpen (William & Mary geoLab), geoBoundaries gbOpen, boundaries under CC BY 3.0 IGO (William & Mary geoLab), geoBoundaries gbOpen, boundaries stated to be in the public domain (William & Mary geoLab), geoBoundaries gbOpen China ADM2 (county level, stated PDDL), Large Scale International Boundaries (LSIB), U.S. Department of State, placewise curated datasets: worldviews (datasets/worldviews), OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik) |
| boundaries | aus | Australian Statistical Geography Standard (ASGS) Edition 3 digital boundary files, ABS |
| boundaries | aut | Gliederung Österreichs in Gemeinden, 1 January 2026, Statistik Austria |
| boundaries | bel | Statistical sectors of Belgium 2026, Statbel |
| boundaries | bra | OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX) |
| boundaries | can | Statistics Canada, 2021 Census Boundary Files (cartographic) |
| boundaries | chn | Natural Earth 1:10m Cultural Vectors, OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX), OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik) |
| boundaries | cze | RÚIAN, the register of territorial identification, addresses and real estate, ČÚZK |
| boundaries | deu | Verwaltungsgebiete 1:250 000 (VG250), Ebenen, Stand 01.01., BKG |
| boundaries | dza | OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik) |
| boundaries | fin | Municipality-based statistical units 2026, Statistics Finland |
| boundaries | fra | ADMIN EXPRESS COG CARTO, IGN |
| boundaries | gbr | Local Authority Districts (December 2025) Boundaries UK BGC, ONS Open Geography |
| boundaries | hkg | Natural Earth 1:10m Cultural Vectors, placewise curated datasets: names and airports (datasets/names, datasets/airports) |
| boundaries | idn | OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX) |
| boundaries | ind | Local Government Directory (LGD), Ministry of Panchayati Raj, All India Pincode Boundary (Department of Posts, Open Government Data Platform India), All India Pincode Directory (Department of Posts, Open Government Data Platform India), placewise curated datasets: names and airports (datasets/names, datasets/airports), Natural Earth 1:10m Cultural Vectors, OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX), OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik) |
| boundaries | isl | IS 50V Mörk (boundaries), Náttúrufræðistofnun |
| boundaries | ita | Confini delle unità amministrative a fini statistici, 1 January 2026, Istat |
| boundaries | jpn | National Land Numerical Information: Administrative Areas (N03), MLIT Japan |
| boundaries | kor | OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX) |
| boundaries | lux | Limites administratives du Grand-Duché de Luxembourg, Administration du cadastre et de la topographie |
| boundaries | lva | geoBoundaries gbOpen (William & Mary geoLab) |
| boundaries | mac | none: No licensable boundary of Macao's 7 parishes (freguesias) or statistical zones: DATA.GOV.MO lists no geospatial dataset (1,377 datasets, 2026-12-15) and nothing from DSCC (now DSSCU); DSSCU sells its 1:1000/1:5000 SHP maps; the Macao online map (webmap.gis.gov.mo) has no reuse licence. COD-AB, GAUL 2024 and geoBoundaries have no Macao subdivisions. OpenStreetMap's parishes (ODbL) ship in the opt-in share-alike pack world-country-sa (docs/share-alike.md). See placewise-data research/china-family.md. |
| boundaries | mex | OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX) |
| boundaries | nld | Woonplaatsen of the Basisregistratie Adressen en Gebouwen (BAG), Kadaster, Bestuurlijke Gebieden 2026, Kadaster |
| boundaries | nor | Administrative enheter kommuner, Kartverket |
| boundaries | pak | OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX) |
| boundaries | prt | Carta Administrativa Oficial de Portugal 2025 (CAOP2025), Direção-Geral do Território |
| boundaries | rus | OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik) |
| boundaries | svn | Register prostorskih enot (register of spatial units), GURS |
| boundaries | twn | Administrative boundaries of Taiwan (county, township and village), National Land Surveying and Mapping Center, MOI |
| boundaries | ukr | OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX) |
| boundaries | usa | US Census Bureau cartographic boundaries, gazetteer, population estimates and metro delineations |
| countries | world | GeoNames, Unicode CLDR (Common Locale Data Repository), cldr-json 49.0.0, Wikidata, Natural Earth 1:10m Cultural Vectors, placewise curated datasets: country groups (datasets/country_groups) |
| coverage | world | GHSL population grid (GHS-POP R2023A), European Commission Joint Research Centre, OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik) |
| names | world | GeoNames, Wikidata, Natural Earth 1:10m Cultural Vectors, Natural Earth 1:10m Physical Vectors, Unicode CLDR (Common Locale Data Repository), cldr-json 49.0.0, GEOnet Names Server (GNS), US National Geospatial-Intelligence Agency |
| names | jpn | National Land Numerical Information: Administrative Areas (N03), MLIT Japan, Postal code data in romaji (郵便番号データ（ローマ字）, KEN_ALL_ROME), Japan Post |
| names | kor | 전국 법정동 (legal-dong code list), Ministry of Land, Infrastructure and Transport, Korea |
| names | twn | 地名譯寫資料 (place name romanization data), Department of Land Administration, Ministry of the Interior (Taiwan) |
| notable | world | Wikidata, QRank |
| parks | world | Wikidata |
| parks | can | Canadian Protected and Conserved Areas Database (CPCAD), December 2025 |
| parks | eur | Nationally designated areas for public access (vector data), July 2026 (version 24), Wikidata |
| parks | gbr | none: The EEA's Nationally designated areas have no United Kingdom sites since 2021, and the UK agencies' own outlines (Natural England, NatureScot, NRW, DAERA; OGL v3) aren't read yet. UK national parks are Wikidata points in world-parks. |
| parks | ind | none: No openly licensed outlines: WII/ENVIS publishes lists marked All Rights Reserved, and Bhuvan, PARIVESH and NTCA maps are view-only; OpenStreetMap's outlines are ODbL (share-alike pack only, not built yet). India's national parks, tiger reserves and sanctuaries are Wikidata points in world-parks. |
| parks | usa | National Park Service Administrative Boundaries of National Park System Units, USDA Forest Service Administrative Forest Boundaries, Protected Areas Database of the United States (PAD-US) 4.1 |
| places | world | GeoNames, Overture Maps places: business and public places with their address text, GHSL Settlement Model grid (GHS-SMOD R2023A), European Commission Joint Research Centre, placewise curated datasets: names and airports (datasets/names, datasets/airports) |
| places | can | Statistics Canada, 2021 Census of Population, population and dwelling counts, Canadian Geographical Names Database (CGNDB), Natural Resources Canada |
| places | ind | none: No accepted source links India's cities (urban local bodies) to PIN areas: packs up to 2026.11.1 drew cities and neighbourhoods from the Local Government Directory, whose lgdirectory.gov.in reports' terms the licence gate refuses (placewise-data research/sources/lgd-directory.md). India's cities and towns are GeoNames points in the world pack. |
| places | usa | US Census Bureau cartographic boundaries, gazetteer, population estimates and metro delineations |
| postal | world | GeoNames |
| postal | can | Statistics Canada, 2021 Census Forward Sortation Area Boundary File (cartographic), Statistics Canada, 2021 Census of Population, population and dwelling counts |
| postal | ind | All India Pincode Boundary (Department of Posts, Open Government Data Platform India), All India Pincode Directory (Department of Posts, Open Government Data Platform India) |
| postal | usa | US Census Bureau cartographic boundaries, gazetteer, population estimates and metro delineations, GeoNames |
| regions | can | Statistics Canada, 2021 Census Boundary Files (cartographic), Statistics Canada, 2021 Census of Population, population and dwelling counts, placewise curated datasets: regions (datasets/regions) |
| regions | ind | All India Pincode Boundary (Department of Posts, Open Government Data Platform India), All India Pincode Directory (Department of Posts, Open Government Data Platform India), placewise curated datasets: regions (datasets/regions) |
| regions | usa | US Census Bureau cartographic boundaries, gazetteer, population estimates and metro delineations, placewise curated datasets: regions (datasets/regions) |
| timezones | world | placewise curated datasets: time zones (datasets/timezones), Natural Earth 1:10m Cultural Vectors |
| timezones | can | placewise curated datasets: time zones (datasets/timezones), Statistics Canada, 2021 Census Boundary Files (cartographic) |
| timezones | usa | placewise curated datasets: time zones (datasets/timezones), US Census Bureau cartographic boundaries, gazetteer, population estimates and metro delineations |
| water | world | Natural Earth 1:10m Physical Vectors, HydroLAKES v1.0, Global Dam Watch (GDW) database v1.0, Wikidata, Maritime Boundaries Geodatabase (EEZ v12, territorial seas v4 and related zones), Flanders Marine Institute |

## Licences

- Public domain (no copyright conditions) (`LicenseRef-public-domain`): public-domain; analysis: [research/licences/LicenseRef-public-domain.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/LicenseRef-public-domain.md)
  - Notice: No conditions. Each source's record in placewise-data (research/sources/) cites its basis: a statute (17 U.S.C. 105 for US federal works) or the publisher's dedication.
- [Creative Commons Attribution 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/legalcode) (`CC-BY-3.0-IGO`): attribution; analysis: [research/licences/CC-BY-3.0-IGO.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/CC-BY-3.0-IGO.md)
  - Notice: Changes: placewise selected, reprojected, simplified and combined this data with other sources; the original is at each source's website. Provided without warranty: see the licence's disclaimer and DISCLAIMER.md.
- [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`): attribution; analysis: [research/licences/CC-BY-4.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/CC-BY-4.0.md)
  - Notice: Changes: placewise selected, reprojected, simplified and combined this data with other sources; the original is at each source's website. Provided without warranty: see the licence's disclaimer and DISCLAIMER.md.
- [Open Data Commons Public Domain Dedication and License 1.0](https://opendatacommons.org/licenses/pddl/1-0/) (`PDDL-1.0`): public-domain; analysis: [research/licences/PDDL-1.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/PDDL-1.0.md)
- [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (`ODbL-1.0`): share-alike; analysis: [research/licences/ODbL-1.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/ODbL-1.0.md)
  - Notice: The share-alike pack is a Derivative Database offered under the ODbL; the recipe that makes it (packbuild and sources.lock.json) is published.
- [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence) (`LicenseRef-StatCan-Open-Licence`): attribution; analysis: [research/licences/LicenseRef-StatCan-Open-Licence.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/LicenseRef-StatCan-Open-Licence.md)
  - Notice: Each source's credit is the licence's notice for value-added products: "Adapted from Statistics Canada, <product>, <reference date>. This does not constitute an endorsement by Statistics Canada of this product."
- [Government Open Data License - India](https://www.data.gov.in/Godl) (`LicenseRef-GODL-India`): attribution; analysis: [research/licences/LicenseRef-GODL-India.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/LicenseRef-GODL-India.md)
  - Notice: Each source's credit is the licence's section 5 statement: "<Name of Data Provider>, <Year of Publication>, <Name of Data>, <Name of Data Repository/Website>, <Version Number and/or Date of Publication (dd/mm)>, <DOI / URL / URI>. Published under Government Open Data License - India: https://www.data.gov.in/Godl"
- [Datenlizenz Deutschland - Namensnennung - Version 2.0](https://www.govdata.de/dl-de/by-2-0) (`DL-DE-BY-2.0`): attribution; analysis: [research/licences/DL-DE-BY-2.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/DL-DE-BY-2.0.md)
  - Notice: Each source's credit is the provider's source note, the dataset and its URI; Daten geändert (data changed by placewise).
- [Licence Ouverte / Open Licence 2.0 (Etalab)](https://www.data.gouv.fr/pages/legal/licences/etalab-2-0) (`etalab-2.0`): attribution; analysis: [research/licences/etalab-2.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/etalab-2.0.md)
  - Notice: Each source's credit names the producer, the dataset, its URL and the date of its last update.
- [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (`CC0-1.0`): public-domain; analysis: [research/licences/CC0-1.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/CC0-1.0.md)
- [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) (`OGL-UK-3.0`): attribution; analysis: [research/licences/OGL-UK-3.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/OGL-UK-3.0.md)
  - Notice: Contains public sector information licensed under the Open Government Licence v3.0 (or the attribution statement each provider specifies).
- [Open Government Data License, version 1.0 (Taiwan)](https://data.gov.tw/license) (`OGDL-Taiwan-1.0`): attribution; analysis: [research/licences/OGDL-Taiwan-1.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/OGDL-Taiwan-1.0.md)
  - Notice: The Open Data is made available to the public under the Open Government Data License, User can make use of it when complying to the condition and obligation of its terms. (此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。)
- [Unicode License v3](https://www.unicode.org/license.txt) (`Unicode-3.0`): attribution; analysis: [research/licences/Unicode-3.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/Unicode-3.0.md)

  ```
  UNICODE LICENSE V3

  COPYRIGHT AND PERMISSION NOTICE

  Copyright © 2001-2026 Unicode, Inc. (CLDR 49)
  Copyright © 2015-2024 Unicode, Inc. (cldr-json 49.0.0)

  NOTICE TO USER: Carefully read the following legal agreement. BY DOWNLOADING, INSTALLING, COPYING
  OR OTHERWISE USING DATA FILES, AND/OR SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND
  BY, ALL OF THE TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT DOWNLOAD,
  INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.

  Permission is hereby granted, free of charge, to any person obtaining a copy of data files and any
  associated documentation (the "Data Files") or software and any associated documentation (the
  "Software") to deal in the Data Files or Software without restriction, including without
  limitation the rights to use, copy, modify, merge, publish, distribute, and/or sell copies of the
  Data Files or Software, and to permit persons to whom the Data Files or Software are furnished to
  do so, provided that either (a) this copyright and permission notice appear with all copies of the
  Data Files or Software, or (b) this copyright and permission notice appear in associated
  Documentation.

  THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
  PURPOSE AND NONINFRINGEMENT OF THIRD PARTY RIGHTS.

  IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE BE LIABLE FOR ANY CLAIM,
  OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES, OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF
  USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
  ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA FILES OR SOFTWARE.

  Except as contained in this notice, the name of a copyright holder shall not be used in
  advertising or otherwise to promote the sale, use or other dealings in these Data Files or
  Software without prior written authorization of the copyright holder.
  ```

- [Open Government Licence - Canada 2.0](https://open.canada.ca/en/open-government-licence-canada) (`OGL-Canada-2.0`): attribution; analysis: [research/licences/OGL-Canada-2.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/OGL-Canada-2.0.md)
- [Community Data License Agreement - Permissive - Version 2.0](https://cdla.dev/permissive-2-0/) (`CDLA-Permissive-2.0`): attribution; analysis: [research/licences/CDLA-Permissive-2.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/CDLA-Permissive-2.0.md)

  ```
  Community Data License Agreement - Permissive - Version 2.0

  This is the Community Data License Agreement - Permissive, Version 2.0 (the "agreement"). Data
  Provider(s) and Data Recipient(s) agree as follows:

  1. Provision of the Data

  1.1. A Data Recipient may use, modify, and share the Data made available by Data Provider(s) under
  this agreement if that Data Recipient follows the terms of this agreement.

  1.2. This agreement does not impose any restriction on a Data Recipient's use, modification, or
  sharing of any portions of the Data that are in the public domain or that may be used, modified, or
  shared under any other legal exception or limitation.

  2. Conditions for Sharing Data

  2.1. A Data Recipient may share Data, with or without modifications, so long as the Data Recipient
  makes available the text of this agreement with the shared Data.

  3. No Restrictions on Results

  3.1. This agreement does not impose any restriction or obligations with respect to the use,
  modification, or sharing of Results.

  4. No Warranty; Limitation of Liability

  4.1. All Data Recipients receive the Data subject to the following terms:

  THE DATA IS PROVIDED ON AN "AS IS" BASIS, WITHOUT REPRESENTATIONS, WARRANTIES OR CONDITIONS OF ANY
  KIND, EITHER EXPRESS OR IMPLIED INCLUDING, WITHOUT LIMITATION, ANY WARRANTIES OR CONDITIONS OF
  TITLE, NON-INFRINGEMENT, MERCHANTABILITY OR FITNESS FOR A PARTICULAR PURPOSE.

  NO DATA PROVIDER SHALL HAVE ANY LIABILITY FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY,
  OR CONSEQUENTIAL DAMAGES (INCLUDING WITHOUT LIMITATION LOST PROFITS), HOWEVER CAUSED AND ON ANY
  THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR
  OTHERWISE) ARISING IN ANY WAY OUT OF THE DATA OR RESULTS, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH
  DAMAGES.

  5. Definitions

  5.1. "Data" means the material received by a Data Recipient under this agreement.

  5.2. "Data Provider" means any person who is the source of Data provided under this agreement and in
  reliance on a Data Recipient's agreement to its terms.

  5.3. "Data Recipient" means any person who receives Data directly or indirectly from a Data Provider
  and agrees to the terms of this agreement.

  5.4. "Results" means any outcome obtained by computational analysis of Data, including for example
  machine learning models and models' insights.
  ```


## OurAirports

- Credit: OurAirports (ourairports.com), public domain
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://ourairports.com/data/

Released into the public domain by the maintainers. The world pack keeps large and medium airports plus small ones with scheduled service.

## Natural Earth 1:10m Cultural Vectors

- Credit: Made with Natural Earth. Free vector and raster map data @ naturalearthdata.com.
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://www.naturalearthdata.com

Public domain (naturalearthdata.com/about/terms-of-use). Borders are de facto; per-country ADM0_A3_XX and FCLASS_XX columns describe other worldviews and are kept for the worldview setting; the disputed-areas file (99 polygons with every view's ADM0_A3_XX) is the world pack's worldviews layer. Text fields are NUL-padded.

The de facto country polygons the India pack cuts PIN areas along: PIN areas follow India's official boundary, and the parts on ground a neighbour administers (Gilgit-Baltistan, the part of Kashmir Pakistan administers, Aksai Chin, the Shaksgam valley, and border slivers) are flagged india_view_only. Siachen Glacier, which Natural Earth gives to nobody, is not cut (placewise answers it as India de facto).

Mainland China's provinces, autonomous regions and municipalities (and the Paracel Islands unit) for the chn pack: the world pack's admin 1 units with Natural Earth's name_zh.

Hong Kong's 18 districts for the hkg pack: the world pack's admin 1 units; their local names are curated (placewise-names). Nothing finer is licensable: Hong Kong's district (18), DCCA and tertiary planning unit boundaries are published by the HKSAR Government on DATA.GOV.HK and the CSDI Portal under terms of use that make indemnifying the Government a condition of the grant and give no express right to adapt: licence analysis LicenseRef-HKSAR-Open-Data-Terms (placewise-data research/licences), family restricted, refused. No other source has Hong Kong's districts (COD-AB and geoBoundaries have none); OpenStreetMap has them under ODbL (a -sa pack).

country_facts uses each country's label point (LABEL_X, LABEL_Y) where GeoNames has no capital.

Names: the NAME_<lang> columns (ar, bn, de, el, en, es, fa, fr, he, hi, hu, id, it, ja, ko, nl, pl, pt, ru, sv, tr, uk, ur, vi, zh, zht) of countries, admin-1 units and populated places, joined by ISO code, GeoNames id or WIKIDATAID.

## OCHA COD-AB: Common Operational Datasets - Administrative Boundaries (HDX)

- Credit: OCHA, Common Operational Datasets - Administrative Boundaries (COD-AB), Humanitarian Data Exchange: https://data.humdata.org/dataset/cod-ab-global (global admin 2) and https://data.humdata.org/dataset/cod-ab-<ISO 3166-1 alpha-3 code> (each country's file), CC BY 3.0 IGO; each country's original source is named in the dataset's metadata.
- Licence: [Creative Commons Attribution 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/legalcode) (`CC-BY-3.0-IGO`)
- Website: https://data.humdata.org/dataset/cod-ab-global
- Caveat: CHN, CUB, MAR and TJK: the upstream national source is not named by OCHA or FAO (FAO contributed these files, edge-matched to FAO GAUL; China's likely derives from NGCC data); licensed by OCHA under CC BY 3.0 IGO, on whose published licence placewise relies (maintainer decision, 2026-12-16; placewise-data research/sources/ocha-cod-ab.md).

Licence: CC BY 3.0 IGO as stated on every COD-AB dataset on HDX (licence_id cc-by-igo), OCHA as licensor. The licence covers OCHA's dataset; the upstream of each country is listed in the global metadata table (global_admin_boundaries_metadata_latest.csv, column source). Countries whose upstream is GADM (non-commercial) or OpenStreetMap (ODbL) are NOT used from this source whatever HDX's label says (placewise-data research/admin2-sources.md); CHN, JPN, CUB, GHA, MAR, TJK and UZB were contributed by FAO with the source given only as 'HDX COD-AB (OCHA)'; the maintainer signed off CHN, CUB, MAR and TJK on 2026-12-16 with the caveat above, and JPN, GHA and UZB come from other sources. global_admin2 is OCHA's edge-matched admin 2 of 225 countries (admin 0 follows FAO GAUL; where a country has no admin 2 the admin 1 fills it). Per-country downloads are the unmatched country datasets, P-codes in dotted form (CHN.001.002), names in English and often the local language.

## geoBoundaries gbOpen (William & Mary geoLab)

- Credit: geoBoundaries (William & Mary geoLab), gbOpen, www.geoboundaries.org, CC BY 4.0; Runfola et al. (2020), geoBoundaries: A global database of political administrative boundaries, PLoS ONE 15(4): e0231866; boundaries of each country from the source named in its metadata (Latvia: Valsts zemes dienests, State Land Service, 2021).
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.geoboundaries.org

Each geoBoundaries boundary carries its own licence (boundaryLicense in the API metadata), set by geoBoundaries from the upstream; this entry lists only ADM2 boundaries whose stated licence is CC BY 4.0 and whose upstream is a national agency or an IGO (Ghana Statistical Service, Stats NZ, WRI Congo Basin atlas, Pacific Data Hub). Boundaries under ODbL or CC BY-SA (OpenStreetMap-derived, e.g. JPN, TWN, RUS ADM2) are share-alike and stay out; 'Public Domain' claims sourced from Wikipedia or Wikimedia Commons and the CHN ADM2 'PDDL' (a blog's relabelling of NASMG 1:4M data) are not credible grants and are not used. The metadata download is the gbOpen ALL/ALL API answer (every country and level with licence, source and download URLs); the per-country table and its reasoning are in placewise-data research/admin2-sources.md.

geoBoundaries' files of Latvia (GitHub commit 8ce2700): 589 parishes and towns, and the 43 municipalities of 2021. The State Land Service (VZD) publishes its address register, with these borders, under CC BY 4.0 (https://data.gov.lv/dati/lv/dataset/varis-atvertie-dati, read 2026-12-25). Compared with its file of 2026-12-25: 562 of 587 names have the same borders, 25 changed since 2021. The merger of Varakļāni into Madona (2025) is made in packbuild/state_records/LVA.json.

## geoBoundaries gbOpen, boundaries under CC BY 3.0 IGO (William & Mary geoLab)

- Credit: geoBoundaries (William & Mary geoLab), gbOpen, https://www.geoboundaries.org, from OCHA's Common Operational Datasets on the Humanitarian Data Exchange (Egypt: OCHA ROMENA and CAPMAS; Uzbekistan: OCHA ROCCA; Cabo Verde: OCHA ROWCA), CC BY 3.0 IGO; Runfola et al. (2020), geoBoundaries: A global database of political administrative boundaries, PLoS ONE 15(4): e0231866.
- Licence: [Creative Commons Attribution 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/legalcode) (`CC-BY-3.0-IGO`)
- Website: https://www.geoboundaries.org

geoBoundaries ADM2 files whose boundaryLicense is CC BY 3.0 IGO and whose upstream is an older OCHA COD on HDX, for countries where OCHA's current COD-AB has no usable admin 2: Egypt (current COD-AB upstream 'CAPMAS; SALB', refused with SALB's terms; geoBoundaries keeps the 2020 HDX dataset egypt-administrative-boundaries-levels-0-3, CAPMAS via OCHA ROMENA), Uzbekistan (current COD-AB is an FAO contribution citing only 'HDX COD-AB (OCHA)') and Cabo Verde (current COD-AB is SALB). A registry source has one licence, so these are apart from `geoboundaries` (CC BY 4.0). Measured for admin 2 coverage (placewise-data coverage/computed/admin2-sources.md); read by no pack yet.

## geoBoundaries gbOpen, boundaries stated to be in the public domain (William & Mary geoLab)

- Credit: geoBoundaries (William & Mary geoLab), gbOpen, https://www.geoboundaries.org (Benin: Stanford EarthWorks stanford-rq343zx0554; Puerto Rico, Guam and the Northern Mariana Islands: U.S. Census Bureau, MAF/TIGER), public domain; Runfola et al. (2020), geoBoundaries: A global database of political administrative boundaries, PLoS ONE 15(4): e0231866.
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://www.geoboundaries.org

geoBoundaries ADM2 files whose boundaryLicense is 'Public Domain' with a credible upstream: the US Census Bureau (17 U.S.C. 105) for Puerto Rico, Guam and the Northern Mariana Islands, and Stanford EarthWorks' Benin communes (2007). Public-domain claims whose upstream is Wikipedia, Wikimedia Commons, Pixabay or geoBoundaries itself (e.g. El Salvador, Algeria, Jordan, Georgia, Suriname) are not credible grants and are not registered. Measured for admin 2 coverage; read by no pack yet.

## geoBoundaries gbOpen China ADM2 (county level, stated PDDL)

- Credit: geoBoundaries (William & Mary geoLab), gbOpen China ADM2, https://www.geoboundaries.org, stated as Open Data Commons PDDL 1.0 (licence source: revolutionarygis.wordpress.com); Runfola et al. (2020), geoBoundaries: A global database of political administrative boundaries, PLoS ONE 15(4): e0231866.
- Licence: [Open Data Commons Public Domain Dedication and License 1.0](https://opendatacommons.org/licenses/pddl/1-0/) (`PDDL-1.0`)
- Website: https://www.geoboundaries.org

Archived to measure it as a mainland China county-level candidate (placewise#24), never to ship: its 'PDDL' comes from a 2014 blog post relabelling the National Administration of Surveying, Mapping and Geoinformation's 1:4M data (the geometry is a GitHub copy of 中国县界.shp), which a third party cannot dedicate and whose publisher forbids redistribution (placewise-data research/china-family.md). Its lockfile entry is publish-blocked.

## Large Scale International Boundaries (LSIB), U.S. Department of State

- Credit: U.S. Department of State, Office of the Geographer and Global Issues, Large Scale International Boundaries (LSIB) version 11.4, 2025-02-24, public domain (17 U.S.C. 105)
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://geodata.state.gov/geonetwork/srv/api/records/3bdb81a0-c1b9-439a-a0b1-85dac30c59b2

A work of the US federal government (17 U.S.C. 105; metadata use limitation 'other-pd'). LSIB lines 'reflect U.S. Government policy and thus not necessarily de facto control' and are 'the only international boundary lines approved for U.S. Government use': the official-boundary view of the United States, at a larger scale than Natural Earth 1:10m. Coastlines are not part of the LSIB lines. The metadata warns that copyrighted material incorporated in US Government works keeps its copyright; none is identified for LSIB.

## placewise curated datasets: worldviews (datasets/worldviews)

- Credit: placewise curated datasets, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://github.com/amolvenkataraman/placewise-data/tree/main/datasets

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): per worldview, the country, admin-1 and names of contested places (Natural Earth's disputed areas, units a view merges or moves, subdivisions, contested water bodies) and the admin-1 units only a view has, each entry naming the decision of placewise-data's register that governs it. The packs carry them as worldview tables (docs/pack-format.md); the engine has a built-in copy for packs without them.

## OpenStreetMap (country extracts by OpenStreetMap France and Geofabrik)

- Credit: © OpenStreetMap contributors, https://www.openstreetmap.org/copyright. Contains information from OpenStreetMap (https://www.openstreetmap.org/), which is made available here under the Open Database License (ODbL): https://opendatacommons.org/licenses/odbl/1-0/
- Licence: [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (`ODbL-1.0`)
- Website: https://www.openstreetmap.org/
- Share-alike: only in the opt-in share-alike packs (`<name>-sa`, used with `data.share_alike = true`), each licensed as a whole under this licence; see placewise's docs/share-alike.md.
- Derived database offered at: https://github.com/amolvenkataraman/placewise/tree/master/packbuild/osm

The share-alike -sa packs, opt-in (data.share_alike; docs/share-alike.md): OpenStreetMap's admin levels where no attribution-only source has them (maintainer decision 2026-12-16, placewise-data#10 and research/osm-sa-study.md, 'Decision'): China's counties (admin 3), India's districts and tehsils (admin 2, replacing the ind pack's India Post districts for users who opt in, and admin 3), Russia's municipal districts and urban okrugs with the federal cities' okrugs standing in (admin 2), Iran, Algeria, Israel, Jordan and Albania (admin 2 and 3), Morocco's communes (admin 3), Hong Kong's districts, Macao's parishes, Kosovo's and Nicaragua's municipalities (admin 2). Built by packbuild.osm.sa from the archived country extracts; units OpenStreetMap tags claimed_by another country than the one placewise answers there de facto are left out. Each -sa pack holds OpenStreetMap data only, is licensed ODbL 1.0 as a whole (a Derivative Database), and carries the licence, '© OpenStreetMap contributors' and the ODbL 4.3 notice in its manifest.

Measured only (placewise-data#10, research/osm-sa-study.md): which admin levels, localities and local-language names OpenStreetMap adds over the attribution-only sources, country by country, to decide whether -sa packs ship. Since the maintainer's decision of 2026-12-16 it also feeds the opt-in share-alike packs (boundaries.json; packbuild.osm.sa); ODbL data may only ever go in a pack named <name>-sa (packbuild.release). Country extracts, not the planet: download.openstreetmap.fr's (OpenStreetMap France, daily, cut by polygon) where it has the country, else Geofabrik's (daily); the US as OpenStreetMap France's four census regions. Both are the OpenStreetMap database under ODbL 1.0, individual contents under the DbCL 1.0. packbuild.osm keeps only boundary=administrative relations (with the ways and nodes they use) and place=* nodes, with their name and name:* tags.

## US Census Bureau cartographic boundaries, gazetteer, population estimates and metro delineations

- Credit: U.S. Census Bureau (census.gov), public domain
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html

Works of the US federal government are not subject to copyright (17 U.S.C. 105). Boundaries are the 2025 cartographic boundary files at 1:500,000 (generalised from TIGER/Line and clipped to the shoreline, so points in bays and coastal water fall in no county or place); ZIP Code Tabulation Areas exist only in the 2020 vintage, since ZCTAs are defined once per decennial census. ZCTAs approximate USPS ZIP Code delivery areas, which USPS does not publish as areas. Place populations are the Vintage 2025 Population Estimates (SUB-EST2025, July 2025) for incorporated places (and Urban Honolulu CDP, Hawaii having no incorporated places), and the American Community Survey 2020-2024 5-year estimates (table B01003, total population, from the table-based summary file, which needs no API key) for census-designated places and any place SUB-EST lacks; ZCTA populations are ACS too. CBSA and CSA membership is the July 2023 delineation (OMB Bulletin 23-01): list 1 for counties, list 2 for principal cities. Each ZCTA's postal city name is the city ZIP Code Business Patterns 2023 (County Business Patterns program) gives its ZIP Code, matched to a census place by name within the state, preferring places the 2020 ZCTA-to-place relationship file says overlap the ZCTA; ZIP Codes Business Patterns lacks are named from the other US postal source in postal.json. The files are NAD83 (EPSG:4269), used as WGS84: the two differ by 1-2 m in the US, within the generalisation of these files.

The American Indian/Alaska Native/Native Hawaiian Areas cartographic boundary file (2025, 1:500,000) draws the Navajo Nation (which observes daylight saving time inside Arizona) and the Annette Island Reserve (America/Metlakatla).

## Statistics Canada, 2021 Census Boundary Files (cartographic)

- Credit: Adapted from Statistics Canada, 2021 Census Boundary Files (cartographic), reference date January 1, 2021. This does not constitute an endorsement by Statistics Canada of this product.
- Licence: [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence) (`LicenseRef-StatCan-Open-Licence`)
- Website: https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/boundary-limites/index2021-eng.cfm?year=21

Statistics Canada Open Licence (statcan.gc.ca/en/terms-conditions/open-licence); the credit is the licence's required notice for value-added products (the pack reprojects and simplifies the boundaries). Catalogue 92-160-X, reference guide 92-160-G. Cartographic files: clipped to the shoreline (coastal water belongs to no area) but not generalised, with a vertex every few metres; the build simplifies them (Douglas-Peucker, 10 m, per feature). Published only in Statistics Canada Lambert (EPSG:3347, NAD83); the build unprojects to longitude/latitude and uses NAD83 as WGS84 (1-2 m apart in Canada). The zips (Shapefile) sit on www12.statcan.gc.ca, which answers scripted downloads with a browser check (HTTP 403); 'service' is StatCan's own ArcGIS REST service of the same 2021 cartographic files (layers lpr_000b21s_e etc.), which the build can read instead (--via service). Names are StatCan's official forms, some bilingual ('Greater Sudbury / Grand Sudbury'). The Open Government Portal lists the same files under the Open Government Licence - Canada.

## Local Government Directory (LGD), Ministry of Panchayati Raj

- Credit: Ministry of Panchayati Raj, Government of India, 2022, Local Government Directory (LGD): states, districts, sub-districts, local bodies, and villages and local bodies with PIN codes (reports of 31/10/2026), Open Government Data (OGD) Platform India, 22/07/2022, https://www.data.gov.in/catalog/local-government-directory-lgd. Published under Government Open Data License - India: https://www.data.gov.in/Godl
- Licence: [Government Open Data License - India](https://www.data.gov.in/Godl) (`LicenseRef-GODL-India`)
- Website: https://lgdirectory.gov.in/

Read by no pack since 2026.12. LGD's daily reports of states, districts, sub-districts, urban local bodies (ULBs) and the village and ULB to PIN code tables, from a community mirror's monthly 7z archives of the daily CSVs (github.com/ramSeraph/opendata, release lgd-archive-extra1). Packs up to 2026.11.1 drew the India pack's LGD-keyed states, districts (lgd:state:<code>, lgd:district:<code>), cities (lgd:ulb:<code>) and neighbourhoods from them. The bytes are lgdirectory.gov.in's own reports, whose terms (the Government of India website copyright policy: reproduction only, accurately, no adaptation) the gate refuses (placewise-data research/sources/lgd-directory.md, research/licences/LicenseRef-GoI-Website-Copyright-Policy.md); GODL covers only the copies the Ministry publishes on data.gov.in, which could not be fetched or compared. The maintainer dropped LGD from the build; the six inputs stay archived and locked, blocked from any release, for packbuild.ind.lgd's compare tool and a future data.gov.in source.

## All India Pincode Boundary (Department of Posts, Open Government Data Platform India)

- Credit: Department of Posts, Ministry of Communications, Government of India, 2025, All India Pincode Boundary Geo JSON, Open Government Data (OGD) Platform India, 09/05/2025, https://www.data.gov.in/catalog/all-india-pincode-boundary-geo-json. Published under Government Open Data License - India: https://www.data.gov.in/Godl
- Licence: [Government Open Data License - India](https://www.data.gov.in/Godl) (`LicenseRef-GODL-India`)
- Website: https://www.data.gov.in/catalog/all-india-pincode-boundary-geo-json

The derived states and districts are unions of PIN code areas (each area's district and state from the India Post directory), drawn unsimplified so they answer exactly as the PIN areas do.

Geofenced delivery post office PIN code areas (19,312 polygons) published by the Department of Posts in 2025, with the 'Know Your PIN Code' portal, under GODL-India, which permits use, adaptation and redistribution, commercial or not, with attribution to the provider, source and licence. The official catalogue page (data.gov.in) and its AIKosh copies (https://aikosh.indiaai.gov.in/home/datasets/details/all_india_pincode_boundary_geo_json.html, https://aikosh.indiaai.gov.in/home/datasets/details/delivery_post_office_pincode_boundary.html) offer no file that can be fetched automatically: data.gov.in refused or blocked automated requests from the build machine in November 2026 and was reported returning 404 for this resource in May 2026, and AIKosh downloads go through a click-through. The build therefore fetches boundary_mirror, a copy of the official file All_India_pincode_Boundary-19312.geojson (90,323,809 bytes, git blob 6a73f2dfc85b9c7657b24c6523e8ca882cb4a8c7, byte-identical in three unrelated GitHub repositories), pinned to a commit, or takes a manually downloaded official copy (--pincode-boundaries). GeoJSON in WGS84 longitude/latitude (CRS84); properties Pincode, Office_Name, Division, Region, Circle, text padded with trailing spaces. It carries no district or state: the build joins those from the All India Pincode Directory. Boundaries are carried as published by the Department of Posts, a Government of India body, so any official-versus-de-facto question follows India's official view; the areas are delivery zones, not administrative units, and do not nest inside states or districts.

India's curated regions are drawn as unions of PIN code areas grouped by district, since no district polygons are openly licensed.

## All India Pincode Directory (Department of Posts, Open Government Data Platform India)

- Credit: Department of Posts, Ministry of Communications, Government of India, 2020, All India Pincode Directory (resource "All India Pincode Directory till last month", copy of May 2024), Open Government Data (OGD) Platform India, 04/12/2020, https://www.data.gov.in/catalog/all-india-pincode-directory. Published under Government Open Data License - India: https://www.data.gov.in/Godl
- Licence: [Government Open Data License - India](https://www.data.gov.in/Godl) (`LicenseRef-GODL-India`)
- Website: https://www.data.gov.in/catalog/all-india-pincode-directory

Each PIN area's district and state: the ones most of its offices are filed under (a PIN area without offices takes its neighbour's by longest shared border). District ids are indiapost:district:<ISO 3166-2>:<slug of the shown name>; the names are the directory's, in title case, unless the curated names dataset knows the district by a newer name or another spelling.

Every post office with its PIN code, office type (HO, SO, BO), delivery status, division, region, circle, district, state and, for most offices, a latitude and longitude, published under GODL-India (use, adaptation and redistribution allowed with attribution). The official file is the CSV download of data.gov.in resource 'All India Pincode Directory till last month' (API resource 5c2f62fe-5afa-4119-a499-fec9d604d5bd, which needs a free data.gov.in API key); data.gov.in refused or blocked automated requests from the build machine in November 2026. The build therefore fetches directory_mirror, a copy of that CSV taken from data.gov.in in May 2024 and pinned to a commit, or takes a manually downloaded current CSV (--pincode-directory). District and state names are upper case as published. Coordinates are WGS84; placeholder values (NA, 1/1, blanks) and points outside India's extent are dropped, not repaired. Districts and states are the Department of Posts' own assignment of each office.

The directory's district column decides which PIN areas make up a district.

## placewise curated datasets: names and airports (datasets/names, datasets/airports)

- Credit: placewise curated datasets, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://github.com/amolvenkataraman/placewise-data/tree/main/datasets

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): per state and district (by state and name), the name placewise shows, former names with the year of the rename and other spellings in use, each citing the notification or a page citing it; LGD codes are kept only as references.

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): the Traditional Chinese names of Hong Kong's 18 districts as the District Councils Ordinance (Cap. 547) gives them (datasets/names/hkg.json), where Natural Earth's are wrong or short.

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): the names people type for places (airport codes, short forms, nicknames, former names, with the GeoNames alternate names to drop), each code citing its OurAirports page and each former name a page on the rename; India's former state and city names (datasets/names/ind.json); and the city each major airport serves (datasets/airports/served.json).

## National Land Numerical Information: Administrative Areas (N03), MLIT Japan

- Credit: 「国土数値情報（行政区域データ）」（国土交通省）を加工して作成 / Processed from National Land Numerical Information (Administrative Areas, N03, 2026-01-01), Ministry of Land, Infrastructure, Transport and Tourism, Japan, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html

Licence per the dataset page: 'このデータの使用許諾条件: オープンデータ（CC_BY_4.0）'. Prefectures and municipalities (市区町村, wards of designated cities separately), reference date 2026-01-01, JGD2011 geographic. Built from GSI's Digital Map (Fundamental Geospatial Data) administrative boundaries (測量法に基づく国土地理院長承認（複製）). Includes the Northern Territories municipalities and Takeshima under Okinoshima town as Japan administers on paper: Japan's official view, usable for the official-boundary view as well as for admin2.

Names: the official Japanese names of Japan's 47 prefectures (N03_001) and municipalities and wards (N03_003, N03_004), keyed by the 5-digit municipal code (N03_007); the attribute table only, read from the zip. Japan's national names authority for these units, so its names rank first for them.

## Statistical sectors of Belgium 2026, Statbel

- Credit: Statbel (Directorate-general Statistics - Statistics Belgium), Statistical sectors 2026, file of 2026-06-23, https://statbel.fgov.be/en/open-data/statistical-sectors-2026, CC BY 4.0; municipal borders by the General Administration of Patrimonial Documentation (FPS Finance); joined into communes and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://statbel.fgov.be/en/open-data/statistical-sectors-2026

Licence per https://statbel.fgov.be/en/open-data (read 2026-12-25): "Statbel's open data are published under the Creative Commons Attribution 4.0 license (CC BY 4.0)." The zip's own "Licence open data" (2015) asks for the source and the date of the last update. 20,781 statistical sectors, each with its commune, province and region; 565 communes joined from them (packbuild/municipal_borders/read/members.py). Belgian Lambert 2008 (EPSG:3812), accuracy 1/10,000.

## Verwaltungsgebiete 1:250 000 (VG250), Ebenen, Stand 01.01., BKG

- Credit: © BKG (2026) dl-de/by-2-0 (www.govdata.de/dl-de/by-2-0), Verwaltungsgebiete 1:250 000 (VG250), Stand 01.01.2026, https://gdz.bkg.bund.de/index.php/default/verwaltungsgebiete-1-250-000-ebenen-stand-01-01-vg250-ebenen-01-01.html; Datenquellen: https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_vg_nuts.pdf; Daten geändert
- Licence: [Datenlizenz Deutschland - Namensnennung - Version 2.0](https://www.govdata.de/dl-de/by-2-0) (`DL-DE-BY-2.0`)
- Website: https://gdz.bkg.bund.de/index.php/default/verwaltungsgebiete-1-250-000-ebenen-stand-01-01-vg250-ebenen-01-01.html

Open data of the Federal Agency for Cartography and Geodesy under the Datenlizenz Deutschland - Namensnennung 2.0. Länder, Regierungsbezirke, Kreise (400 incl. kreisfreie Städte) and Gemeinden, reference date 1 January (01.01.2026 edition, updated 29.07.2026), UTM32s (EPSG:25832) GeoPackage. The 'aktuell' URL moves with each edition; the lockfile pins the bytes.

## ADMIN EXPRESS COG CARTO, IGN

- Credit: IGN, ADMIN EXPRESS COG CARTO 4.0, édition 2026-01-01: original data downloaded from https://geoservices.ign.fr/adminexpress, updated on 2026-01-01; transformed by placewise. Licence Ouverte / Open Licence 2.0 (Etalab)
- Licence: [Licence Ouverte / Open Licence 2.0 (Etalab)](https://www.data.gouv.fr/pages/legal/licences/etalab-2-0) (`etalab-2.0`)
- Website: https://geoservices.ign.fr/adminexpress

Régions, départements (101 incl. overseas), arrondissements, EPCI and communes matching the Code officiel géographique of 1 January 2026; CARTO is the generalised edition for maps, WGS84 for all of France incl. overseas. IGN data are open under the Licence Ouverte 2.0 since 2021.

## Woonplaatsen of the Basisregistratie Adressen en Gebouwen (BAG), Kadaster

- Credit: Kadaster, Basisregistratie Adressen en Gebouwen (BAG), woonplaatsen of 2026-12-25, PDOK, CC0 1.0
- Licence: [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (`CC0-1.0`)
- Website: https://service.pdok.nl/lv/bag/wfs/v2_0?service=WFS&request=GetCapabilities

The service's capabilities (read 2026-12-25): AccessConstraints "https://creativecommons.org/publicdomain/zero/1.0/deed.nl", Fees "none". 2,503 woonplaatsen, the place names of Dutch addresses, each designated by its gemeente. The service is live and answers 1,000 rows at a time: the locked file is three pages one after another, as answered on 2026-12-25, and can't be downloaded again.

## Bestuurlijke Gebieden 2026, Kadaster

- Credit: Kadaster, Bestuurlijke Gebieden 2026 (Basisregistratie Kadaster), PDOK, https://service.pdok.nl/kadaster/brk-bestuurlijke-gebieden/atom/bestuurlijke_gebieden.xml, CC BY 4.0; joined into provinces and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://service.pdok.nl/kadaster/brk-bestuurlijke-gebieden/atom/bestuurlijke_gebieden.xml

The feed's rights (read 2026-12-25): "https://creativecommons.org/licenses/by/4.0/deed.nl". 342 gemeenten of 2026, each with its province's code; Dutch national grid (EPSG:28992). Without Bonaire, Saba and Sint Eustatius.

## Local Authority Districts (December 2025) Boundaries UK BGC, ONS Open Geography

- Credit: Source: Office for National Statistics licensed under the Open Government Licence v.3.0. Contains OS data © Crown copyright and database right 2025
- Licence: [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) (`OGL-UK-3.0`)
- Website: https://geoportal.statistics.gov.uk/

361 local authority districts of the UK (England, Wales, Scotland, Northern Ireland), December 2025, generalised (20 m) and clipped to the coastline (BGC), GeoJSON in WGS84. The ONS Open Geography Portal's standard attribution includes the Ordnance Survey notice. The download URL redirects to a cached export; the lockfile pins the bytes.

## Australian Statistical Geography Standard (ASGS) Edition 3 digital boundary files, ABS

- Credit: Australian Bureau of Statistics, ASGS Edition 3 digital boundary files (Local Government Areas 2025, States and Territories 2021), © Commonwealth of Australia, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files

Access constraints on the download page: 'Copyright Commonwealth of Australia administered by the ABS. Unless otherwise noted, content is licensed under a Creative Commons Attribution 4.0 International licence.' LGAs are the ABS approximation of gazetted local government areas from mesh blocks, updated yearly; GDA2020 geographic.

## Administrative boundaries of Taiwan (county, township and village), National Land Surveying and Mapping Center, MOI

- Credit: 內政部國土測繪中心 2025 直轄市、縣市界線(TWD97經緯度)、鄉鎮市區界線(TWD97經緯度)；2026 村里界圖(TWD97經緯度) / National Land Surveying and Mapping Center, Ministry of the Interior, 2025 county and township boundaries, 2026 village boundaries. 此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出 / made available under the Open Government Data License, version 1.0: https://data.gov.tw/license
- Licence: [Open Government Data License, version 1.0 (Taiwan)](https://data.gov.tw/license) (`OGDL-Taiwan-1.0`)
- Website: https://data.gov.tw/dataset/7441

data.gov.tw datasets 7442 (counties), 7441 (townships) and 7438 (villages), licence code 1 = Open Government Data License v1.0, cost free; the files sit on TGOS (www.tgos.tw), which answered every scripted request with HTTP 403 on 2026-12-15 (also its home page): download in a browser and archive with python -m packbuild.sources add. Counties and townships are the 2025-03-18 (民國114年) edition; villages are updated yearly (data.gov.tw modified 2026-11-30). TWD97 geographic (EPSG:3824, equal to WGS84 within a metre). Names in Traditional Chinese (COUNTYNAME, TOWNNAME, VILLNAME) and the ministry's official English (COUNTYENG, TOWNENG, VILLENG, e.g. 'Xinyi District', 'Wushun Vil.'). The township and village files each carry an exclave in a file of its own (Town_Majia_Sanhe, Village_Sanhe: Sanhe village of Majia township), which the twn build joins to its unit; 206 village polygons are unassigned ground (NOTE 未編定村里, no code or name) and are left out. Covers the areas the ROC administers, including Kinmen and Lienchiang (Matsu) counties. county_gml is the same county edition in GML (data.gov.tw 7442's other resource): archived and locked as a reference copy, not read by the build.

## Confini delle unità amministrative a fini statistici, 1 January 2026, Istat

- Credit: Istat (Istituto Nazionale di Statistica), Confini delle unità amministrative a fini statistici al 1° gennaio 2026, https://www.istat.it/it/archivio/222527, CC BY 4.0; joined into provinces and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.istat.it/it/archivio/222527

The publisher's own file, the detailed edition (EPSG:32632). Its legal notes (https://www.istat.it/note-legali/, read 2026-12-25): "Salvo diversa indicazione, tutti i contenuti pubblicati su questo sito sono soggetti alla licenza Creative Commons – Attribuzione – versione 4.0". 7,896 comuni with the 110 units of the second level as of the Sardinian reform of 1 January 2026.

## RÚIAN, the register of territorial identification, addresses and real estate, ČÚZK

- Credit: © ČÚZK, 2026: Český úřad zeměměřický a katastrální, RÚIAN, state of 24 December 2026, https://services.cuzk.cz/shp/stat/, CC BY 4.0, terms: https://cuzk.gov.cz/Predpisy/Podminky-poskytovani-prostor-dat-a-sitovych-sluzeb/Podminky-poskytovani-prostorovych-dat-CUZK.aspx; joined into kraje and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://services.cuzk.cz/shp/stat/

The publisher's own file (S-JTSK, EPSG:5514): 6,258 obce, each with its okres and kraj. The service writes the file again every day, so the locked one can't be downloaded again. ČÚZK's terms: https://cuzk.gov.cz/Predpisy/Podminky-poskytovani-prostor-dat-a-sitovych-sluzeb/Podminky-poskytovani-prostorovych-dat-CUZK.aspx (read 2026-12-25).

## Administrative enheter kommuner, Kartverket

- Credit: © Kartverket (https://www.kartverket.no), Administrative enheter kommuner, 17 December 2026, CC BY 4.0; joined into fylker and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.kartverket.no

The publisher's own file (EPSG:25833): 357 kommuner of 15 fylker, out to the territorial limit. The service writes it again from time to time under the same address, so the locked one can't be downloaded again later. Terms: https://www.kartverket.no/api-og-data/vilkar-for-bruk (read 2026-12-25).

## Register prostorskih enot (register of spatial units), GURS

- Credit: Geodetska uprava Republike Slovenije, Register prostorskih enot, 20. 12. 2026, https://www.e-prostor.gov.si, CC BY 4.0; GeoJSON by the stefanb/gurs-rpe project; simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.e-prostor.gov.si

Read from a copy on GitHub (stefanb/gurs-rpe, commit 8e3f906 of 2026-12-20), updated weekly from GURS. Compared with GURS's own service (ipi.eprostor.gov.si) on 2026-12-25: all 212 občine have the same borders. GURS's terms (https://www.e-prostor.gov.si/fileadmin/struktura/Preberi_me.docx, read 2026-12-25) put its data under CC BY 4.0 for any use, and ask for the authority, the kind of data and its date at every publication.

## Gliederung Österreichs in Gemeinden, 1 January 2026, Statistik Austria

- Credit: Datenquelle: Statistik Austria - data.statistik.gv.at, Gliederung Österreichs in Gemeinden, 1 January 2026, CC BY 4.0; joined into Länder and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://data.statistik.gv.at/web/meta.jsp?dataset=OGDEXT_GEM_1

Licence per the publisher's page (read 2026-12-25): "Lizenz Creative Commons Namensnennung 4.0 International". The publisher's own file (EPSG:31287), 2,114 units: 2,091 Gemeinden and the 23 districts of Vienna, joined here into the city. The service writes the time into every zip it sends, so only an archived copy has the checksum in the lock; the borders in it are the same each time.

## Limites administratives du Grand-Duché de Luxembourg, Administration du cadastre et de la topographie

- Credit: Administration du cadastre et de la topographie (Luxembourg), Limites administratives, 5 December 2026, https://data.public.lu, CC0 1.0
- Licence: [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (`CC0-1.0`)
- Website: https://data.public.lu/en/datasets/limites-administratives-du-grand-duche-de-luxembourg/

The publisher's own file (EPSG:2169), written again every month: the 100 communes since 1 September 2023. The portal gives its licence as Creative Commons Zero (CC0).

## Municipality-based statistical units 2026, Statistics Finland

- Credit: Source: Statistics Finland, municipalities and regions of 1 January 2026 (1:1,000,000), downloaded from its interface service (geo.stat.fi) on 25 December 2026 with the licence CC BY 4.0; simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://stat.fi/en/services/statistical-data-services/open-data-and-interfaces/interface-use-of-geographic-data

The publisher's own service (EPSG:3067): 308 kunta and 19 maakunta; Åland's 16 kunta are left out, as Åland has a country code of its own. The service writes the time into every answer, so the locked file can't be downloaded again. Terms: https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use (read 2026-12-25).

## Carta Administrativa Oficial de Portugal 2025 (CAOP2025), Direção-Geral do Território

- Credit: Fonte: Direção-Geral do Território (DGT), Carta Administrativa Oficial de Portugal 2025 (CAOP2025), https://www.dgterritorio.gov.pt/cartografia/cartografia-tematica/caop, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); joined into distritos and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.dgterritorio.gov.pt/cartografia/cartografia-tematica/caop

The publisher's own services: 308 municípios, the Azores and Madeira among them, on 31 December 2025. They write the time into every answer, so the locked files can't be downloaded again. Terms: the metadata of its three parts, https://snig.dgterritorio.gov.pt/rndg/srv/por/catalog.search#/metadata/198497815bf647ecaa990c34c42e932e (mainland), d9ca5eef-9860-4f5b-99a8-10661208d727 (Azores), 78aef3be-0232-43ad-9dd5-fcdce15da03f (Madeira) (read 2026-12-25).

## IS 50V Mörk (boundaries), Náttúrufræðistofnun

- Credit: "IS 50V Mörk" (18 December 2026) by Náttúrufræðistofnun (Natural Science Institute of Iceland), https://www.natt.is, is licensed under CC BY 4.0; joined into regions and simplified by placewise
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://gatt.natt.is/geonetwork/srv/eng/catalog.search#/metadata/A1919501-BA1F-4AEE-ABB8-00A3217258AA

The publisher's own service (EPSG:3057): 61 municipalities. It writes the time into every answer, so the locked file can't be downloaded again. Terms: https://www.natt.is/en/resources/open-data and the dataset's metadata (read 2026-12-25).

## GeoNames

- Credit: GeoNames (geonames.org), CC BY 4.0. UK postal codes: Contains Royal Mail data Royal Mail copyright and database right 2022.
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.geonames.org

The world pack's country_facts layer takes capital, area, population, top-level domain, calling code, postal code format, languages and neighbours from countryInfo.txt, each country's IANA time zones from timeZones.txt, and the capital's coordinates from cities1000 (the PPLC city). countryInfo gives no reference year for its population and area figures, so the layer carries none.

Names: every alternate name of the GeoNames features the packs reference (cities, towns, admin1 and countries by geonameid), with its ISO 639 language code and the preferred, short, colloquial and historic flags; the 'wkdt' rows link a feature to its Wikidata item, used to join Wikidata's labels.

Places with population 1000+. Each city carries an IANA time zone, used for time zones until a boundary pack exists. alternateNamesV2 (all alternate names, streamed from the zip) gives the world pack's alias columns on cities, admin1 and countries: English names, abbreviations, IATA codes attached to cities and short names; historic names only where a curated dataset confirms them (packbuild.world_aliases).

GeoNames postal codes for about 120 countries (export/zip/allCountries.zip: one row per code and place, with admin names and a point), under CC BY 4.0 per its readme, rebuilt daily. The optional world-postal pack keeps them as points (they are not areas, so a lookup reports the nearest code within a per-country reach, never that a point is inside one), leaving out: the United States, Canada and India, whose country packs carry postal areas; Singapore, Portugal and the United Arab Emirates, whose files have no documented source (the UAE has no postcode system); Hong Kong and Macau, whose single codes are placeholders; Northern Ireland's codes (BT), which fall under Land and Property Services' terms (internal business use only), not the Royal Mail licence of the rest of the UK file ("Contains Royal Mail data Royal Mail copyright and database right 2022"); and business-mail CEDEX codes. Per the readme the file keeps only part of some countries' codes: the UK's outward codes (SW1A) and the Netherlands' four digits, the first part in Chile, Ireland and Malta, Chinese codes ending in 00, Argentina's first five characters and Brazil's major codes only. Points are mostly the place name's coordinates or the centre of the code's addresses (the accuracy column), so a code's point can sit a few km from parts of its area; Crown Dependency (GG, JE, IM) rows have no documented source either and are kept, flagged here.

GeoNames postal codes for the United States (export/zip/US.zip: 41,490 ZIP Codes with the USPS default city name, state, county and a centroid), under CC BY 4.0 per its readme. The US pack takes a ZCTA's postal city from it only where ZIP Code Business Patterns has no row for the ZIP Code (about 2,700 of 33,791 ZCTAs, mostly rural residential ones); the readme does not name the upstream source of the US file.

## Unicode CLDR (Common Locale Data Repository), cldr-json 49.0.0

- Credit: Unicode Common Locale Data Repository (CLDR), Copyright © 2001-2026 Unicode, Inc., Unicode License v3
- Licence: [Unicode License v3](https://www.unicode.org/license.txt) (`Unicode-3.0`)
- Website: https://cldr.unicode.org

The cldr-json packages (github.com/unicode-org/cldr-json), pinned to release 49.0.0. Currency per territory (the first current legal tender in currencyData, an ISO 4217 code; also the package's offline currency_codes table) with its English name and symbols; measurement system (CLDR 'UK' is read as imperial-mixed) and first day of the week per territory, falling back to CLDR's world default (001) as CLDR does; and the short date pattern of each territory's likely locale (likelySubtags 'und-XX'), read from '<dates><locale>/ca-gregorian.json'. cldr-json locale files are resolved, so a regional locale already carries what it inherits. CLDR has no driving side. territoryInfo (each territory's languages with their population share and official status) seeds the curated language policy dataset (packbuild.languages seed); the dataset, not CLDR, is what placewise reads.

Names: CLDR 49's territory names (common/main/<locale>.xml, with -alt-short and -alt-variant forms) and subdivision names (common/subdivisions/<locale>.xml) in every locale, and territoryInfo's official and de facto official languages (common/supplemental/supplementalData.xml). The release's XML (cldr-common-49.zip, the same release as the cldr-json 49.0.0 files the other purposes read) is one download instead of one per locale; its LICENSE is the Unicode License v3.

## Wikidata

- Credit: Wikidata (wikidata.org), CC0
- Licence: [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (`CC0-1.0`)
- Website: https://www.wikidata.org

Driving side (property P1622, values Q11920728 left and Q14565199 right) of every item with an ISO 3166-1 alpha-2 code (P297), leaving out deprecated statements and ones with an end time (P582). A code whose current statements disagree gets no driving side. The query result is cached on the first build; rebuilding with --refresh asks again.

Names: labels, aliases, official names (P1448), native labels (P1705) and short names (P1813) in every language of the Wikidata items the packs reference (by QID where a layer stores one; through GeoNames' 'wkdt' links, Natural Earth's WIKIDATAID or the notable layer's IATA and ICAO codes otherwise). Asked from QLever's Wikidata endpoint by POST in batches of item ids (VALUES), one TSV answer per batch: an input of kind 'pages' whose folder holds page-NNNN.tsv and ids.txt, the item ids asked (packbuild.localnames.sources.wikidata). entity_q148: the People's Republic of China's item (Q148) as JSON, read by hand for its official names (P1448) in each language, which the TW view names it by (placewise-data decision 0051, datasets/worldviews/names.json); not read by the build.

One SPARQL query per kind of place (packbuild/sources/notable/kinds.py holds the class allowlist and builds these URLs; a test keeps them equal), run on QLever's Wikidata endpoint (qlever.dev, University of Freiburg; an academic service without an SLA, much faster than WDQS, which times out on classes this big) and cached as TSV with a sidecar (URL, SHA-256, retrieval date), so a rebuild reads the cache offline. Items of the classes or their subclasses with a coordinate, an English label and at least one sitelink, never dissolved, demolished or closed (P576, P3999). Country (P17) is informational only: the boundary layers and the chosen worldview decide where a place is.

English names for eur-parks: the English label of the item whose WDPA id (P809) is the site's natDAId ('Plitvice Lakes National Park' for Plitvička jezera, 'Swiss National Park' for Nationalpark), the oldest item when several share one id. Run on QLever's Wikidata endpoint as TSV (WDQS cuts the 112k-row answer off at its 60 s limit when busy).

Parks known only by a point: items that are national parks or tiger reserves of India (or subclasses), wildlife refuges, and India's protected areas, with an English label, a coordinate (P625) and no dissolution date, outside the US and Canada (whose parks have outlines in usa-parks and can-parks). The radius is that of a circle of the item's area (P2046), capped at 30 km; such parks are only ever 'near' (in the area of), never 'within'. Country (P17) is read only to leave out the US and Canada: the packs carry no park's country, which comes from the boundary layers and the chosen worldview.

English names of lakes (Q23397), reservoirs (Q131681), lagoons (Q187223), salt lakes (Q188025), marine lakes (Q1898470), artificial lakes (Q3215290) and crater lakes (Q204324) that have coordinates and an English Wikipedia article, two queries (about 14,000 and 4,000 items, November 2026). An item names a HydroLAKES outline its point falls in when neither Natural Earth nor another item already names it (Dal Lake, Wular Lake, Loktak Lake).

## placewise curated datasets: country groups (datasets/country_groups)

- Credit: placewise curated datasets, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://github.com/amolvenkataraman/placewise-data/tree/main/datasets

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): continents, UN M49 regions, business regions, unions and treaties with dated memberships, each group citing its own source. The package's offline groups table is generated from it.

## GHSL population grid (GHS-POP R2023A), European Commission Joint Research Centre

- Credit: © European Union, 1995-2026, GHSL (JRC), CC BY 4.0; Schiavina M., Freire S., MacManus K. (2023): GHS-POP R2023A, doi:10.2905/2FF68A52-5B5B-4A22-8F40-C41DA8332CFE
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php

Residential population per cell, the 2020 epoch at 1 km in World Mollweide (ESRI:54009), 322 MB zip: GPWv4.11 census counts disaggregated to cells by GHSL built-up volume. The folder's copyright.txt: '(c) European Union, 1995-2026 ... Any copyright and/or sui generis right on the dataset is licensed under the Creative Commons Attribution 4.0 International (CC BY 4.0) licence. Reuse is allowed provided appropriate credit is given and any changes are indicated.' Used only to weight coverage: cells are summed into blocks, each block is placed by its centre, and only per-country shares are published (packbuild.coverage); no grid values are redistributed. Read without GDAL (packbuild/sources/ghsl/geotiff.py). The same epoch and projection as the ghsl settlement grid, whose classes are computed from this population grid.

## Natural Earth 1:10m Physical Vectors

- Credit: Made with Natural Earth. Free vector and raster map data @ naturalearthdata.com.
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://www.naturalearthdata.com

Names: the NAME_<lang> columns of seas, lakes and rivers, joined by WIKIDATAID.

Public domain (naturalearthdata.com/about/terms-of-use). Version 5.1 marine polygons (geography_marine_polys: 306 seas, gulfs, bays, straits and ocean halves covering the whole ocean, 271 with Wikidata ids), lakes with the North America and Europe supplements, and river centerlines with the same supplements. Marine names are name_en (from Wikidata labels) except oceans and rivers, which keep name ('North Atlantic Ocean' where name_en says 'Atlantic Ocean'); lakes keep name, which holds the generic ('Lake Ontario' where name_en says 'Ontario'); unnamed features and lake centerlines are left out. namealt holds alternatives such as Persian Gulf / Arabian Gulf and Sea of Japan / East Sea (aliases; per-worldview water names are not applied yet). These replace the Marine Regions IHO Sea Areas, which are CC BY-NC-SA 4.0 (non-commercial: rejected).

## GEOnet Names Server (GNS), US National Geospatial-Intelligence Agency

- Credit: Toponymic information is based on the Geographic Names Database, containing official standard names approved by the United States Board on Geographic Names and maintained by the National Geospatial-Intelligence Agency. The National Geospatial-Intelligence Agency name, initials, and seal are protected by 10 United States Code § 425.
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://geonames.nga.mil/geonames/GNSHome/welcome.html

Names outside the United States approved by the US Board on Geographic Names: approved (N), conventional (C, English), variant (V) and non-Roman-script (NS, VS) names of populated places, administrative divisions, water and terrain, with the BGN romanization used. A work of the US Government (17 U.S.C. 105). The host geonames.nga.mil did not resolve or accept connections from the build machine on 2026-12-15 (DNS failure; TLS reset on its published addresses): the input is registered but not archived.

## Postal code data in romaji (郵便番号データ（ローマ字）, KEN_ALL_ROME), Japan Post

- Credit: 郵便番号データ（ローマ字） / Postal code data in romaji, Japan Post (日本郵便株式会社)
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://www.post.japanpost.jp/service/search/zipcode/download/roman-zip.html

Japan Post's postal code file with each address's prefecture, municipality and town in kanji and in Hepburn romaji (upper case, cut at 35 characters), Shift_JIS CSV, updated about once a year. The download page: '郵便番号データに限っては日本郵便株式会社は著作権を主張しません。自由に配布していただいて結構です。' (Japan Post claims no copyright in the postal code data; it may be distributed freely). Names: romanised prefecture and municipality names (tag ja-Latn, kind transliteration), joined to N03 by their kanji names.

## 전국 법정동 (legal-dong code list), Ministry of Land, Infrastructure and Transport, Korea

- Credit: 국토교통부_전국 법정동 / Ministry of Land, Infrastructure and Transport (Korea), nationwide legal-dong codes, data.go.kr 15063424
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://www.data.go.kr/data/15063424/fileData.do

Every legal-dong code (10 digits) with its province (시도명), city or county (시군구명), town (읍면동명) and village (리명) names in Korean, with creation dates; CSV, about 49,000 rows (edition 2026-07-29). data.go.kr lists the dataset's 이용허락범위 (scope of permitted use) as '제한 없음' (no restriction), the label it gives works that public bodies release for free use without conditions under the Copyright Act's article 24-2 (공공저작물의 자유이용). Names: official Korean names of provinces and of cities, counties and districts, joined to admin1 and cities by name within their province. The file's id (atchFileId) changes when the portal posts a new edition.

## 地名譯寫資料 (place name romanization data), Department of Land Administration, Ministry of the Interior (Taiwan)

- Credit: 內政部地政司 2025 地名譯寫資料 / Department of Land Administration, Ministry of the Interior, 2025, place name romanization data. 此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出 / made available under the Open Government Data License, version 1.0: https://data.gov.tw/license
- Licence: [Open Government Data License, version 1.0 (Taiwan)](https://data.gov.tw/license) (`OGDL-Taiwan-1.0`)
- Website: https://data.gov.tw/dataset/7064

About 96,000 place names (villages and other administrative areas, settlements, streets, landmark facilities, mountains, lakes and other natural features) in Traditional Chinese with Tongyong and Hanyu Pinyin and the ministry's recommended English form, with county and township names and codes; UTF-8 CSV (edition 2025-05-28), licence code 1 on data.gov.tw (Open Government Data License, version 1.0). Names: official Traditional Chinese names (zh-Hant-TW) and the recommended romanisations (zh-Latn-pinyin, transliteration; en where the recommendation adds an English generic), joined to admin1 by county code and to cities and other features by name within their county.

## QRank

- Credit: QRank (qrank.toolforge.org), CC0
- Licence: [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (`CC0-1.0`)
- Website: https://qrank.toolforge.org

Page views of each Wikidata item over the 52 weeks before 13 December 2026, summed across Wikimedia projects (version 2026-12-13, 126,315,394 bytes, SHA-256 c87bacaf2681630846a87ae45bc3d6bdddb4903a29cbbaad23182160efc08881 as listed in its datapackage.json). Moved from 2026-11-15 on 2026-12-15, when that file had gone upstream. QRank keeps only its three newest files, so the dated URL disappears within weeks: rebuilds read the cached copy; to move on, bump the date here. The dedication: 'The QRank data is dedicated to the Public Domain via Creative Commons Zero 1.0.'

## National Park Service Administrative Boundaries of National Park System Units

- Credit: National Park Service, Land Resources Division (public domain)
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://irma.nps.gov/DataStore/Reference/Profile/2321443

Works of the US federal government are not subject to copyright (17 U.S.C. 105); data.gov labels the dataset with the US public domain mark. Read from the Land Resources Division's ArcGIS feature service (layer nps_boundary, the same administrative boundaries IRMA publishes as a File Geodatabase, which placewise can't read without GDAL), in Web Mercator, generalised by the service to 10 m (maxAllowableOffset). Ids are nps:<UNIT_CODE> (nps:YOSE).

## USDA Forest Service Administrative Forest Boundaries

- Credit: USDA Forest Service (public domain)
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://data.fs.usda.gov/geodata/edw/datasets.php

A US federal work (17 U.S.C. 105); the FGDC metadata's access constraints are 'None' and its use constraints a no-warranty disclaimer. Shapefile in NAD83 longitude/latitude, read as WGS84 (1-2 m apart in the US), simplified by the build to 10 m. One feature per administrative forest (the unit the Forest Service runs, which can join several proclaimed forests); ids are usfs:<FORESTORGCODE>.

## Protected Areas Database of the United States (PAD-US) 4.1

- Credit: U.S. Geological Survey (USGS) Gap Analysis Project (GAP), 2024, Protected Areas Database of the United States (PAD-US) 4.1: U.S. Geological Survey data release, https://doi.org/10.5066/P96WBCHS
- Licence: Public domain (no copyright conditions) (`LicenseRef-public-domain`)
- Website: https://www.sciencebase.gov/catalog/item/652d4fc5d34e44db0e2ee45e

ScienceBase rights: 'Public Domain.' The credit is USGS's requested citation (not a legal requirement). PAD-US 4.1 (published 2025-03-31) ships as a File Geodatabase only, so the build reads USGS's own ArcGIS feature services of the same edition: the Fee layer (PADUS4_1FeeManagers) for state parks, state and local conservation and recreation areas and local parks, and the Proclamation layer for national wildlife refuges, in Web Mercator, generalised by the service to 10 m. USGS: not for regulatory use, not finer than 1:24,000. PAD-US has no persistent unit ids; the build derives pad-us:<state>:<designation type>:<name>:<geohash> ids (docs/parks.md).

## Canadian Protected and Conserved Areas Database (CPCAD), December 2025

- Credit: Contains information licensed under the Open Government Licence – Canada. Environment and Climate Change Canada, Canadian Protected and Conserved Areas Database (CPCAD), December 2025.
- Licence: [Open Government Licence - Canada 2.0](https://open.canada.ca/en/open-government-licence-canada) (`OGL-Canada-2.0`)
- Website: https://open.canada.ca/data/en/dataset/6c343726-1e92-451a-876a-76e17d398a1c

The Open Government Portal record and the map service's copyright text give the Open Government Licence - Canada. The database is published as a File Geodatabase, so the build reads ECCC's map service of it in its native EPSG:3978 (NAD83 / Canada Atlas Lambert), generalised by the service to 10 m, and unprojects it (packbuild/projection.py; NAD83 used as WGS84). Only public protected areas are kept: private, NGO and habitat-only designations and OECMs are dropped (docs/parks.md). Ids are cpcad:<PARENT_ID>. CPCAD has no city parks apart from some municipal natural areas and British Columbia's municipal parks.

## Nationally designated areas for public access (vector data), July 2026 (version 24)

- Credit: European Environment Agency (EEA), Nationally designated areas for public access (vector data) - July 2026, https://doi.org/10.2909/028003e7-7585-4d69-92fc-7f81e0cc2340 (CC BY 4.0)
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://sdi.eea.europa.eu/catalogue/srv/eng/catalog.search#/metadata/028003e7-7585-4d69-92fc-7f81e0cc2340

The record's licence: 'License CC-BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Copyright holder: European Environment Agency (EEA).' The nationally designated areas (formerly CDDA) the 38 Eionet countries report, the official European source behind the WDPA; the public version leaves out sites the EEA may not publish (some or all of Estonia's, Ireland's and Türkiye's: Türkiye has none) and has no United Kingdom since 2021. The continental-Europe GeoPackage (1.7 GB, EPSG:3035 ETRS89-LAEA, read with sqlite3 and unprojected by packbuild/projection.py, ETRS89 used as WGS84), its ProtectedSite outlines joined to DesignatedArea and DesignationType; simplified by the build to 10 m. Each new version has a new catalogue record and share link (look up 'Nationally designated areas for public access (vector data)'). Ids are eea:<natDAId> (the site code, which is also its WDPA id); names are the national ones as reported, English where Wikidata has an English label for the WDPA id (docs/parks.md). Natura 2000 is not used: it repeats these sites under habitat names, and NatDA already holds the national parks, nature parks and reserves people name.

## Overture Maps places: business and public places with their address text

- Credit: Overture Maps Foundation (overturemaps.org), places from Meta, Microsoft, BrightQuery, Uberall, PinMeTo and others, CDLA Permissive 2.0
- Licence: [Community Data License Agreement - Permissive - Version 2.0](https://cdla.dev/permissive-2-0/) (`CDLA-Permissive-2.0`)
- Website: https://overturemaps.org

Read in place from the release's public files, a few columns of a country's rows. Only rows whose every source is under CDLA Permissive 2.0 (packbuild/drawn/licences.py): Foursquare and AllThePlaces rows are left out. No row reaches a pack: only borders inferred from many of them.

## GHSL Settlement Model grid (GHS-SMOD R2023A), European Commission Joint Research Centre

- Credit: © European Union, 1995-2026, GHSL (JRC), CC BY 4.0; Schiavina M., Melchiorri M., Pesaresi M. (2023): GHS-SMOD R2023A, doi:10.2905/A0DF7A6F-49DE-46EA-9BDE-563437A6E2BA
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://human-settlement.emergency.copernicus.eu/ghs_smod2023.php

The 2020 epoch of the Degree of Urbanisation grid (1 km, World Mollweide ESRI:54009), 36 MB zip. The folder's copyright.txt: '(c) European Union, 1995-2026 ... Any copyright and/or sui generis right on the dataset is licensed under the Creative Commons Attribution 4.0 International (CC BY 4.0) licence. Reuse is allowed provided appropriate credit is given and any changes are indicated.' Changes: urban centres (class 30) and dense and semi-dense urban clusters (23, 22) traced into outlines, cut at Natural Earth's borders, simplified, unprojected and named from GeoNames; populations from the zip's own urban centre and dense urban cluster extracts (packbuild.towns). The grid is read without GDAL (packbuild/sources/ghsl/geotiff.py: BigTIFF, LZW tiles). Releases are immutable, release-coded folders on the JRC FTP; new ones come every 2-3 years.

## Statistics Canada, 2021 Census of Population, population and dwelling counts

- Credit: Adapted from Statistics Canada, Census of Population 2021, Population and dwelling counts (tables 98-10-0002-01, 98-10-0005-01 and 98-10-0019-01), reference date May 11, 2021. This does not constitute an endorsement by Statistics Canada of this product. This data includes information copied with permission from Canada Post Corporation. Postal code is an official mark of Canada Post Corporation.
- Licence: [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence) (`LicenseRef-StatCan-Open-Licence`)
- Website: https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810000201

Full-table CSV downloads. 98-10-0002-01 covers Canada, provinces and territories, census divisions and census subdivisions; 98-10-0005-01 CMAs and CAs (whole and by provincial part); 98-10-0019-01 forward sortation areas. Joined to the boundaries on DGUID. 63 CSDs (incompletely enumerated Indian reserves and settlements) have no count (symbol '..'); they are stored as null, not zero.

## Canadian Geographical Names Database (CGNDB), Natural Resources Canada

- Credit: Contains information licensed under the Open Government Licence – Canada (Canadian Geographical Names Database, Natural Resources Canada).
- Licence: [Open Government Licence - Canada 2.0](https://open.canada.ca/en/open-government-licence-canada) (`OGL-Canada-2.0`)
- Website: https://open.canada.ca/data/en/dataset/e27c6eba-3c5d-4051-9db2-082dc6411c2c

Official geographical names approved by the Geographical Names Board of Canada and its provincial and territorial members, refreshed weekly (the national English-format CSV; names keep the language they were decided in, English or French, and are not translated). The Canada pack keeps generic category 'Populated Place' (hamlets, communities, towns, urban communities, neighbourhoods, Montreal's boroughs: about 26,000 points) without railway points, post offices, stations and former or vacated places, with the 'Relevance at Scale' field as a prominence. Coordinates are NAD83, used as WGS84. Points only, no boundaries or populations.

## Statistics Canada, 2021 Census Forward Sortation Area Boundary File (cartographic)

- Credit: Adapted from Statistics Canada, 2021 Census Forward Sortation Area Boundary File, reference date January 1, 2021. This does not constitute an endorsement by Statistics Canada of this product. This data includes information copied with permission from Canada Post Corporation. Postal code is an official mark of Canada Post.
- Licence: [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence) (`LicenseRef-StatCan-Open-Licence`)
- Website: https://www150.statcan.gc.ca/n1/en/catalogue/92-179-X

Catalogue 92-179-X, reference guide 92-179-G, whose use is governed by the Statistics Canada Open Licence; the guide carries the Canada Post notice repeated in the credit. 1,643 census FSAs (first three characters of the postal code) built from the postal codes census respondents reported: each dissemination area is assigned one FSA, so boundaries follow dissemination areas and can differ from Canada Post's delivery FSAs. Full six-character postal codes and their locations are Canada Post data, not open data, and are not used anywhere in placewise. Same projection, download and browser-check notes as statcan-boundaries-2021; the service is layer lfsa000b21s_e of the same map service.

## placewise curated datasets: regions (datasets/regions)

- Credit: placewise curated datasets, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://github.com/amolvenkataraman/placewise-data/tree/main/datasets

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): each region's name, aliases, kind, cited definition and member units. The outlines in the packs are unions of the member units' boundaries, so they are also credited to the boundary source.

## placewise curated datasets: time zones (datasets/timezones)

- Credit: placewise curated datasets, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://github.com/amolvenkataraman/placewise-data/tree/main/datasets

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): the IANA zone of each country, admin-1 unit, county or census subdivision, with the tz database (public domain), 49 CFR Part 71 (public domain) and the provincial acts cited per entry, and a few hand-drawn areas (Eucla, the western Aleutians, research stations). The outlines in the packs are the units' own boundaries, so they are also credited to the boundary source. Zone names are checked against the tz database at build time.

## HydroLAKES v1.0

- Credit: HydroLAKES: Messager, M.L., Lehner, B., Grill, G., Nedeva, I., Schmitt, O. (2016): Estimating the volume and age of water stored in global lakes using a geo-statistical approach. Nature Communications 7: 13603. doi:10.1038/ncomms13603. Data at www.hydrosheds.org, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.hydrosheds.org/products/hydrolakes

CC BY 4.0 (HydroLAKES Technical Documentation v1.0, section 4.1), which also asks users "to refrain from redistributing the data in whole in its original format on other websites without the explicit written permission from the authors": the pack carries a filtered, simplified derivative in placewise's own format (lakes of 10 km² or more, about 1.2% of the 1.43 million lakes, outlines simplified to 30 m), not the original files. The build reads only the start of the 820 MB archive by HTTP range requests (its records run largest first), about 220 MB in all. Names are joined from Natural Earth and Wikidata (packbuild.sources.water.names); HydroLAKES' Country field is the country of the outflow (Lake Ontario: United States), so it is not used: a lake's country comes from the world pack's polygons and the worldview.

## Global Dam Watch (GDW) database v1.0

- Credit: This product incorporates data from the GDW database © Global Dam Watch (2024). Lehner, B., Beames, P., Mulligan, M., Zarfl, C., De Felice, L., van Soesbergen, A., Thieme, M., Garcia de Leaniz, C., Anand, M., Belletti, B., et al. (2024): The Global Dam Watch database of river barrier and reservoir information for large-scale applications. Scientific Data 11: 1069. Data at doi:10.6084/m9.figshare.25988293, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.globaldamwatch.org

CC BY 4.0 (figshare record 10.6084/m9.figshare.25988293 and GDW Technical Documentation v1.0, section 4.1), which also asks users "to refrain from redistributing the data in whole in its original format on other websites without the explicit written permission from the authors": the pack carries a filtered, simplified derivative in placewise's own format, not the original files. Section 4.5 asks products using the data to show the copyright line that opens the credit. The download is the shapefile archive (GDW_v1_0_shp.zip, 70 MB: 41,145 barriers and 35,295 reservoir polygons); only the reservoir polygons are read. Kept: reservoirs of 10 km² or more (the lakes' threshold) with a name, built as reservoirs (natural lakes behind a lake-control dam, such as Lake Tahoe, stay lakes), outlines simplified to 30 m, and only those no named lake of the lakes layer already covers (Lake Mead, Hirakud and most large reservoirs are named HydroLAKES outlines; GDW adds the rest, such as the Tehri reservoir). Names are the reservoir's own (RES_NAME), else the dam's (DAM_NAME) less its 'Dam', with 'Reservoir' added where the name doesn't say it is water (Tehri -> Tehri Reservoir).

## Maritime Boundaries Geodatabase (EEZ v12, territorial seas v4 and related zones), Flanders Marine Institute

- Credit: Flanders Marine Institute (2023). Maritime Boundaries Geodatabase: Exclusive Economic Zones (200NM) v12, Maritime Boundaries v12, Territorial Seas (12NM) v4, Contiguous Zones (24NM) v4, Internal Waters v4, Archipelagic Waters v4; Extended Continental Shelves v02 and High Seas v2 (2024). MarineRegions.org, www.marineregions.org, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://www.marineregions.org/eez.php

'Marine Regions' products have been licensed under CC-BY since Maritime Boundaries version 11 (2019)' (marineregions.org/disclaimer.php); the IHO sea areas remain CC BY-NC-SA and stay denied (marineregions-iho). Fetched from VLIZ's GeoServer WFS (no form): the download page's form asks for a name and e-mail, which placewise does not send. The EEZ layer includes overlapping claims and joint regimes (POL_TYPE) with every claimant (SOVEREIGN1-3), which is what worldview maritime disputes need. Not for legal or navigational use (VLIZ).
