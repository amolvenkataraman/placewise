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
