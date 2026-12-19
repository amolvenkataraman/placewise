"""The HTTP JSON API's endpoints, shared by the web server and the local service.

Endpoints (all JSON unless noted):

    GET  /v1/lookup?lat=&lon=&worldview=&languages=&near=0&altitude_m=     one Result
    POST /v1/lookup  {"points": [[lat, lon], ...], "worldview": [...], "languages": [...],
         "near": true, "altitude_m": metres | [metres | null, ...]}     {"results": [Result, ...]}
    POST /v1/lookup_area  {"areas": [[south, west, north, east] | GeoJSON, ...], "worldview", "languages",
         "near"}     {"results": [AreaResult, ...]}   (at most MAX_AREAS areas)

`languages` (`local` and BCP-47 tags, comma-separated in a query string) names the places in those
languages, in order (#14; default: the server's names.languages setting, ["local"]).

When the operator locked the worldview, the body also says `"worldview_locked": true`, once (beside
the Result's fields, or beside "results"); /v1/version describes the lock.
    GET  /v1/find?q=&limit=&country=&admin1=&near=lat,lon&radius_km=&bbox=s,w,n,e&within=&kinds=
         &prefix=1&strict=0&worldview=&geometry=1&languages=      {"results": [Entity, ...]}
    POST /v1/find  {"q": ..., the same names as JSON values}   (keeps `near` out of URLs)
    GET  /v1/get?id=&worldview=&geometry=1&languages=  one Entity (404 not_found for an unknown id)
    POST /v1/parse  {"texts": ["Toronto, ON; Remote - US", ...], "context": ["US", "CA"] | null}
         {"results": [{"remote", "work_modes", "remote_scope", "places": [Place, ...], "unparsed"}, ...]}
         free-text locations read by placewise.text.parse_location, cities confirmed by forward
         search; one result per text, in order (placewise.text.answer)
    GET  /v1/health                          {"status", "data_version", "uptime_s"}
    GET  /v1/attribution[?format=json][&all=1]  the served packs' sources (all=1: every source),
                                             as attribution markdown or registry entries
    GET  /v1/version                         {"placewise", "api", "data_version", "max_batch"}

Errors are `{"error": {"code": ..., "message": ...}}` with the matching HTTP status. Coordinates
reveal where people live and travel, so nothing here logs them (or a request line or query string
that holds them) unless `server.log_coordinates` is on; the access log is method, path, status and
duration.
"""

import math
from urllib.parse import urlsplit

from placewise.config import WorldviewLockedError, effective_worldview
from placewise.constants import server as const
from placewise.model import AreaResult, Entity, Result
from placewise.text.answer import parse_texts

from . import validation
from .http import HandlerBase
from .security import SecurityChecks
from .validation import ApiError, bad, coordinate, no_query_params, query_params

LOOKUP = f"{const.API_PREFIX}/lookup"
LOOKUP_AREA = f"{const.API_PREFIX}/lookup_area"
FIND = f"{const.API_PREFIX}/find"
GET = f"{const.API_PREFIX}/get"
PARSE = f"{const.API_PREFIX}/parse"
HEALTH = f"{const.API_PREFIX}/health"
ATTRIBUTION = f"{const.API_PREFIX}/attribution"
VERSION = f"{const.API_PREFIX}/version"
# path -> (methods, needs an API key when keys are required)
ROUTES = {
    LOOKUP: (("GET", "POST"), True),
    LOOKUP_AREA: (("POST",), True),
    FIND: (("GET", "POST"), True),
    GET: (("GET",), True),
    PARSE: (("POST",), True),
    HEALTH: (("GET",), False),
    ATTRIBUTION: (("GET",), False),
    VERSION: (("GET",), False),
}


