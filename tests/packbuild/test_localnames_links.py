"""packbuild.localnames.links: a national pack's places take the links of the world city they
are (#14's Montréal without English, Lucknow and Bengaluru without their local names)."""

from packbuild.localnames import features, links


def _features(rows):
    out = features.Features()
    for fid, group, country, lat, lon, keys, name in rows:
        out.fid.append(fid)
        out.group.append(group)
        out.layer.append(fid.rsplit("/", 1)[0])
        out.country.append(country)
        out.admin1.append("")
        out.lat.append(lat)
        out.lon.append(lon)
        out.population.append(0)
        out.keys.append(keys)
        out.stored.append([("und", name, "official")])
    return out


def _build(rows):
    feats = _features(rows)
    return links.build(feats, gn_wkdt={"6077243": "Q340", "1264733": "Q47916"}, ne_countries={},
                       ne_admin1={}, ne_places={}, country_gn={})  # fmt: skip


def test_a_national_place_takes_the_links_of_the_world_city_it_is():
    lnk = _build([
        ("world/cities/geonames:6077243", "city", "CA", 45.5088, -73.5878, {"gn": "6077243"}, "Montréal"),
        ("can/csd/statcan:2466023", "admin3", "CA", 45.56, -73.70, {"sgc": "2466023"}, "Montréal"),
        ("can/csd/statcan:2466007", "admin3", "CA", 45.63, -73.51, {"sgc": "2466007"}, "Montréal-Est"),
        ("can/populated_places/cgndb:EHHUN", "locality", "CA", 45.50, -73.57, {}, "MONTRÉAL"),
        ("world/cities/geonames:1264733", "city", "IN", 26.8393, 80.9231, {"gn": "1264733"}, "Lucknow"),
        ("ind/cities/lgd:ulb:249234", "city", "IN", 26.85, 80.95, {"lgd_local": "249234"}, "Lucknow"),
    ])  # fmt: skip
    assert lnk.qid["can/csd/statcan:2466023"] == ("Q340", "qid<-name+near")
    assert lnk.gn["can/csd/statcan:2466023"] == ("6077243", "gn<-name+near")
    assert lnk.qid["can/populated_places/cgndb:EHHUN"] == ("Q340", "qid<-name+near")
    assert "can/csd/statcan:2466007" not in lnk.qid  # another name
    assert lnk.qid["ind/cities/lgd:ulb:249234"] == ("Q47916", "qid<-name+near")


def test_far_ambiguous_or_already_linked_places_are_left_alone():
    lnk = _build([
        ("world/cities/geonames:6077243", "city", "CA", 45.5088, -73.5878, {"gn": "6077243"}, "Montréal"),
        # 100 km away: another place of the name
        ("can/csd/statcan:1", "admin3", "CA", 46.4, -73.59, {}, "Montréal"),
        # another country
        ("usa/places/census:1", "locality", "US", 45.51, -73.58, {}, "Montréal"),
        # two features of one layer would take one world city: neither does
        ("can/populated_places/cgndb:A", "locality", "CA", 45.50, -73.57, {}, "Montréal"),
        ("can/populated_places/cgndb:B", "locality", "CA", 45.52, -73.60, {}, "Montréal"),
        # a census division is not the city
        ("can/cd/statcan:2466", "admin2", "CA", 45.55, -73.65, {}, "Montréal"),
        # a feature with its own key keeps it
        ("ind/cities/lgd:ulb:1", "city", "CA", 45.50, -73.57, {"gn": "999"}, "Montréal"),
    ])  # fmt: skip
    for fid in ("can/csd/statcan:1", "usa/places/census:1", "can/populated_places/cgndb:A",
                "can/populated_places/cgndb:B", "can/cd/statcan:2466"):  # fmt: skip
        assert fid not in lnk.qid and fid not in lnk.gn
    assert lnk.gn["ind/cities/lgd:ulb:1"] == ("999", "gn")


