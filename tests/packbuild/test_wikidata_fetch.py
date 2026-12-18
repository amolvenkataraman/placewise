"""packbuild.localnames.sources.wikidata's fetch: pages kept as they arrive, a stopped run resumed
asking only for the pages missing, Retry-After honoured, a throttled endpoint stopping the run."""

import email.message
import urllib.error

import pytest

from packbuild.localnames.sources import wikidata

KEYS = [f"Q{n}" for n in range(1, 6)]


@pytest.fixture
def archive_root(monkeypatch, tmp_path):
    monkeypatch.setenv("PACKBUILD_ARCHIVE", str(tmp_path / "raw"))
    monkeypatch.setattr(wikidata.time, "sleep", lambda s: None)
    return tmp_path / "raw"


def _answers(fail_at=None):
    asked = []

    def post(endpoint, text):
        asked.append(text)
        if fail_at is not None and len(asked) == fail_at:
            raise wikidata.ThrottledError("QLever: HTTP 429, retry after 2554 s")
        return f"?q\n{len(asked)}\n".encode()

    return post, asked


def test_a_stopped_fetch_keeps_its_pages_and_resumes_with_the_missing_ones(monkeypatch, archive_root):
    post, asked = _answers(fail_at=3)
    monkeypatch.setattr(wikidata, "_post", post)
    with pytest.raises(wikidata.ThrottledError):
        wikidata.fetch(wikidata.LABELS, KEYS, batch=2)
    (partial,) = (archive_root / "wikidata" / ".partial").iterdir()
    assert sorted(p.name for p in partial.glob("page-*")) == ["page-0000.tsv", "page-0001.tsv"]

    post, asked = _answers()
    monkeypatch.setattr(wikidata, "_post", post)
    target = wikidata.fetch(wikidata.LABELS, KEYS, batch=2)
    assert len(asked) == 1  # only the third page
    assert sorted(p.name for p in target.glob("page-*")) == [
        "page-0000.tsv",
        "page-0001.tsv",
        "page-0002.tsv",
    ]
    assert (target / "ids.txt").read_text(encoding="utf-8").split() == KEYS
    assert not list((archive_root / "wikidata" / ".partial").iterdir())
    # archived: asked again, nothing is fetched
    monkeypatch.setattr(wikidata, "_post", lambda *a: pytest.fail("fetched again"))
    assert wikidata.fetch(wikidata.LABELS, KEYS, batch=2) == target


def test_other_keys_or_batch_sizes_start_their_own_partial(archive_root):
    located = type("L", (), {"source": "wikidata", "file": "names_labels/labels"})
    a = wikidata.partial_folder(located, "Q1\n", 2)
    assert a == wikidata.partial_folder(located, "Q1\n", 2)
    assert a != wikidata.partial_folder(located, "Q2\n", 2)
    assert a != wikidata.partial_folder(located, "Q1\n", 3)


def _http_error(code, retry_after=None):
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://qlever.example", code, "busy", headers, None)


def _endpoint(monkeypatch, *outcomes):
    waits, left = [], list(outcomes)

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"ok"

    def urlopen(request, timeout):
        outcome = left.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return Response()

    monkeypatch.setattr(wikidata.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(wikidata.time, "sleep", waits.append)
    return waits


def test_retry_after_is_honoured(monkeypatch):
    waits = _endpoint(monkeypatch, _http_error(503, "120"), _http_error(429, "30"), "ok")
    assert wikidata._post("https://qlever.example", "q") == b"ok"
    assert waits == [120.0, 30.0]


def test_a_long_retry_after_or_429s_to_the_end_stop_the_run(monkeypatch):
    _endpoint(monkeypatch, _http_error(429, "2554"))
    with pytest.raises(wikidata.ThrottledError, match="2554"):
        wikidata._post("https://qlever.example", "q")
    _endpoint(monkeypatch, *[_http_error(429)] * 3)
    with pytest.raises(wikidata.ThrottledError):
        wikidata._post("https://qlever.example", "q", tries=3)


def test_retry_after_as_an_http_date():
    assert wikidata._retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0
    assert wikidata._retry_after("90") == 90.0
    assert wikidata._retry_after(None) is None


def test_labels_more_asks_for_the_items_labels_lacks(monkeypatch, archive_root):
    post, asked = _answers()
    monkeypatch.setattr(wikidata, "_post", post)
    first = wikidata.fetch(wikidata.LABELS, KEYS[:3])
    assert wikidata.asked(first) == {"Q1", "Q2", "Q3"}
    more = wikidata.fetch(wikidata.LABELS_MORE, ["Q5", "Q4"])
    assert more.name == "labels-more" and wikidata.asked(more) == {"Q4", "Q5"}
    assert "VALUES ?item { wd:Q4 wd:Q5 }" in asked[-1]  # the labels query, in id order