class Handler(SecurityChecks, HandlerBase):
    """The request handler both servers use: checks, routing and the endpoints."""

    routes = ROUTES

    def _handle(self):
        server = self.server
        parts = urlsplit(self.path)
        self._check_host()
        self._check_proxy()
        self._check_origin()
        route = ROUTES.get(parts.path)
        if route is None:
            raise ApiError(404, "not_found", "no such endpoint; the API is under /v1/")
        methods, needs_key = route
        if self.command == "OPTIONS":
            return self._preflight(methods)
        if self.command not in methods:
            raise ApiError(
                405,
                "method_not_allowed",
                f"use {' or '.join(methods)}",
                {"Allow": ", ".join((*methods, "OPTIONS"))},
            )
        key = self._authenticate() if needs_key else None

        if parts.path == LOOKUP:
            bucket = f"key:{key.id}" if key else f"ip:{self._client_id()}"
            per_minute = key.rate_limit if key else server.ip_rate_limit
            self._rate_limit(bucket, per_minute, 1)
            if self.command == "GET":
                return self._lookup_one(parts.query)
            return self._lookup_many(bucket, per_minute)
        if parts.path == LOOKUP_AREA:
            bucket = f"key:{key.id}" if key else f"ip:{self._client_id()}"
            per_minute = key.rate_limit if key else server.ip_rate_limit
            self._rate_limit(bucket, per_minute, 1)
            no_query_params(parts.query)
            return self._lookup_area(bucket, per_minute)
        if parts.path in (FIND, GET):
            bucket = f"key:{key.id}" if key else f"ip:{self._client_id()}"
            self._rate_limit(bucket, key.rate_limit if key else server.ip_rate_limit, 1)
            if parts.path == GET:
                return self._get(parts.query)
            return self._find(parts.query if self.command == "GET" else None)
        if parts.path == PARSE:
            bucket = f"key:{key.id}" if key else f"ip:{self._client_id()}"
            per_minute = key.rate_limit if key else server.ip_rate_limit
            self._rate_limit(bucket, per_minute, 1)
            no_query_params(parts.query)
            return self._parse(bucket, per_minute)
        if parts.path == HEALTH:
            return self._health(parts.query)
        if parts.path == VERSION:
            no_query_params(parts.query)
            return self._write_json(200, server.version_info())
        return self._attribution(parts.query)

    # -- endpoints ---------------------------------------------------------------------------------

    def _lookup_one(self, query):
        params = query_params(query, ("lat", "lon", "worldview", "languages", "near", "altitude_m"))
        for name in ("lat", "lon"):
            if name not in params:
                raise bad(f"{name} is required, e.g. /v1/lookup?lat=43.6426&lon=-79.3871")
        lat = coordinate("lat", params["lat"], text=True)
        lon = coordinate("lon", params["lon"], text=True)
        worldview, locked = self._worldview(params.get("worldview"))
        if self.server.settings.server.log_coordinates:
            self._coords = f" lat={lat!r} lon={lon!r}"
        options = _languages(params.get("languages"))
        if not validation.flag("near", params.get("near", "1")):
            options["near"] = False
        if "altitude_m" in params:
            (options["altitude_m"],) = validation.numbers("altitude_m", params["altitude_m"], 1)
        result = self.server.geocoder.lookup(lat, lon, worldview=worldview, **options)
        self._write_json(200, _locked(result.to_dict(), locked))

    def _lookup_many(self, bucket, per_minute):
        server = self.server
        doc = self._read_json()
        if not isinstance(doc, dict):
            raise bad('the body must be a JSON object: {"points": [[lat, lon], ...]}')
        _only(doc, LOOKUP_FIELDS)
        points = doc.get("points")
        if not isinstance(points, list):
            raise bad('"points" must be a list of [lat, lon] pairs')
        max_batch = server.settings.server.max_batch
        if len(points) > max_batch:
            raise ApiError(413, "batch_too_large", f"at most {max_batch} points per request; split the batch")
        lats, lons = [], []
        for i, point in enumerate(points):
            if not isinstance(point, list) or len(point) != 2:
                raise bad(f"points[{i}] must be a [lat, lon] pair")
            lats.append(coordinate("lat", point[0], f"points[{i}]: "))
            lons.append(coordinate("lon", point[1], f"points[{i}]: "))
        worldview, locked = self._worldview(doc.get("worldview"))
        extra = max(1, math.ceil(len(points) / const.POINTS_PER_TOKEN)) - 1
        if extra:
            server.limiter.charge(bucket, per_minute, extra)
        if server.settings.server.log_coordinates and points:
            self._coords = f" points={len(points)} first={lats[0]!r},{lons[0]!r}"
        options = _languages(doc.get("languages"))
        if not validation.flag("near", doc.get("near", True)):
            options["near"] = False
        if doc.get("altitude_m") is not None:
            options["altitude_m"] = validation.altitudes(doc["altitude_m"], len(points))
        results = server.geocoder.lookup_many(lats, lons, worldview=worldview, **options) if points else []
        if len(results) != len(points):
            raise RuntimeError("geocoder returned a different number of results")
        self._write_json(200, _locked({"results": Result.to_dicts(results)}, locked))

    def _lookup_area(self, bucket, per_minute):
        server = self.server
        doc = self._read_json()
        if not isinstance(doc, dict):
            raise bad('the body must be a JSON object: {"areas": [[south, west, north, east], ...]}')
        _only(doc, AREA_FIELDS)
        areas = doc.get("areas")
        if not isinstance(areas, list):
            raise bad('"areas" must be a list of [south, west, north, east] boxes or GeoJSON geometries')
        if len(areas) > const.MAX_AREAS:
            raise ApiError(413, "batch_too_large", f"at most {const.MAX_AREAS} areas per request; split them")
        worldview, locked = self._worldview(doc.get("worldview"))
        options = _languages(doc.get("languages"))
        near = validation.flag("near", doc.get("near", True))
        if len(areas) > 1:  # each costs as much as a request of its own
            server.limiter.charge(bucket, per_minute, len(areas) - 1)
        if server.settings.server.log_coordinates:
            self._coords = f" areas={len(areas)}"
        call = getattr(server.geocoder, "lookup_area_many", None)
        if call is None:
            raise ApiError(501, "not_implemented", "this server's engine has no area lookup")
        try:
            results = call(areas, worldview=worldview, near=near, **options)
        except ValueError as e:  # not an area
            raise bad(str(e)[:200]) from None
        self._write_json(200, _locked({"results": AreaResult.to_dicts(results)}, locked))

    def _find(self, query):
        if query is None:
            doc = self._read_json()
            if not isinstance(doc, dict):
                raise bad('the body must be a JSON object: {"q": "Lake Tahoe", ...}')
            _only(doc, FIND_PARAMS)
            params = {k: v for k, v in doc.items() if v is not None}
        else:
            params = query_params(query, FIND_PARAMS)
        if not isinstance(params.get("q"), str) or not params["q"].strip():
            raise bad("q is required, e.g. /v1/find?q=Lake+Tahoe")
        options = validation.find_options(params)
        worldview, locked = self._worldview(params.get("worldview"))
        found = self._search(
            "find", params["q"], worldview=worldview, **options, **_languages(params.get("languages"))
        )
        self._write_json(200, _locked({"results": Entity.to_dicts(found)}, locked))

    def _get(self, query):
        params = query_params(query, ("id", "worldview", "geometry", "languages"))
        ident = params.get("id", "")
        if not ident.strip() or len(ident) > const.MAX_FIND_TEXT_CHARS:
            raise bad("id is required, e.g. /v1/get?id=iso:CA-ON")
        worldview, locked = self._worldview(params.get("worldview"))
        geometry = validation.flag("geometry", params.get("geometry", "0"))
        try:
            entity = self._search(
                "get", ident, worldview=worldview, geometry=geometry, **_languages(params.get("languages"))
            )
        except KeyError:
            raise ApiError(404, "not_found", "no place with that id in the served packs") from None
        self._write_json(200, _locked(entity.to_dict(), locked))

    def _parse(self, bucket, per_minute):
        server = self.server
        doc = self._read_json()
        if not isinstance(doc, dict):
            raise bad('the body must be a JSON object: {"texts": ["Toronto, ON", ...]}')
        _only(doc, ("texts", "context"))
        texts = doc.get("texts")
        if not isinstance(texts, list):
            raise bad('"texts" must be a list of location strings')
        max_batch = server.settings.server.max_batch
        if len(texts) > max_batch:
            raise ApiError(413, "batch_too_large", f"at most {max_batch} texts per request; split the batch")
        for i, text in enumerate(texts):
            if text is not None and not isinstance(text, str):
                raise bad(f"texts[{i}] must be a string or null")
            if text and len(text) > const.MAX_PARSE_TEXT_CHARS:
                raise bad(f"texts[{i}] is longer than {const.MAX_PARSE_TEXT_CHARS} characters")
        context = validation.parse_context(doc.get("context"))
        extra = max(1, math.ceil(len(texts) / const.TEXTS_PER_TOKEN)) - 1
        if extra:
            server.limiter.charge(bucket, per_minute, extra)
        try:
            results = parse_texts(texts, server.gazetteer(), context)
        except ValueError as e:  # an unknown context country
            raise bad(str(e)[:200]) from None
        self._write_json(200, {"results": results})

    def _search(self, method, text, **options):
        call = getattr(self.server.geocoder, method, None)
        if call is None:
            raise ApiError(501, "not_implemented", "this server's engine has no forward search")
        try:
            return call(text, **options)
        except KeyError:
            raise
        except ValueError as e:
            raise bad(str(e)[:200]) from None

    def _worldview(self, requested):
        """(worldview to pass on, whether the operator's lock applies), decided by
        config.effective_worldview so the server and the lookup engine agree. Locked requests pass
        None and the engine applies its own locked order."""
        requested = validation.worldview(requested)
        try:
            order, locked = effective_worldview(self.server.worldview_settings(), requested)
        except WorldviewLockedError:
            lock = self.server.worldview_lock()
            raise ApiError(
                403,
                "worldview_locked",
                f"this server's worldview is fixed to {', '.join(lock.order)}; leave worldview out",
            ) from None
        if locked:
            return None, True
        return (order if requested is not None else None), False

    def _health(self, query):
        no_query_params(query)
        self._write_json(200, self.server.health())

    def _attribution(self, query):
        params = query_params(query, ("format", "all"))
        fmt = params.get("format", "markdown")
        if fmt not in ("markdown", "json"):
            raise bad("format must be markdown or json")
        everything = params.get("all", "0")
        if everything not in ("0", "1"):
            raise bad("all must be 0 or 1")
        content_type, body = self.server.attribution(fmt, everything=everything == "1")
        self._write(200, body, content_type, cache="public, max-age=3600")


LOOKUP_FIELDS = ("points", "worldview", "languages", "near", "altitude_m")
AREA_FIELDS = ("areas", "worldview", "languages", "near")
FIND_PARAMS = (
    "q", "limit", "country", "admin1", "near", "radius_km", "bbox", "within", "kinds", "prefix",
    "strict", "worldview", "geometry", "languages",
)  # fmt: skip


def _only(doc, allowed):
    """Refuse a body with fields the endpoint doesn't have."""
    if unknown := sorted(set(doc) - set(allowed)):
        raise bad(f"unknown field(s) {', '.join(unknown)[:100]}; allowed: {', '.join(allowed)}")


def _languages(value):
    """The `languages` keyword for the geocoder, only when the request gives one."""
    found = validation.languages(value)
    return {} if found is None else {"languages": found}


def _locked(envelope, locked):
    """The response body, flagged once (not per result) when the operator's lock applied."""
    if locked:
        envelope["worldview_locked"] = True
    return envelope
