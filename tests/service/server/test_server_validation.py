"""Request bodies as JSON: nesting is bounded before the decoder sees it (Python's JSON decoder
recurses per level, and a deep body overflowed a request thread's 128 KB stack on musl)."""

import pytest

from placewise.constants import server as const
from placewise.service.server.validation import ApiError, decode_json


def test_bodies_within_the_depth_decode():
    depth = const.MAX_JSON_DEPTH
    assert decode_json(b"[" * depth + b"]" * depth) is not None
    assert decode_json(b'{"points": [[43.6, -79.4]], "worldview": "IN"}')["points"] == [[43.6, -79.4]]


@pytest.mark.parametrize("body", [b"[" * 100_000, b'{"a":' * 1000, b"[" * (const.MAX_JSON_DEPTH + 1)])
def test_deeper_bodies_are_refused_before_parsing(body):
    with pytest.raises(ApiError) as caught:
        decode_json(body)
    assert caught.value.status == 400 and "deeper" in caught.value.message


def test_brackets_inside_strings_dont_count():
    text = '"' + "[" * 1000 + '\\"' + "{" * 10 + '"'
    assert decode_json(f'{{"text": {text}}}'.encode())["text"].startswith("[[[")
