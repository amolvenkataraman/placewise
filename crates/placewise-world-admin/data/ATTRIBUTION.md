# Data attribution

**Disclaimer.** placewise and its data packs are provided "as is" and "where is", without warranty
of any kind and with no legal liability for their use. The data may be wrong, incomplete or out of
date, and is not an official determination of any place's name, boundaries or status. See
[DISCLAIMER.md](DISCLAIMER.md).

The datasets the world-admin pack are built from, with each one's licence and the credit line to show,
generated from placewise's source registry. placewise's own ATTRIBUTION.md lists every source it
uses. An app that ships or displays this data should still read each licence for its own
obligations.

| Source | Licence | Used in |
|---|---|---|
| [OurAirports](https://ourairports.com/data/) | LicenseRef-public-domain | world/airports |
| [Natural Earth 1:10m Cultural Vectors](https://www.naturalearthdata.com) | LicenseRef-public-domain | world/countries, world/admin1, world/worldviews, ind/states, ind/districts, ind/cities, ind/pincodes, chn/provinces, hkg/districts, world/country_facts, world/timezones |
| [placewise curated datasets: worldviews (datasets/worldviews)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | world/countries, world/admin1, world/worldviews, world-water/marine, world-water/lakes |
| [placewise curated datasets: names and airports (datasets/names, datasets/airports)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | ind/states, ind/districts, hkg/districts, world/cities (alias columns), world/admin1 (alias columns), world/countries (alias columns), world/airports (served_city), package: constants/countries/city_aliases.py (generated) |
| [National Land Numerical Information: Administrative Areas (N03), MLIT Japan](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html) | CC-BY-4.0 | jpn/admin2, jpn/prefectures, jpn/municipalities |
| [Administrative boundaries of Taiwan (county, township and village), National Land Surveying and Mapping Center, MOI](https://data.gov.tw/dataset/7441) | OGDL-Taiwan-1.0 | twn/counties, twn/admin2, twn/villages |
| [GeoNames](https://www.geonames.org) | CC-BY-4.0 | world/country_facts, world/cities, world-towns/towns (names), world/admin1 (alias columns), world/countries (alias columns), package: constants/countries/<country>/cities.py (generated), world-postal/postal, usa-zip/zcta |
| [Unicode CLDR (Common Locale Data Repository), cldr-json 49.0.0](https://cldr.unicode.org) | Unicode-3.0 | world/country_facts, package: constants/countries/currency_codes.py (generated) |
| [Wikidata](https://www.wikidata.org) | CC0-1.0 | world/country_facts, world-notable/notable, eur-parks/parks_national, eur-parks/parks_state, eur-parks/parks_regional, world-parks/park_points, world-water/lakes |
| [전국 법정동 (legal-dong code list), Ministry of Land, Infrastructure and Transport, Korea](https://www.data.go.kr/data/15063424/fileData.do) | LicenseRef-public-domain | - |
| [地名譯寫資料 (place name romanization data), Department of Land Administration, Ministry of the Interior (Taiwan)](https://data.gov.tw/dataset/7064) | OGDL-Taiwan-1.0 | - |
| [placewise curated datasets: time zones (datasets/timezones)](https://github.com/amolvenkataraman/placewise-data/tree/main/datasets) | CC-BY-4.0 | world/countries, world/admin1, world/timezones, usa/counties, usa/timezones, can/csd |

## Coverage

| Purpose | Region | Sources |
|---|---|---|
| airports | world | OurAirports |
| boundaries | world | Natural Earth 1:10m Cultural Vectors, placewise curated datasets: worldviews (datasets/worldviews) |
| boundaries | chn | Natural Earth 1:10m Cultural Vectors |
| boundaries | hkg | Natural Earth 1:10m Cultural Vectors, placewise curated datasets: names and airports (datasets/names, datasets/airports) |
| boundaries | ind | placewise curated datasets: names and airports (datasets/names, datasets/airports), Natural Earth 1:10m Cultural Vectors |
| boundaries | jpn | National Land Numerical Information: Administrative Areas (N03), MLIT Japan |
| boundaries | twn | Administrative boundaries of Taiwan (county, township and village), National Land Surveying and Mapping Center, MOI |
| countries | world | GeoNames, Unicode CLDR (Common Locale Data Repository), cldr-json 49.0.0, Wikidata, Natural Earth 1:10m Cultural Vectors |
| names | world | GeoNames, Wikidata, Natural Earth 1:10m Cultural Vectors, Unicode CLDR (Common Locale Data Repository), cldr-json 49.0.0 |
| names | jpn | National Land Numerical Information: Administrative Areas (N03), MLIT Japan |
| names | kor | 전국 법정동 (legal-dong code list), Ministry of Land, Infrastructure and Transport, Korea |
| names | twn | 地名譯寫資料 (place name romanization data), Department of Land Administration, Ministry of the Interior (Taiwan) |
| notable | world | Wikidata |
| parks | world | Wikidata |
| parks | eur | Wikidata |
| parks | ind | none: No openly licensed outlines: WII/ENVIS publishes lists marked All Rights Reserved, and Bhuvan, PARIVESH and NTCA maps are view-only; OpenStreetMap's outlines are ODbL (share-alike pack only, not built yet). India's national parks, tiger reserves and sanctuaries are Wikidata points in world-parks. |
| places | world | GeoNames, placewise curated datasets: names and airports (datasets/names, datasets/airports) |
| places | ind | none: No accepted source links India's cities (urban local bodies) to PIN areas: packs up to 2026.11.1 drew cities and neighbourhoods from the Local Government Directory, whose lgdirectory.gov.in reports' terms the licence gate refuses (placewise-data research/sources/lgd-directory.md). India's cities and towns are GeoNames points in the world pack. |
| postal | world | GeoNames |
| postal | usa | GeoNames |
| timezones | world | placewise curated datasets: time zones (datasets/timezones), Natural Earth 1:10m Cultural Vectors |
| timezones | can | placewise curated datasets: time zones (datasets/timezones) |
| timezones | usa | placewise curated datasets: time zones (datasets/timezones) |
| water | world | Wikidata |

## Licences

- Public domain (no copyright conditions) (`LicenseRef-public-domain`): public-domain; analysis: [research/licences/LicenseRef-public-domain.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/LicenseRef-public-domain.md)
  - Notice: No conditions. Each source's record in placewise-data (research/sources/) cites its basis: a statute (17 U.S.C. 105 for US federal works) or the publisher's dedication.
- [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`): attribution; analysis: [research/licences/CC-BY-4.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/CC-BY-4.0.md)
  - Notice: Changes: placewise selected, reprojected, simplified and combined this data with other sources; the original is at each source's website. Provided without warranty: see the licence's disclaimer and DISCLAIMER.md.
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

- [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (`CC0-1.0`): public-domain; analysis: [research/licences/CC0-1.0.md](https://github.com/amolvenkataraman/placewise-data/blob/main/research/licences/CC0-1.0.md)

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

Hong Kong's 18 districts for the hkg pack: the world pack's admin 1 units; their local names are curated (placewise-names). Nothing finer is licensable: hong Kong's district (18), DCCA and tertiary planning unit boundaries are published by the HKSAR Government on DATA.GOV.HK and the CSDI Portal under terms of use that make indemnifying the Government a condition of the grant and give no express right to adapt: licence analysis LicenseRef-HKSAR-Open-Data-Terms (placewise-data research/licences), family restricted, refused pending the maintainer's decision. No other source has Hong Kong's districts (COD-AB and geoBoundaries have none); OpenStreetMap has them under ODbL (a -sa pack).

country_facts uses each country's label point (LABEL_X, LABEL_Y) where GeoNames has no capital.

Names: the NAME_<lang> columns (ar, bn, de, el, en, es, fa, fr, he, hi, hu, id, it, ja, ko, nl, pl, pt, ru, sv, tr, uk, ur, vi, zh, zht) of countries, admin-1 units and populated places, joined by ISO code, GeoNames id or WIKIDATAID.

## placewise curated datasets: worldviews (datasets/worldviews)

- Credit: placewise curated datasets, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://github.com/amolvenkataraman/placewise-data/tree/main/datasets

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): per worldview, the country, admin-1 and names of contested places (Natural Earth's disputed areas, units a view merges or moves, subdivisions, contested water bodies) and the admin-1 units only a view has, each entry naming the decision of placewise-data's register that governs it. The packs carry them as worldview tables (docs/pack-format.md); the engine has a built-in copy for packs without them.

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

## Administrative boundaries of Taiwan (county, township and village), National Land Surveying and Mapping Center, MOI

- Credit: 內政部國土測繪中心 2025 直轄市、縣市界線(TWD97經緯度)、鄉鎮市區界線(TWD97經緯度)；2026 村里界圖(TWD97經緯度) / National Land Surveying and Mapping Center, Ministry of the Interior, 2025 county and township boundaries, 2026 village boundaries. 此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出 / made available under the Open Government Data License, version 1.0: https://data.gov.tw/license
- Licence: [Open Government Data License, version 1.0 (Taiwan)](https://data.gov.tw/license) (`OGDL-Taiwan-1.0`)
- Website: https://data.gov.tw/dataset/7441

data.gov.tw datasets 7442 (counties), 7441 (townships) and 7438 (villages), licence code 1 = Open Government Data License v1.0, cost free; the files sit on TGOS (www.tgos.tw), which answered every scripted request with HTTP 403 on 2026-12-15 (also its home page): download in a browser and archive with python -m packbuild.sources add. Counties and townships are the 2025-03-18 (民國114年) edition; villages are updated yearly (data.gov.tw modified 2026-11-30). TWD97 geographic (EPSG:3824, equal to WGS84 within a metre). Names in Traditional Chinese (COUNTYNAME, TOWNNAME, VILLNAME) and the ministry's official English (COUNTYENG, TOWNENG, VILLENG, e.g. 'Xinyi District', 'Wushun Vil.'). The township and village files each carry an exclave in a file of its own (Town_Majia_Sanhe, Village_Sanhe: Sanhe village of Majia township), which the twn build joins to its unit; 206 village polygons are unassigned ground (NOTE 未編定村里, no code or name) and are left out. Covers the areas the ROC administers, including Kinmen and Lienchiang (Matsu) counties. county_gml is the same county edition in GML (data.gov.tw 7442's other resource): archived and locked as a reference copy, not read by the build.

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

## placewise curated datasets: time zones (datasets/timezones)

- Credit: placewise curated datasets, CC BY 4.0
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (`CC-BY-4.0`)
- Website: https://github.com/amolvenkataraman/placewise-data/tree/main/datasets

Curated by the placewise project and licensed CC BY 4.0 (datasets/LICENSE.md in the placewise-data repository): the IANA zone of each country, admin-1 unit, county or census subdivision, with the tz database (public domain), 49 CFR Part 71 (public domain) and the provincial acts cited per entry, and a few hand-drawn areas (Eucla, the western Aleutians, research stations). The outlines in the packs are the units' own boundaries, so they are also credited to the boundary source. Zone names are checked against the tz database at build time.
