"""Request input parsing and validation: coordinates, worldviews, query strings, Content-Length and
JSON bodies, plus the ApiError every check raises (turned into a JSON error answer by the handler)."""

import json
import math
import re
from urllib.parse import parse_qs

from placewise.constants import server as const
from placewise.model import WorldviewSettings


class ApiError(Exception):
    def __init__(self, status, code, message, headers=None):
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers or {}


def bad(message):
    return ApiError(400, "bad_request", message)


def coordinate(name, value, where="", *, text=False):
    """A validated lat or lon; `text` accepts a query-string value, JSON must hold a number."""
    limit = 90.0 if name == "lat" else 180.0
    if text and isinstance(value, str):
        if not value.strip() or len(value) > const.MAX_QUERY_VALUE_CHARS:
            raise bad(f"{where}{name} must be a number between -{limit:g} and {limit:g}")
        try:
            value = float(value)
        except ValueError:
            raise bad(f"{where}{name} must be a number between -{limit:g} and {limit:g}") from None
    elif type(value) not in (int, float):  # bool is an int subclass, and not a coordinate
        raise bad(f"{where}{name} must be a number between -{limit:g} and {limit:g}")
    if isinstance(value, int) and abs(value) > limit:
        raise bad(f"{where}{name} must be between -{limit:g} and {limit:g}")
    value = float(value)
    if not math.isfinite(value) or abs(value) > limit:
        raise bad(f"{where}{name} must be a finite number between -{limit:g} and {limit:g}")
    return value


def worldview(value):
    """A request's worldview (comma-separated text or a list of strings) as a validated tuple."""
    if value is None:
        return None
    if isinstance(value, str):
        if len(value) > const.MAX_QUERY_VALUE_CHARS:
            raise bad("worldview is too long")
        parts = [p.strip() for p in value.split(",")] if value.strip() else []
    elif isinstance(value, list) and all(isinstance(v, str) for v in value):
        parts = value
    else:
        raise bad("worldview must be a list of ISO country codes, de_facto or disputed")
    try:
        return WorldviewSettings(order=tuple(parts)).order
    except ValueError as e:
        raise bad(str(e)) from None


def altitudes(value, n):
    """/v1/lookup "altitude_m": one number for every point, or a list of one number or null (not
    known) per point."""
    each = value if isinstance(value, list) else [value]
    for v in each:
        if v is None and each is value:
            continue
        if type(v) not in (int, float) or not math.isfinite(v):
            raise bad('"altitude_m" must be a number, or a list of a number or null per point')
    if each is not value:
        return float(value)
    if len(value) != n:
        raise bad(f'"altitude_m" must have one value per point ({len(value)} given for {n})')
    return [math.nan if v is None else float(v) for v in value]


def languages(value):
    """A request's languages (comma-separated text or a list of strings: `local` and BCP-47
    tags, #14) as a canonical tuple, None when not given."""
    if value is None:
        return None
    if isinstance(value, str):
        if len(value) > const.MAX_QUERY_VALUE_CHARS:
            raise bad("languages is too long")
        parts = [p.strip() for p in value.split(",") if p.strip()]
    elif isinstance(value, list) and all(isinstance(v, str) for v in value):
        parts = value
    else:
        raise bad('languages must be a list of language tags or "local", e.g. ["local", "en"]')
    if len(parts) > const.MAX_LANGUAGES:
        raise bad(f"at most {const.MAX_LANGUAGES} languages")
    from placewise import _core

    try:
        return tuple(_core.language_tag(p) for p in parts)
    except ValueError as e:
        raise bad(str(e)[:200]) from None


def query_params(query, allowed):
    """The query string as {name: value}, refusing unknown and repeated parameters."""
    try:
        params = parse_qs(query, keep_blank_values=True, max_num_fields=len(allowed) + 1)
    except ValueError:
        raise bad(f"too many query parameters; allowed: {', '.join(allowed)}") from None
    if unknown := sorted(set(params) - set(allowed)):
        raise bad(f"unknown query parameter(s) {', '.join(unknown)[:100]}; allowed: {', '.join(allowed)}")
    if repeated := sorted(k for k, v in params.items() if len(v) > 1):
        raise bad(f"query parameter(s) given more than once: {', '.join(repeated)}")
    return {k: v[0] for k, v in params.items()}


