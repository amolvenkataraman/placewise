"""Running the corpus over packs: every query answered once, in order, the bytes the same for any
number of workers, and `--queries-from` asking exactly a corpus's queries."""

import pytest
from golden_kit import write_e2e, write_world

from placewise.tools.golden import corpus, plan, run
from placewise.tools.golden.__main__ import main


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    root = tmp_path_factory.mktemp("golden")
    write_world(root / "packs")
    return root / "packs", write_e2e(root / "e2e")


def test_pack_dirs_put_world_first(setup, tmp_path):
    packs, _ = setup
    assert [p.name for p in run.pack_dirs(packs)] == ["world-2026.11"]
    with pytest.raises(FileNotFoundError):
        run.pack_dirs(tmp_path)


def test_share_alike_packs_join_a_run_only_with_share_alike(tmp_path):
    write_world(tmp_path)
    (tmp_path / "rus-sa-2026.11").mkdir()
    (tmp_path / "rus-sa-2026.11" / "pack.json").write_text("{}")
    assert [p.name for p in run.pack_dirs(tmp_path)] == ["world-2026.11"]
    assert [p.name for p in run.pack_dirs(tmp_path, share_alike=True)] == ["world-2026.11", "rus-sa-2026.11"]


def _corpus(setup, out, *extra):
    packs, e2e = setup
    args = ["run", str(out), "--packs", str(packs), "--e2e-dir", str(e2e), "--uniform", "50"]
    assert main([*args, "--borders", "20", "--disputed", "4", *extra]) == 0
    return out


def test_answers_every_query_in_order(setup, tmp_path):
    out = _corpus(setup, tmp_path / "a.jsonl.gz", "--workers", "1")
    header, records = corpus.read(out)
    records = list(records)
    assert header["data_version"] == "world-2026.11" and header["packs"] == ["world-2026.11"]
    assert len(records) == header["queries"] == sum(header["sets"].values())
    first_query, first = records[0]
    assert first_query == {"op": "lookup", "set": "e2e", "lat": 10.75, "lon": -149.5}
    assert first["country"]["id"] == "iso:XA" and "data_version" not in first
    by_view = {q.get("worldview"): r for q, r in records if q["set"] == "e2e" and q["lat"] == 10.9}
    assert by_view[None]["country"]["id"] == "iso:XB" and by_view["XA"]["country"]["id"] == "iso:XA"
    searches = [r for q, r in records if q["op"] in ("find", "suggest")]
    assert searches and all(isinstance(r, list | dict) for r in searches)


def test_bytes_dont_depend_on_workers(setup, tmp_path):
    one = _corpus(setup, tmp_path / "one.jsonl.gz", "--workers", "1")
    two = _corpus(setup, tmp_path / "two.jsonl.gz", "--workers", "2")
    assert corpus.sha256(one) == corpus.sha256(two)


def test_queries_from_a_corpus_ask_the_same(setup, tmp_path):
    first = _corpus(setup, tmp_path / "first.jsonl.gz", "--workers", "1")
    again = tmp_path / "again.jsonl.gz"
    packs, _ = setup
    assert (
        main(["run", str(again), "--packs", str(packs), "--queries-from", str(first), "--workers", "1"]) == 0
    )
    queries = [q for q, _ in corpus.read(first)[1]]
    assert [q for q, _ in corpus.read(again)[1]] == queries
    assert plan.from_corpus(first)[0][:3] == ("lookup", "e2e", {})


def test_the_share_alike_suffix_is_the_constant():
    # spelled out in run.py so the tool runs over a base package without it (CI's golden base)
    from placewise.constants.packs import SHARE_ALIKE_SUFFIX
    from placewise.tools.golden import run

    assert run._SA == SHARE_ALIKE_SUFFIX
