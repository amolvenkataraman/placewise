"""What each country's people call their town, as an official level: hand-written starting points for
the records (the level numbers of the best source, COD-AB's where it has them). `check` measures
them; a record says what was decided."""

ADM2, ADM3 = "admin2", "admin3"

KNOWN = {
    "AFG": (ADM2, "district"),
    "ARG": (ADM2, "departamento, not a town: municipios are IGN's"),
    "ARM": (ADM3, "community"),
    "AUT": (ADM3, "Gemeinde"),
    "BDI": (ADM2, "commune"),
    "BEL": ("admin4", "commune, gemeente"),
    "BEN": (ADM2, "commune"),
    "BFA": (ADM3, "commune"),
    "BGD": (ADM3, "upazila"),
    "BOL": (ADM3, "municipio"),
    "CHE": (ADM3, "commune, Gemeinde"),
    "CHL": (ADM3, "comuna"),
    "CIV": (ADM3, "sous-préfecture"),
    "CMR": (ADM3, "arrondissement, the commune's area"),
    "COD": (ADM2, "territoire or ville"),
    "CUB": (ADM2, "municipio"),
    "CZE": (ADM3, "obec"),
    "DEU": ("admin4", "Gemeinde"),
    "DOM": (ADM3, "municipio or distrito municipal"),
    "EGY": (ADM2, "markaz or qism"),
    "ESP": (ADM3, "municipio"),
    "ETH": (ADM3, "woreda"),
    "FRA": ("admin5", "commune"),
    "GHA": (ADM2, "district"),
    "GIN": (ADM3, "sous-préfecture"),
    "GRC": (ADM3, "dimos"),
    "HTI": (ADM2, "commune"),
    "HUN": (ADM3, "település"),
    "IDN": (ADM3, "kecamatan; a kota as the city"),
    "IRQ": (ADM3, "nahiya"),
    "ITA": (ADM3, "comune"),
    "KEN": (ADM2, "sub-county"),
    "KHM": (ADM2, "district, krong"),
    "LAO": (ADM2, "muang"),
    "LBN": (ADM3, "municipality's cadastral area"),
    "LBY": (ADM2, "baladiya"),
    "LKA": (ADM3, "divisional secretariat"),
    "MAR": (ADM3, "commune"),
    "MDG": (ADM3, "commune"),
    "MKD": (ADM2, "opština"),
    "MLI": (ADM3, "commune"),
    "MMR": (ADM3, "township"),
    "MOZ": (ADM3, "posto administrativo"),
    "MRT": (ADM2, "moughataa; communes are finer"),
    "MWI": (ADM3, "traditional authority"),
    "MYS": (ADM2, "daerah"),
    "NER": (ADM3, "commune"),
    "NGA": (ADM2, "local government area"),
    "NIC": (ADM2, "municipio"),
    "NPL": (ADM3, "palika, the local level"),
    "PAK": (ADM3, "tehsil"),
    "PER": (ADM3, "distrito"),
    "PHL": (ADM3, "city or municipality"),
    "POL": (ADM3, "gmina"),
    "ROU": (ADM2, "comună, oraș, municipiu"),
    "SDN": (ADM2, "mahalliya, the locality"),
    "SEN": (ADM3, "commune, arrondissement"),
    "SLV": (ADM2, "municipio"),
    "SVK": (ADM3, "obec"),
    "SYR": (ADM3, "nahiya"),
    "TCD": (ADM2, "département"),
    "TGO": (ADM3, "commune, canton"),
    "THA": (ADM2, "amphoe; a tambon is a part of it"),
    "TUN": (ADM2, "délégation"),
    "TUR": (ADM2, "ilçe"),
    "TZA": (ADM2, "district; a ward is a part of a town"),
    "UGA": (ADM3, "sub-county or town council"),
    "UKR": (ADM3, "hromada"),
    "URY": (ADM2, "municipio"),
    "UZB": (ADM2, "tuman or shahar"),
    "VEN": (ADM2, "municipio"),
    "VNM": (ADM2, "phường, xã: the communes of 2025"),
    "YEM": (ADM2, "district"),
    "ZAF": (ADM3, "local municipality: many towns in one"),
}

# countries whose town borders today's packs already have from other layers
SERVED = {"USA": "Census places and county subdivisions", "CAN": "census subdivisions", "HKG": "", "MAC": ""}

# COD-AB's admin borders have an upstream that refuses them, whatever ships today (placewise-data
# research/admin2-sources.md); the files in the reachable copy may be newer, but don't say so
_GADM = "ALB ATG BES BHS BRB CYM ESH GNQ KNA MSR NIC RUS SLV STP SUR TCA TTO VCT VGB VIR"
_OSM = "AND BMU DZA HUN IRN KAZ MCO MNE SMR"
_SALB = "ASM BEN BRN CPV EGY GEO GNB JOR MNP NZL PRI TKM UMI"
COD_REFUSED = {
    **dict.fromkeys(_GADM.split(), "GADM (non-commercial)"),
    **dict.fromkeys(_OSM.split(), "OpenStreetMap (share-alike)"),
    **dict.fromkeys(_SALB.split(), "UN SALB (non-commercial)"),
}
# its upstream isn't stated: the maintainer signs such a country off, or not
COD_UNSTATED = {"GHA": "FAO", "UZB": "FAO", "MOZ": "not in the metadata"}

# an official file of a publisher (or a faithful mirror of one) this environment reaches:
# (source, units, licence, upstream, where)
REACHABLE = {
    "GBR": ("ordnancesurvey/ngd-boundaries", "", "OGL-UK-3.0", "Ordnance Survey",
            "Source Cooperative: parishes and communities, wards, districts"),
    "ITA": ("istat, by a mirror", 7896, "CC-BY-4.0", "ISTAT",
            "raw.githubusercontent.com guglielmo/geojson-italy limits_IT_municipalities.geojson"),
}  # fmt: skip

# the publisher whose own file would do, where this environment does not reach it
OFFICIAL_ELSEWHERE = {
    "ARG": "wms.ign.gob.ar (IGN municipios)",
    "AUT": "data.statistik.gv.at (Gemeinden, CC BY 4.0)",
    "BEL": "ac.ngi.be or statbel.fgov.be (communes)",
    "CHE": "data.geo.admin.ch (swissBOUNDARIES3D)",
    "CZE": "services.cuzk.cz (RÚIAN obce, CC BY 4.0)",
    "DEU": "daten.gdz.bkg.bund.de (VG250 Gemeinden, DL-DE-BY-2.0)",
    "ESP": "centrodedescargas.cnig.es (municipios, CC BY 4.0)",
    "FRA": "data.geopf.fr (ADMIN-EXPRESS communes, etalab-2.0)",
    "GRC": "geodata.gov.gr (dimoi)",
    "IRL": "data-osi.opendata.arcgis.com (towns, local electoral areas; CC BY 4.0)",
    "ITA": "www.istat.it (confini comunali, CC BY)",
    "NZL": "datafinder.stats.govt.nz (urban rural areas, CC BY 4.0; needs a login)",
    "POL": "mapy.geoportal.gov.pl (PRG gminy)",
    "ROU": "geoportal.ancpi.ro (UAT)",
    "SVK": "www.geoportal.sk (ZBGIS obce, CC BY 4.0)",
}
