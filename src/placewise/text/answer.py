"""Parsed location texts as plain data: what `Geocoder.parse`, `Client.parse` and /v1/parse answer."""

from .parse import parse_location


def parse_texts(texts, gazetteer=None, context=None):
    """One dict per text (`parse_result`), in order; None is an empty text."""
    return [parse_result(parse_location(text or "", gazetteer, context=context)) for text in texts]


def parse_result(parsed):
    """A ParsedLocation as a dict. `places` are the parts' likeliest readings in the
    order written, each place once, keys left out when unknown: city, admin1_code (without the
    country: "ON", "BW"), admin1_name, country (alpha-2), metro ("GTA"), id (the place's placewise id
    when search confirmed the city), remote (the place a remote listing is limited to) and
    confidence. `remote` is whether any part of the text says remote."""
    places, seen = [], set()
    for part in parsed.parts:
        place = {
            "city": part.city,
            "admin1_code": part.admin1_code,
            "admin1_name": part.admin1_name,
            "country": part.country_iso2,
            "metro": part.region,
            "id": part.place.id if part.city_verified and part.place is not None else None,
        }
        place = {k: v for k, v in place.items() if v is not None}
        k = (place.get("city"), place.get("admin1_code"), place.get("country"), place.get("metro"))
        if not place or k in seen:
            continue
        seen.add(k)
        if part.remote:
            place["remote"] = True
        place["confidence"] = part.confidence
        places.append(place)
    return {
        "remote": parsed.is_remote,
        "work_modes": list(parsed.work_modes),
        "remote_scope": list(parsed.remote_scope),
        "places": places,
        "unparsed": list(parsed.unparsed),
    }
