"""Which OpenStreetMap admin_level is which placewise admin level, per country.

placewise's admin 1 is Natural Earth's (the world pack); admin 2 is the level the attribution-only
admin 2 source of placewise-data's research/admin2-sources.md has for the country (COD-AB's adm2,
or the national portal's); admin 3 the level below it. OpenStreetMap's admin_level values differ by
country; these follow the OpenStreetMap wiki's per-country table
(https://wiki.openstreetmap.org/wiki/Tag:boundary%3Dadministrative#Country_specific_values_of_the_key_admin_level=*,
read 2026-12-15) and were checked against the extracts' own counts (placewise-data
research/osm-sa-study.md, "Levels").
"""

# ISO 3166-1 alpha-2 (the engine's country code) -> {placewise admin level: OpenStreetMap admin_level}
LEVELS = {
    # China family
    "CN": {2: 5, 3: 6},  # prefecture-level divisions (地级), county-level divisions (县级)
    "HK": {2: 6},  # the 18 districts (區)
    "MO": {2: 6},  # the 7 parishes (freguesias) and the Cotai reclamation
    "TW": {2: 7, 3: 9},  # townships and districts (鄉鎮市區), villages (村里); counties are admin 1
    # no licensable admin 2
    "RU": {2: 6, 3: 8},  # municipal districts and urban okrugs, settlements
    "IR": {2: 5, 3: 6},  # counties (shahrestan), districts (bakhsh)
    "DZ": {2: 6, 3: 8},  # daïras, communes
    "AE": {2: 8},  # communities and sectors (6 holds only two units)
    "IL": {2: 5, 3: 8},  # sub-districts (nafot), municipalities
    "PS": {2: 5, 3: 8},  # governorates, municipalities
    "JO": {2: 5, 3: 6},  # liwa (districts), qda (sub-districts)
    "GE": {2: 6, 3: 8},  # municipalities, communities
    "AL": {2: 7, 3: 8},  # municipalities (bashki), administrative units (njësi)
    "XK": {2: 6, 3: 8},  # municipalities (komuna; 5 holds the seven districts), villages
    "NI": {2: 6},  # municipalities
    "TM": {2: 5},  # districts (etrap; 6 holds cities)
    # COD-AB provenance flagged (publish-blocked)
    "MA": {2: 5, 3: 8},  # provinces and prefectures, communes
    "CU": {2: 6},  # municipalities
    "TJ": {2: 6, 3: 8},  # districts (nohiya), jamoats
    # large markets with a licensable admin 2
    "KR": {2: 6, 3: 8},  # si/gun/gu, eup/myeon/dong
    "BR": {2: 8, 3: 9},  # municipalities, districts
    "MX": {2: 6},  # municipalities
    "IN": {2: 5, 3: 6},  # districts, sub-districts (tehsil, taluk)
    "JP": {2: 7, 3: 8},  # municipalities (市町村), wards of designated cities (区)
    "DE": {2: 6, 3: 8},  # Kreise and kreisfreie Städte, Gemeinden
    "FR": {2: 6, 3: 8},  # départements, communes
    "CA": {2: 6, 3: 8},  # census-division-like counties and regions, municipalities
    "US": {2: 6, 3: 8},  # counties, incorporated places and towns
}


# country -> {placewise admin level: OpenStreetMap admin_level that stands in where the mapped one
# has no unit}: China's four municipalities (Beijing, Tianjin, Shanghai, Chongqing) have no
# prefecture level, so their county-level districts are their admin 2, as in COD-AB's CHN admin 2;
# Russia's federal cities (Moscow, Saint Petersburg, Sevastopol) have no municipal districts, so
# their administrative okrugs and districts (admin_level 5) are. The study counts the stand-in's
# presence as the level's; a -sa pack would copy those units into the level's layer.
FILL = {"CN": {2: 6}, "RU": {2: 5}}


def placewise_level(country, osm_level):
    """The placewise admin level an OpenStreetMap admin_level is in `country`, or None."""
    for level, osm in LEVELS.get(country, {}).items():
        if osm == osm_level:
            return level
    return None


def filled_levels(country, osm_level):
    """The placewise admin levels an OpenStreetMap admin_level stands in for (FILL) in `country`."""
    return [level for level, osm in FILL.get(country, {}).items() if osm == osm_level]
