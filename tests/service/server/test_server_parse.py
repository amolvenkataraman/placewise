"""The HTTP API's location-text endpoint over real sockets: POST /v1/parse."""

import pytest
from server_kit import call

from placewise.model import ServerSettings, Settings


def test_parse_reads_each_text_in_order(serve):
    texts = ["Toronto, ON; Remote - US", "Remote (Canada)", "Kitchener, ON, CA", "", None, "na; US"]
    reply = call(serve(), "POST", "/v1/parse", json_body={"texts": texts})
    assert reply.status == 200
    first, remote, kitchener, empty, null, placeholder = reply.json["results"]
    assert first["remote"] is True and first["work_modes"] == ["remote"] and first["remote_scope"] == ["US"]
    assert first["places"] == [
        {"city": "Toronto", "admin1_code": "ON", "admin1_name": "Ontario", "country": "CA", "metro": "GTA",
         "confidence": 1.0},
        {"country": "US", "remote": True, "confidence": 1.0},
    ]  # fmt: skip
    assert remote["places"] == [{"country": "CA", "remote": True, "confidence": 1.0}]
    assert [p["admin1_code"] for p in kitchener["places"]] == ["ON"]
    for result in (empty, null):
        assert result == {"remote": False, "work_modes": [], "remote_scope": [], "places": [], "unparsed": []}
    assert [p["country"] for p in placeholder["places"]] == ["US"] and placeholder["unparsed"] == ["na"]


def test_parse_takes_a_context(serve):
    def london(context):
        body = {"texts": ["London"], "context": context}
        return call(serve(), "POST", "/v1/parse", json_body=body).json["results"][0]["places"][0]

    assert london(None)["country"] == "GB"
    assert london(["CA"])["admin1_code"] == "ON"
    assert london("CA")["country"] == "CA"  # one code may be given bare


def test_parse_lists_each_place_once(serve):
    body = {"texts": ["San Francisco, CA; Sunnyvale, CA; San Francisco, CA"]}
    places = call(serve(), "POST", "/v1/parse", json_body=body).json["results"][0]["places"]
    assert [p["city"] for p in places] == ["San Francisco", "Sunnyvale"]


@pytest.mark.parametrize(
    "body",
    [
        [],
        {"text": ["Toronto"]},
        {"texts": "Toronto"},
        {"texts": [1]},
        {"texts": ["x" * 2001]},
        {"texts": ["Toronto"], "context": 3},
        {"texts": ["Toronto"], "context": ["Atlantis"]},
        {"texts": ["Toronto"], "context": ["CA"] * 51},
    ],
)
def test_parse_rejects_bad_input(serve, body):
    reply = call(serve(), "POST", "/v1/parse", json_body=body)
    assert reply.status == 400 and reply.error_code == "bad_request"


def test_parse_batch_limit_and_method(serve):
    server = serve(Settings(server=ServerSettings(max_batch=3)))
    ok = call(server, "POST", "/v1/parse", json_body={"texts": ["Toronto"] * 3})
    assert ok.status == 200 and len(ok.json["results"]) == 3
    reply = call(server, "POST", "/v1/parse", json_body={"texts": ["Toronto"] * 4})
    assert (reply.status, reply.error_code) == (413, "batch_too_large")
    reply = call(server, "GET", "/v1/parse")
    assert reply.status == 405 and "POST" in reply.headers["Allow"]


def test_parse_confirms_cities_with_the_servers_search(serve, fake):
    # the fake search knows no settlements, so cities stay unconfirmed, but it is asked
    call(serve(), "POST", "/v1/parse", json_body={"texts": ["Smallville, TX"]})
    assert any(kind == "find" for kind, _, _ in fake.calls)
