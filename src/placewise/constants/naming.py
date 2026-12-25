"""Naming rules (placewise.engine.naming, docs/naming.md): which country-pack layers name a point
and the distances and sizes the rules use. Thresholds are starting points, to tune against a
labelled set of public places (tests/e2e)."""

# layers the naming rules read from country packs (packbuild/docs/packs.md)
REGIONS = "regions"  # curated region polygons, in any country pack: id, name, kind, country
USA_LAYERS = {
    "county": "counties", "place": "places", "postal": "zcta", "cbsa": "cbsa", "csa": "csa",
    "postal_cities": "postal_cities",
}  # fmt: skip
# admin-1 layers (their time zones: crates/placewise-engine, timezones.rs)
USA_STATES, CAN_PROVINCES = "states", "provinces"
# the optional pack holding the US ZIP Code areas (`zcta`); without it the usa pack's `postal_cities`
# (the ZIP Codes' postal cities where they can name a locality) still corrects the locality
USA_ZIP_PACK = "usa-zip"
CAN_LAYERS = {
    "division": "cd", "subdivision": "csd", "metro": "cma", "postal": "fsa", "named": "populated_places",
}  # fmt: skip
IND_LAYERS = {
    "postal": "pincodes", "state": "states", "district": "districts", "city": "cities",
    "neighbourhood": "neighbourhoods",
}  # fmt: skip
# official states and provinces from any pack: a polygon layer with a `country` column whose units
# decide the admin1 in place of Natural Earth's line (crates/placewise-engine, states.rs); a unit
# with a world admin1's id is that admin1, one the world pack doesn't have answers itself. The usa
# and ind packs' own layer of this name has no `country` and goes by their rules
STATES_LAYER = "states"
# admin 2 from any pack (#25 worldwide, #24 the China family): a polygon layer with a `country`
# column (ISO 3166-1 alpha-2) and an optional `type`; it answers points the world pack places in
# that country on undisputed ground (crates/placewise-engine, naming/admin2.rs)
ADMIN2_LAYER = "admin2"
# the admin 3 layer of the share-alike packs: the same rule into Result.admin3
ADMIN3_LAYER = "admin3"
# a level below, which only names the town, and the towns drawn where a country publishes no borders
ADMIN4_LAYER = "admin4"
MUNICIPALITIES_LAYER = "municipalities"
# metro areas of any pack, official or modelled (METHOD_DERIVED): a `country` per row; with the
# `regions` layers of packs without rules of their own, they join Result.regions
# (crates/placewise-engine, naming/regions.rs)
METROS_LAYER = "metros"
REGION_PACKS = ("world-metro", "world-regions")  # packs that hold only those two layers
# which units name a point's locality and city (crates/placewise-engine, naming/municipal.rs):
# MUNICIPAL "1" marks a unit that is a municipality (every row of MUNICIPALITIES_LAYER is one),
# METHOD METHOD_DERIVED an outline drawn from other data, ACCURACY how often such outlines were
# right where they were measured (percent), GEONAMES the world cities' row that is the town, and
# CITY_GEONAMES the one of the city it is part of. CITY_UNIT names that city by another unit's id,
# OWN_TOWNS the world cities' rows inside a unit that govern themselves (LIST_SEPARATOR between
# them), and TOWN_NAMES the tags of its name_<tag> names that are its town's official ones ("1": all)
MUNICIPAL_FIELD, METHOD_FIELD, METHOD_DERIVED = "municipal", "method", "derived"
GEONAMES_FIELD, CITY_GEONAMES_FIELD, ACCURACY_FIELD = "geonames", "city_geonames", "accuracy"
CITY_UNIT_FIELD, OWN_TOWNS_FIELD, TOWN_NAMES_FIELD = "city_unit", "own_towns", "town_names"
LIST_SEPARATOR = "|"
IND_PINCODE_NAME = "pincode"  # a PIN area's name is its code (its `name` is its head post office)
# the India pack's id suffix for the part of a unit only India's view puts in India (Ladakh's
# state reaching into Gilgit-Baltistan has "iso:IN-LA" and "iso:IN-LA#india-view")
IND_VIEW_ONLY_SUFFIX = "#india-view"
# India: a point in a city takes as sublocality the nearest neighbourhood (a post office's name) of
# that city within this distance, looking at this many nearest points; city post offices are
# about 1-2 km apart
IND_NEIGHBOURHOOD_KM = 1.5
IND_NEIGHBOURHOOD_CANDIDATES = 8
# installed packs the default Geocoder opens beside "world" (alpha-3 names, and the older alpha-2)
COUNTRY_PACKS = ("usa", "us", USA_ZIP_PACK, "can", "ca", "ind", "in")

