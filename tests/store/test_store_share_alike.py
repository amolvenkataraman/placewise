"""placewise.store.resolve.share_alike and the store's opt-in: share-alike (`-sa`, ODbL) packs are never
installed or planned unless data.share_alike is set (docs/share-alike.md). No network: releases
are file:// directories."""

from types import SimpleNamespace

import pytest
from store_kit import make_store

from placewise.store import StoreError
from placewise.store.resolve.share_alike import check_packs, is_share_alike, pack_is_share_alike, refusal


def test_a_pack_is_share_alike_by_its_name_or_its_manifest():
    assert is_share_alike("rus-sa") and is_share_alike("world-sa")
    assert not is_share_alike("rus") and not is_share_alike("usa-sales")
    assert is_share_alike("odd", {"share_alike": True})
    assert not is_share_alike("odd", {"share_alike": False}) and not is_share_alike("odd", None)
    assert pack_is_share_alike(SimpleNamespace(name="x", manifest={"share_alike": True}))


def test_the_refusal_names_the_setting():
    message = refusal("rus-sa")
    assert "rus-sa" in message and "data.share_alike = true" in message
    assert "PLACEWISE_DATA_SHARE_ALIKE" in message and "placewise data share-alike on" in message


def test_check_packs_refuses_a_share_alike_pack_only_without_the_opt_in():
    packs = [SimpleNamespace(name="world", manifest={}), SimpleNamespace(name="rus-sa", manifest={})]
    with pytest.raises(ValueError, match=r"data\.share_alike"):
        check_packs(packs, allowed=False)
    check_packs(packs, allowed=True)
    check_packs(packs[:1], allowed=False)


@pytest.fixture
def sa_release(release):
    release.add("world", "2026.11")
    release.add("rus", "2026.11")
    release.add("rus-sa", "2026.11", meta={"kind": "country", "covers": ["RU"]})
    release.add("world-sa", "2026.11", meta={"kind": "country", "covers": ["HK", "MO"], "share_alike": True})
    return release


def test_install_refuses_a_share_alike_pack_without_the_opt_in(data_dir, sa_release):
    with pytest.raises(StoreError, match=r"data\.share_alike"):
        make_store(data_dir, sa_release).install("rus-sa")
    assert make_store(data_dir, sa_release, share_alike=True).install("rus-sa").name == "rus-sa-2026.11"


def test_auto_mode_plans_share_alike_packs_only_with_the_opt_in(data_dir, sa_release):
    off = make_store(data_dir, sa_release, mode="auto")
    assert off.plan(countries={"RU", "HK"}) == ["rus"]
    on = make_store(data_dir, sa_release, mode="auto", share_alike=True)
    assert on.plan(countries={"RU", "HK"}) == ["rus", "rus-sa", "world-sa"]
    # the Geocoder's usable list names no -sa pack: with the opt-in they are usable anyway
    assert on.plan(countries={"RU"}, usable={"world", "rus"}) == ["rus", "rus-sa"]


def test_update_leaves_a_share_alike_pack_alone_once_opted_out(data_dir, sa_release):
    make_store(data_dir, sa_release, share_alike=True).install("rus-sa")
    sa_release.add("rus-sa", "2026.12", meta={"kind": "country", "covers": ["RU"]})
    assert make_store(data_dir, sa_release).update() == []
    with pytest.raises(StoreError, match=r"data\.share_alike"):
        make_store(data_dir, sa_release).update(["rus-sa"])
    changes = make_store(data_dir, sa_release, share_alike=True).update()
    assert changes == [("rus-sa", "2026.11", "2026.12")]
