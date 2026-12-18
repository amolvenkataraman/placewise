"""The frozen 2026.11.1 release's pointer (packbuild.frozen): the index.json every later release
uploads, byte for byte, so that placewise 0.1.x and 0.2.x, which fetch
releases/latest/download/index.json, keep installing data 2026.11.1. Nothing touches the network."""

import hashlib
import json

import pytest
from test_release_publish import _view

from packbuild import datasets, frozen
from placewise.store.operations.index import parse_index

LATEST = "https://github.com/amolvenkataraman/placewise-data/releases/latest/download/index.json"


def test_the_pointer_is_the_frozen_index_with_absolute_urls():
    data = frozen.POINTER.read_bytes()
    assert _sha_bytes(data) == frozen.POINTER_SHA256
    assert frozen.check_pointer(data) == []
    # undo the URLs and the frozen release's own index.json comes back, byte for byte
    doc = json.loads(data)
    for entry in doc["packs"].values():
        entry["url"] = entry["url"].removeprefix(frozen.FROZEN_DOWNLOAD)
    original = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode()
    assert (len(original), _sha_bytes(original)) == frozen.FROZEN_ASSETS["index.json"]
    assert frozen.pointer_bytes(original) == data


def test_old_clients_resolve_the_pointer_to_the_frozen_archives():
    # 0.1.x and 0.2.x resolve each URL against the index URL (latest/download/), as this store does
    # for index.json; absolute URLs are kept as they are, so the archives come from 2026.11.1
    index = parse_index(frozen.POINTER.read_bytes(), LATEST)
    assert len(index.urls) == 14
    for name, url in index.urls.items():
        version = index.packs[name].version
        assert url == f"{frozen.FROZEN_DOWNLOAD}{name}-{version}.tar.xz"


def test_check_pointer_finds_a_relative_url_or_a_missing_or_changed_pack():
    doc = json.loads(frozen.POINTER.read_bytes())
    doc["packs"]["usa"]["url"] = "usa-2026.11.1.tar.xz"
    doc["packs"]["can"]["sha256"] = "0" * 64
    del doc["packs"]["ind"]
    problems = frozen.check_pointer(json.dumps(doc).encode())
    absolute = frozen.FROZEN_DOWNLOAD + "usa-2026.11.1.tar.xz"
    assert f"usa: url 'usa-2026.11.1.tar.xz', not {absolute}" in problems
    assert "can: not the frozen can-2026.11.1.tar.xz" in problems
    assert "ind-2026.11.1.tar.xz: not listed" in problems


def test_latest_problems_need_the_pointer_or_the_frozen_index():
    def latest(tag, digest):
        assets = [{"name": "index-v3.json", "digest": "sha256:" + "1" * 64}]
        if digest:
            assets.append({"name": "index.json", "digest": "sha256:" + digest})
        return {"tagName": tag, "assets": assets}

    assert frozen.latest_problems(_view()) == []
    assert frozen.latest_problems(latest("2026.12", frozen.POINTER_SHA256)) == []
    assert "would get a 404" in frozen.latest_problems(latest("2026.12", None))[0]
    assert "not " + frozen.POINTER_SHA256 in frozen.latest_problems(latest("2026.12", "2" * 64))[0]
    # the frozen release's own index is not the pointer, and the pointer is not its index
    assert frozen.latest_problems(latest("2026.11.1", frozen.POINTER_SHA256))


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


ATTEST = datasets.root().parent / ".github" / "workflows" / "attest.yml"  # placewise-data's


@pytest.mark.skipif(not ATTEST.is_file(), reason="no placewise-data checkout with its attest workflow")
def test_placewise_datas_attest_workflow_checks_this_pointer():
    text = ATTEST.read_text(encoding="utf-8")
    assert f"POINTER_SHA256: {frozen.POINTER_SHA256}" in text
    assert f'FROZEN_TAG: "{frozen.FROZEN_TAG}"' in text
    assert "assets/index.json" in text  # attested with the rest
    assert "assets/plan.json" in text  # the release plan packbuild.release --plan writes