# rule names in Result.sources ("us/places:metro")
METRO = "metro"  # the metro area's principal city (US) or first city (Canada) stands for the point
POSTAL = "postal"  # the ZIP Code's postal city stands for a CDP or unincorporated land (US)
INSIDE = "inside"  # a GeoNames place inside the boundary names a rural or unorganised one
DERIVED = "derived"  # inside an outline drawn from other data, not published by its country
NAME = "name"  # a name derived from the layer's own: the PIN area's post office, NYC's boroughs
STATE = "state"  # admin1 from the state or province a country-pack feature belongs to

# Census and StatCan shapes are clipped to the shoreline, so a pier, a falls or a harbour point can
# miss every one of them; within this distance it takes the nearest (rule "nearest").
SHORE_KM = 1.0
# how far from the official states a point still takes the nearest of them where the world pack's
# admin 1 is one they replaced: Natural Earth's border runs kilometres outside a country's own
REPLACED_KM = 10.0

# sublocality: the nearest GeoNames place within this distance that lies in the same locality
# (Mission District in San Francisco, Rouge in Toronto) and isn't named like it
SUBLOCALITY_KM = 2.0
# in a municipal unit, the place the point answers without the unit, up to this far: the
# grounds of a resort or village reach farther than a neighbourhood's (Ao Nang to Railay, 4.9 km),
# but at 9 km or more it is another place (Kalkan, for Patara's beach)
SUBLOCALITY_SCORED_KM = 6.0
# GeoNames feature codes that are never a sublocality: historical, abandoned, destroyed places
SUBLOCALITY_EXCLUDED_FEATURE_CODES = frozenset({"PPLH", "PPLQ", "PPLW", "PPLCH"})

# a rural or unorganised census subdivision (a township, a rural municipality, an improvement
# district) is named by the nearest GeoNames place inside it, this close
RURAL_PLACE_KM = 8.0

# Canada's named places (CGNDB populated places, can/populated_places). A rural or unorganised
# subdivision is named first by the nearest settlement inside it within CGNDB_LOCALITY_KM (Lake
# Louise, 0.2 km from its hamlet point and 2.7 km from it at the lake), then by GeoNames
CGNDB_LOCALITY_KM = 4.0
CGNDB_LOCALITY_TERMS = frozenset(
    {
        "Hamlet", "Community", "Compact Rural Community", "Dispersed Rural Community", "Rural Community",
        "Settlement", "Organized Hamlet", "Northern Hamlet", "Northern Community", "Northern Settlement",
        "Northern Village", "Suburban Community", "Village", "Town", "City", "Rural Village",
        "Resort Village", "Summer Village", "Police Village", "Local Urban District",
        "Recreational Community",
        "Resort", "Resort Area", "Townsite", "Metis Settlement", "First Nation Village", "Cree Village",
        "Naskapi Village", "Amerindian Settlement", "Charter Community", "Forest Village",
    }
)  # fmt: skip
# a subdivision named as itself (a city, a township) takes as sublocality the neighbourhood or
# community inside it whose reach the point is deepest inside; the reach grows with the name's
# "Relevance at Scale" (shown from 1:700,000 and up: Scarborough, Kanata, Etobicoke), as
# (scale at least, km), largest first. Railway points, localities without people and dispersed
# rural communities never name a sublocality
CGNDB_SUBLOCALITY_KM = ((700_000, 4.0), (250_000, 2.5), (0, 1.5))
CGNDB_SUBLOCALITY_TERMS = frozenset(
    {
        "Urban Community", "Neighbourhood", "Community", "Suburban Community", "Residential Area", "Borough",
        "Administrative Sector", "Subdivision", "Village", "Town", "Hamlet", "Compact Rural Community",
    }
)  # fmt: skip
CGNDB_CANDIDATES = 8  # nearest named points looked at per query point