def no_query_params(query):
    query_params(query, ())


def content_length(headers, required=True):
    """The Content-Length header as an int; None (or an error when `required`) if missing or bad."""
    text = headers.get("Content-Length")
    if text is None:
        if required:
            raise ApiError(411, "length_required", "send the body with a Content-Length header")
        return None
    if not text.isdigit() or len(text) > 18:
        if required:
            raise bad("invalid Content-Length")
        return None
    return int(text)


_STRINGS = re.compile(rb'"(?:[^"\\]|\\.)*"')
_NOT_BRACKETS = re.compile(rb"[^\[\]{}]+")


def decode_json(raw):
    """A request body as JSON; NaN and Infinity are refused like any other invalid JSON, and so is
    nesting deeper than MAX_JSON_DEPTH (checked before parsing)."""
    if _too_deep(raw):
        raise bad(f"the body nests deeper than {const.MAX_JSON_DEPTH} levels")
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise bad("the body is not valid JSON") from None


def _too_deep(raw):
    """Whether brackets outside strings nest deeper than MAX_JSON_DEPTH."""
    depth = 0
    for b in _NOT_BRACKETS.sub(b"", _STRINGS.sub(b"", raw)):
        depth += 1 if b in b"[{" else -1
        if depth > const.MAX_JSON_DEPTH:
            return True
    return False


def _reject_constant(name):
    raise ValueError(f"{name} is not valid JSON")


def parse_context(value):
    """/v1/parse "context": null, one country code or name, or a list of them."""
    if value is None:
        return None
    if isinstance(value, str):
        value = [value]
    if (
        not isinstance(value, list)
        or len(value) > const.MAX_PARSE_CONTEXT
        or not all(isinstance(v, str) and 0 < len(v) <= const.MAX_QUERY_VALUE_CHARS for v in value)
    ):
        raise bad(
            f'"context" must be null or a list of up to {const.MAX_PARSE_CONTEXT} country codes, '
            'e.g. ["US", "CA"]'
        )
    return value or None


def find_options(params):
    """/v1/find parameters (query-string text or JSON values) as Search.find keyword arguments."""
    for name, value in params.items():
        if isinstance(value, str) and len(value) > const.MAX_FIND_TEXT_CHARS:
            raise bad(f"{name} is too long")
    out = {}
    limit = params.get("limit", const.DEFAULT_FIND_LIMIT)
    try:
        out["limit"] = int(limit)
    except (TypeError, ValueError):
        raise bad("limit must be a whole number") from None
    if not 1 <= out["limit"] <= const.MAX_FIND_LIMIT:
        raise bad(f"limit must be 1-{const.MAX_FIND_LIMIT}")
    for name in ("country", "admin1", "kinds"):
        if name in params:
            out[name] = _texts(name, params[name])
    if "within" in params:
        out["within"] = str(params["within"])
    if "near" in params:
        lat, lon = numbers("near", params["near"], 2)
        out["near"] = (coordinate("lat", lat), coordinate("lon", lon))
    if "radius_km" in params:
        (out["radius_km"],) = numbers("radius_km", params["radius_km"], 1)
    if "bbox" in params:
        out["bbox"] = numbers("bbox", params["bbox"], 4)
    for name, default in (("prefix", False), ("strict", True), ("geometry", False)):
        out[name] = flag(name, params.get(name, default))
    return out


def _texts(name, value):
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    raise bad(f"{name} must be text or a list of text")


def numbers(name, value, n):
    if isinstance(value, str):
        value = value.split(",")
    elif isinstance(value, int | float) and not isinstance(value, bool):
        value = [value]
    if not isinstance(value, list | tuple) or len(value) != n:
        raise bad(f"{name} must be {n} number(s)")
    try:
        numbers = tuple(float(v) for v in value if not isinstance(v, bool))
    except (TypeError, ValueError):
        raise bad(f"{name} must be {n} number(s)") from None
    if len(numbers) != n or not all(math.isfinite(v) for v in numbers):
        raise bad(f"{name} must be {n} finite number(s)")
    return numbers


def flag(name, value):
    if isinstance(value, bool):
        return value
    if value in ("1", "true"):
        return True
    if value in ("0", "false"):
        return False
    raise bad(f"{name} must be 0 or 1")
