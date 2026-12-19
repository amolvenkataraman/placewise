"""A client for the placewise HTTP API (a local service or a hosted server), with the same
interface as the library's Geocoder, so switching is one line:

    geo = Geocoder()                                          # in-process
    geo = Client("http://127.0.0.1:8770")                     # the local service
    geo = Client("unix:///run/user/1000/placewise.sock")      # the local service, Unix socket
    geo = Client("https://geo.example.org", key="pw_...")     # a hosted server

Lookups are sent as POST bodies even for one point, so coordinates never appear in URLs (and so in
proxy logs or browser history). Large `lookup_many` calls are split into the server's max_batch.
Uses only the standard library (service/transport.py has the connections and the errors).
"""

import math

from placewise.constants import defaults
from placewise.constants import server as const
from placewise.model import AreaResult, Entity, Result
from placewise.model.geometry import box_or_polygon

from .transport import (
    AuthenticationError,
    BadRequestError,
    ForbiddenError,
    MethodNotAllowedError,
    NotFoundError,
    PayloadTooLargeError,
    RateLimitError,
    ServerError,
    ServiceError,
    Transport,
    TransportError,
)


class Client(Transport):
    """`Client(url, key=None, timeout=30)`; url is http://, https:// or unix:///path/to.sock.

    max_batch: points per request; by default the server's (asked once, from /v1/version).
    headers: extra request headers."""

    def __init__(self, url, key=None, timeout=const.CLIENT_TIMEOUT_S, *, max_batch=None, headers=None):
        super().__init__(url, key, timeout, headers=headers)
        self.max_batch = max_batch

    # -- the Geocoder interface --------------------------------------------------------------------

    def lookup(self, lat, lon, *, worldview=None, near=True, altitude_m=None, languages=None):
        """One point -> Result, as Geocoder.lookup."""
        altitude = None if altitude_m is None else [float(altitude_m)]
        return self._lookup_chunk([float(lat)], [float(lon)], worldview, languages, near, altitude)[0]

    def lookup_many(self, lats, lons, *, worldview=None, near=True, altitude_m=None, languages=None):
        """Many points -> [Result], in order, as Geocoder.lookup_many; split into the server's
        max_batch transparently."""
        lats, lons = [float(v) for v in lats], [float(v) for v in lons]
        if len(lats) != len(lons):
            raise ValueError(f"lats and lons differ in length ({len(lats)} and {len(lons)})")
        if altitude_m is not None:
            one = not hasattr(altitude_m, "__len__")
            altitude_m = [float(altitude_m)] * len(lats) if one else [float(v) for v in altitude_m]
            if len(altitude_m) != len(lats):
                raise ValueError(f"{len(lats)} points but {len(altitude_m)} altitudes")
        size = self._batch_size() if lats else 1
        out = []
        for at in range(0, len(lats), size):
            part = slice(at, at + size)
            alt = None if altitude_m is None else altitude_m[part]
            out += self._lookup_chunk(lats[part], lons[part], worldview, languages, near, alt)
        return out

    def lookup_area(self, south=None, west=None, north=None, east=None, *, polygon=None, worldview=None,
                    near=True, languages=None):  # fmt: skip
        """The AreaResult for a box or a `polygon`, as Geocoder.lookup_area."""
        area = box_or_polygon(south, west, north, east, polygon)
        return self.lookup_area_many([area], worldview=worldview, near=near, languages=languages)[0]

    def lookup_area_many(self, areas, *, worldview=None, near=True, languages=None):
        """AreaResults for many areas, in order, as Geocoder.lookup_area_many; split into requests
        the server takes."""
        areas, out = [_plain(a) for a in areas], []
        for at in range(0, len(areas), const.MAX_AREAS):
            body = {"areas": areas[at : at + const.MAX_AREAS]}
            out += self._looked_up("/v1/lookup_area", body, AreaResult, len(body["areas"]), worldview,
                                   languages, near)  # fmt: skip
        return out

    def suggest(self, text, limit=10, **context):
        """Type-ahead: `find(text, prefix=True)` with the same options."""
        return self.find(text, limit=limit, prefix=True, **context)

    def find(self, text, **options):
        """Places named `text` -> [Entity]; the options of placewise.search.find (sent as a POST
        body, so `near` stays out of URLs)."""
        body = {"q": str(text)}
        for name, value in options.items():
            if value is None:
                continue
            if name in ("near", "bbox"):
                value = [value.lat, value.lon] if hasattr(value, "lat") else list(value)
                if hasattr(options[name], "as_tuple"):
                    value = list(options[name].as_tuple())
            elif name in ("country", "admin1", "kinds"):
                value = [value] if isinstance(value, str) else [str(getattr(v, "value", v)) for v in value]
            elif name == "within":
                value = str(getattr(getattr(value, "place", None), "id", value))
            elif name in ("worldview", "languages"):
                value = [p.strip() for p in value.split(",")] if isinstance(value, str) else list(value)
            body[name] = value
        payload = self._request("POST", "/v1/find", body)
        try:
            return [Entity.from_dict(item) for item in payload["results"]]
        except (KeyError, TypeError, ValueError) as e:
            raise TransportError(f"unexpected answer from {self.url}: {e}") from None

    def parse(self, texts, *, context=None):
        """Free-text locations ("Toronto, ON; Remote - US") read by the server, cities confirmed by
        its search -> one dict per text, in order, as POST /v1/parse answers (remote, work_modes,
        remote_scope, places, unparsed). A single string gives a single dict. `context`: the
        country or countries the texts most likely refer to. Long lists are sent in batches."""
        single = isinstance(texts, str)
        texts = [texts] if single else list(texts)
        if isinstance(context, str):
            context = [context]
        size, out = self._batch_size(), []
        for start in range(0, len(texts), size):
            body = {
                "texts": texts[start : start + size],
                "context": None if context is None else list(context),
            }
            payload = self._request("POST", "/v1/parse", body)
            try:
                results = payload["results"]
            except (KeyError, TypeError):
                raise TransportError(f"unexpected answer from {self.url}") from None
            if not isinstance(results, list) or len(results) != len(body["texts"]):
                raise TransportError(f"unexpected answer from {self.url}: wrong number of results")
            out += results
        return out[0] if single else out

    def get(self, ident, *, worldview=None, geometry=False, languages=None):
        """The Entity with placewise id `ident`; KeyError when the server doesn't have it."""
        from urllib.parse import urlencode

        query = {"id": str(ident)}
        if worldview is not None:
            query["worldview"] = worldview if isinstance(worldview, str) else ",".join(worldview)
        if geometry:
            query["geometry"] = "1"
        if languages is not None:
            query["languages"] = languages if isinstance(languages, str) else ",".join(languages)
        try:
            payload = self._request("GET", "/v1/get?" + urlencode(query))
        except NotFoundError as e:
            if e.code == "not_found" and "id" in e.message:
                raise KeyError(str(ident)) from None
            raise
        try:
            return Entity.from_dict(payload)
        except (TypeError, ValueError) as e:
            raise TransportError(f"unexpected answer from {self.url}: {e}") from None

    def outline(self, ident, simplify_m=None):
        """The place's outline as a GeoJSON geometry dict, as Geocoder.outline (simplified here)."""
        entity = self.get(ident, geometry=True)
        return entity.outline.to_geojson(simplify_m) if entity.outline is not None else None

    @property
    def data_version(self):
        return self.health().get("data_version")

    # -- other endpoints ---------------------------------------------------------------------------

    def health(self):
        return self._request("GET", "/v1/health")

    def version(self):
        return self._request("GET", "/v1/version")

    def attribution(self, format="markdown"):
        """The attribution markdown, or with format="json" the source registry."""
        if format == "json":
            return self._request("GET", "/v1/attribution?format=json")
        return self._request("GET", "/v1/attribution", raw=True)

    # -- plumbing ----------------------------------------------------------------------------------

    def _batch_size(self):
        if self.max_batch is None:
            try:
                self.max_batch = int(self.version().get("max_batch") or defaults.SERVER_MAX_BATCH)
            except (NotFoundError, ValueError, TypeError):
                self.max_batch = defaults.SERVER_MAX_BATCH
        return max(1, int(self.max_batch))

    def _lookup_chunk(self, lats, lons, worldview, languages=None, near=True, altitude=None):
        body = {"points": [[a, b] for a, b in zip(lats, lons, strict=True)]}
        for value in (*lats, *lons):
            if not math.isfinite(value):
                raise BadRequestError("lat and lon must be finite numbers")
        if altitude is not None:
            body["altitude_m"] = [None if math.isnan(v) else v for v in altitude]
        return self._looked_up("/v1/lookup", body, Result, len(lats), worldview, languages, near)

    def _looked_up(self, path, body, model, n, worldview, languages, near):
        """The server's `n` answers to a lookup's `body`, as `model`s."""
        if not near:  # left out when true: servers before 0.3 don't know the field
            body["near"] = False
        for name, value in (("worldview", worldview), ("languages", languages)):
            if value is not None:
                body[name] = [p.strip() for p in value.split(",")] if isinstance(value, str) else list(value)
        payload = self._request("POST", path, body)
        try:
            results = [model.from_dict(item) for item in payload["results"]]
        except (KeyError, TypeError, ValueError) as e:
            raise TransportError(f"unexpected answer from {self.url}: {e}") from None
        if len(results) != n:
            raise TransportError(f"{self.url} answered {len(results)} results for {n}")
        return results


def _plain(area):
    """An area (nested sequences, NumPy's included, or GeoJSON) as JSON takes it."""
    if isinstance(area, dict):
        return {k: _plain(area[k]) for k in ("type", "geometry", "coordinates") if k in area}
    if hasattr(area, "tolist"):
        return area.tolist()
    return [_plain(v) for v in area] if isinstance(area, list | tuple) else area


__all__ = [
    "AuthenticationError",
    "BadRequestError",
    "Client",
    "ForbiddenError",
    "MethodNotAllowedError",
    "NotFoundError",
    "PayloadTooLargeError",
    "RateLimitError",
    "ServerError",
    "ServiceError",
    "TransportError",
]