# city roll-up (design page "Three names per point"): a locality stays the city when it has
# CITY_KEEP_POPULATION people or is named in its metro's title; otherwise the metro's first city
# stands for it when that city is CITY_ROLL_UP_RATIO times bigger (Pickering -> Toronto)
CITY_KEEP_POPULATION = 100_000
CITY_ROLL_UP_RATIO = 10

# US postal city: inside a metro area, a census-designated place (CDP) or unincorporated land takes
# the city its ZIP Code's addresses name (Paradise -> Las Vegas, SFO -> San Francisco) when that
# city's boundary is this close; farther off, a ZIP Code's name is a post office, not a place
POSTAL_CITY_KM = 20.0
# a CDP this populous keeps its own name when its postal city is just another CDP (The Woodlands,
# addressed Spring); a smaller one takes it. An incorporated postal city wins regardless (design:
# "CDP of 5,000+ people stays", unless the postal city says otherwise)
CDP_KEEP_POPULATION = 5_000
# unincorporated land with no postal city takes its metro's largest principal city (OMB list 2)
# when that city's boundary is this close
METRO_CITY_KM = 25.0

# New York City's boroughs are its five counties (county GEOID -> the name people use)
NYC_BOROUGHS = {
    "36005": "Bronx",
    "36047": "Brooklyn",
    "36061": "Manhattan",
    "36081": "Queens",
    "36085": "Staten Island",
}

# StatCan census subdivision types (SGC 2021) by how a point inside them is named. Municipal types
# (cities, towns, villages, municipalities, reserves ...) are the locality themselves.
CSD_RURAL = frozenset(
    {
        "TP",  # township
        "RM",  # rural municipality
        "MD",  # municipal district
        "CT",  # canton (municipalité de)
        "CU",  # cantons unis (municipalité de)
        "P",  # parish
        "PE",  # paroisse (municipalité de)
        "LGD",  # local government district
    }
)
CSD_UNORGANIZED = frozenset(
    {
        "NO",  # unorganized
        "SNO",  # subdivision of unorganized
        "ID",  # improvement district (Alberta's national parks, Kananaskis)
        "SA",  # special area
        "RDA",  # regional district electoral area
        "SC",  # subdivision of county municipality
    }
)

# post-office types India Post writes after office names ("Whitefield S.O"), one word or a few;
# a PIN area's or office's name before them names its neighbourhood (rules.office_area_name). Dots
# don't count ("S.O.", "S. O." and "SO." are "SO"): sub, branch, head and general post office, a
# head office in the north-east (Mukhya Dak Ghar), a mail delivery office, departmental, non-delivery
# (town) and extra-departmental offices, and the spelled-out forms
# the sources whose places are named for a post office: a search result or answer from one of them
# is named for the office's area (rules.office_area_name), the office's own name kept as an alias
OFFICE_SOURCES = ("indiapost-pincode-boundary", "indiapost-pincode-directory")
OFFICE_SUFFIXES = (
    "SO", "BO", "HO", "PO", "GPO", "HPO", "MDG", "MDO", "DSO", "NDSO", "NDBO", "NDTSO", "ND TSO", "EBO",
    "S O", "B O", "H O", "Sub Post Office", "Branch Post Office", "Head Post Office", "Post Office",
)  # fmt: skip

# Place.type of regions (Result.regions): a US core-based statistical area by its CBSA type
# ("metro", "micro"), a combined statistical area, a Canadian census metropolitan area or census
# agglomeration, and placewise's curated regions (GTA, Bay Area, Delhi NCR)
REGION_COMBINED = "combined"
REGION_CURATED = "curated"
CMA_TYPES = {"CMA": "cma", "CA": "ca"}  # the cma layer's `kind`
# Place.type of admin2: US counties by their LSAD, lower case ("county", "parish", "borough",
# "census area" ...); Canadian census divisions by StatCan's CD type; India's districts
DISTRICT = "district"
CENSUS_DIVISION = "census division"
CD_TYPES = {  # StatCan census division types (Census Dictionary, "Census division type")
    "CDR": "census division", "CT": "county", "CTY": "county", "DIS": "district",
    "DM": "district municipality", "MRC": "regional county municipality", "RD": "regional district",
    "REG": "region", "RM": "regional municipality", "TÉ": "territory equivalent", "TER": "territory",
    "UC": "united counties",
}  # fmt: skip