def test_natural_earths_item_wins_where_its_place_and_its_item_are_the_feature():
    feats = _features([
        ("world/cities/geonames:1273294", "city", "IN", 28.6519, 77.2315, {"gn": "1273294"}, "Delhi"),
        # Natural Earth's GeoNames id is another place's (Prague, Oklahoma is not Prague)
        ("world/cities/geonames:4548393", "city", "US", 35.4876, -96.6850, {"gn": "4548393"}, "Prague"),
        ("world/cities/geonames:2643123", "city", "GB", 53.4809, -2.2374, {"gn": "2643123"}, "Manchester"),
        # Natural Earth's Busia, Uganda carries the item of Busia, Kenya, 2 km away
        ("world/cities/geonames:234077", "city", "UG", 0.4669, 34.09, {"gn": "234077"}, "Busia"),
        ("world/cities/geonames:3042030", "city", "LI", 47.1415, 9.5215, {"gn": "3042030"}, "Vaduz"),
        # Natural Earth's Providence has its neighbour's GeoNames id: near, but not named so
        ("world/cities/geonames:5221931", "city", "US", 41.81, -71.37, {"gn": "5221931"}, "East Providence"),
    ])  # fmt: skip
    gn_wkdt = {
        "1273294": "Q3242297",
        "4548393": "Q1953283",
        "2643123": "Q2166304",
        "5221931": "Q54268",
        "234077": "Q1280038",
        "3042030": "Q27439086",
    }
    ne_places = {
        "1273294": "Q1353",
        "4548393": "Q1085",
        "2643123": "Q18125",
        "5221931": "Q18383",
        "234077": "Q1111957",
        "3042030": "Q1844",
    }
    ne_points = {
        "1273294": (28.67, 77.23, ("Delhi",), "IN"),
        "4548393": (50.08, 14.43, ("Prague", "Praha"), "CZ"),
        "2643123": (53.50, -2.25, ("Manchester",), "GB"),
        "5221931": (41.82, -71.41, ("Providence",), "US"),
        "234077": (0.46, 34.10, ("Busia",), "UG"),
        "3042030": (47.13, 9.52, ("Vaduz",), "LI"),
    }
    # GeoNames places that name the items (their "wkdt", or the item's P1566)
    item_places = {"Q1111957": [("KE", 0.4636, 34.1117)], "Q1844": [("LI", 47.1416, 9.5217)]}
    delhi = links.plain("दिल्ली")
    item_labels = {
        "Q1353": {("en", "delhi"), ("hi", delhi)},
        "Q1085": {("cs", "praha")},
        "Q18383": {("en", "providence")},
        "Q1111957": {("en", "busia")},
        "Q18125": {("ur", "manchester")},
    }
    local_names = {
        "world/cities/geonames:1273294": {("hi", delhi)},
        "world/cities/geonames:234077": {("en", "busia")},
        "world/cities/geonames:2643123": {("en", "manchester")},
    }
    lnk = links.build(feats, gn_wkdt, {}, {}, ne_places, {}, ne_points=ne_points, item_places=item_places,
                      item_labels=item_labels, local_names=local_names)  # fmt: skip
    assert lnk.qid["world/cities/geonames:1273294"] == ("Q1353", "qid<-ne")  # Delhi, not Old Delhi
    assert lnk.qid["world/cities/geonames:4548393"] == ("Q1953283", "qid<-gn")  # 7,500 km away
    assert lnk.qid["world/cities/geonames:5221931"] == ("Q54268", "qid<-gn")
    # the item's GeoNames place is in Kenya, though its label is the feature's local name
    assert lnk.qid["world/cities/geonames:234077"] == ("Q1280038", "qid<-gn")
    assert lnk.qid["world/cities/geonames:3042030"] == ("Q1844", "qid<-ne")
    # no GeoNames place locates the item, and no label in a local language is the feature's name
    assert lnk.qid["world/cities/geonames:2643123"] == ("Q2166304", "qid<-gn")
