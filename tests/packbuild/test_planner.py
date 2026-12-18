"""The pack planner on synthetic measurements (packbuild/planner, docs/pack-planning.md)."""

import random

import pytest

from packbuild.planner import BudgetError, PlanError, Policy, Thresholds, Unit, plan
from packbuild.planner.place import Item, bins
from packbuild.planner.report import summary, to_dict
from packbuild.planner.units import ATTESTATIONS, EXTRA_ASSETS, parse, policy_from_dict

# small numbers keep the arithmetic visible: own 1,000 bytes, pools of at most 5,000
SMALL = Thresholds(own=1_000, pool=5_000)
POLICY = Policy(
    budget=800, location=SMALL, names=Thresholds(own=100, pool=1_000), extra_assets=("index-v3.json",)
)


def loc(uid, region, size, kind="country", family="", **kw):
    kw.setdefault("fallback", ("world",) if kind == "country" and uid != "world" else ())
    return Unit(id=uid, kind=kind, region=region, bytes=size, installed_bytes=2 * size, family=family, **kw)


def names(target, lang, region, size, **kw):
    uid = f"names/{target}/{lang}/{region}"
    return Unit(
        id=uid,
        kind="names",
        region=region,
        bytes=size,
        installed_bytes=2 * size,
        language=lang,
        target=target,
        layers=("cities",),
        features=size // 10,
        **kw,
    )


WORLD = loc("world", "*", 20_000, kind="base")


def packs(result):
    return {p.name: p for p in result.packs}


def test_big_countries_get_their_own_pack_and_small_ones_pool_in_their_subregion():
    units = [
        WORLD,
        loc("usa", "US", 30_000),
        loc("can", "CA", 20_000),
        loc("bel", "BE", 400),
        loc("nld", "NL", 500),
        loc("lux", "LU", 200),
    ]
    got = packs(plan("2027.01", units, POLICY))
    assert set(got) == {"world", "usa", "can", "western-europe"}
    assert got["western-europe"].covers == ("BE", "LU", "NL")
    assert got["western-europe"].bytes == 1_100
    assert got["usa"].fallback == ("world",) and got["usa"].requires == ()


def test_a_pool_too_small_for_its_subregion_moves_up_the_tree():
    units = [WORLD, loc("lux", "LU", 300), loc("aut", "AT", 300), loc("pol", "PL", 500)]
    got = packs(plan("2027.01", units, POLICY))
    # western Europe (LU, AT) has 600 < 1,000; with eastern Europe's PL it reaches 1,100 in Europe
    assert got["europe"].covers == ("AT", "LU", "PL")


def test_what_never_reaches_the_threshold_pools_at_the_root_named_after_its_kind():
    units = [WORLD, loc("lux", "LU", 100), loc("jam", "JM", 100)]
    got = packs(plan("2027.01", units, POLICY))
    assert got["world-country"].covers == ("JM", "LU")


def test_pools_are_packed_into_bins_no_bigger_than_the_pool_size():
    units = [WORLD] + [
        loc(f"c{i}", c, 900) for i, c in enumerate(("AT", "BE", "CH", "DE", "FR", "LI", "LU", "MC", "NL"))
    ]
    got = packs(plan("2027.01", units, POLICY))
    pools = sorted(n for n in got if n.startswith("western-europe"))
    assert pools == ["western-europe-1", "western-europe-2"]
    assert all(got[n].bytes <= SMALL.pool for n in pools)
    assert sum(got[n].bytes for n in pools) == 9 * 900


def test_bins_are_first_fit_decreasing():
    items = [Item("*", b, k, ()) for k, b in (("a", 3), ("b", 3), ("c", 2), ("d", 2))]
    assert [[i.key for i in b] for b in bins(items, 5)] == [["a", "c"], ["b", "d"]]


def test_families_are_planned_apart_and_named_with_their_suffix():
    units = [
        WORLD,
        loc("usa", "US", 30_000),
        loc("usa-zip", "US", 3_000, kind="postal", family="zip", requires=("usa",)),
        loc("parks/DE", "DE", 400, kind="parks", family="parks"),
        loc("parks/FR", "FR", 700, kind="parks", family="parks"),
    ]
    got = packs(plan("2027.01", units, POLICY))
    assert set(got) == {"world", "usa", "usa-zip", "western-europe-parks"}
    assert got["usa-zip"].requires == ("usa",)


def test_share_alike_units_never_share_a_pack_with_others():
    units = [
        WORLD,
        loc("a", "DE", 600),
        loc("b", "FR", 600, share_alike=True),
        loc("c", "NL", 600, share_alike=True),
    ]
    got = packs(plan("2027.01", units, POLICY))
    assert got["western-europe-sa"].share_alike and got["western-europe-sa"].covers == ("FR", "NL")
    assert got["deu"].covers == ("DE",)  # alone at the root: its scope is DE


def test_names_packs_require_the_one_location_pack_they_name():
    units = [
        WORLD,
        loc("hkg", "HK", 1_500),
        names("world", "zh-Hans", "HK", 200),
        names("hkg", "zh-Hans", "HK", 300),
    ]
    got = packs(plan("2027.01", units, POLICY))
    # named for where it is narrower than its target: world covers the world, this only HK
    assert got["world-names-zh-hans-hkg"].requires == ("world",)
    assert got["world-names-zh-hans-hkg"].targets == (("cities", "world"),)
    assert got["hkg-names-zh-hans"].requires == ("hkg",)
    assert got["hkg-names-zh-hans"].languages == (("zh-Hans", 30),)


def test_a_language_no_bigger_than_one_pool_stays_whole():
    units = [WORLD] + [names("world", "de", c, 300) for c in ("DE", "AT", "US")]
    assert [p.name for p in plan("2027.01", units, POLICY).packs if p.cls == "names"] == ["world-names-de"]


def test_a_big_language_splits_along_the_tree_and_says_where():
    countries = ("DE", "AT", "CH", "FR", "BE", "JP", "KR", "CN")
    units = [WORLD] + [names("world", "en", c, 100) for c in countries]
    policy = Policy(names=Thresholds(own=200, pool=500))  # 800 bytes of en: more than one pool
    got = [p for p in plan("2027.01", units, policy).packs if p.cls == "names"]
    assert {p.name: p.covers for p in got} == {
        "world-names-en-western-europe": ("AT", "BE", "CH", "DE", "FR"),
        "world-names-en-eastern-asia": ("CN", "JP", "KR"),
    }


def test_thin_languages_are_pooled_together_where_they_are_spoken():
    units = [
        WORLD,
        names("world", "sm", "WS", 40),
        names("world", "to", "TO", 40),
        names("world", "fj", "FJ", 30),
        names("world", "ty", "PF", 40),
        names("world", "de", "DE", 500),
    ]
    got = packs(plan("2027.01", units, POLICY))
    # sm, to, ty: Polynesia's 120 bytes reach the 100-byte threshold; fj alone (Melanesia) does not
    assert got["world-names-misc-polynesia"].languages == (("sm", 4), ("to", 4), ("ty", 4))
    assert got["world-names-fj-fji"].covers == ("FJ",)
    assert got["world-names-de-deu"].covers == ("DE",)


def test_names_of_a_pooled_location_pack_target_the_pool():
    units = [
        WORLD,
        loc("jam", "JM", 300),
        loc("brb", "BB", 300),
        loc("cub", "CU", 500),
        names("jam", "es", "JM", 150),
    ]
    got = packs(plan("2027.01", units, POLICY))
    assert got["caribbean-names-es-jam"].requires == ("caribbean",)


def test_order_puts_dependencies_first():
    units = [
        WORLD,
        loc("usa", "US", 30_000),
        loc("usa-zip", "US", 3_000, kind="postal", family="zip", requires=("usa",)),
        loc("towns", "*", 3_000, kind="towns", family="towns", requires=("world",)),
        names("usa", "es", "US", 500),
    ]
    order = [p.name for p in plan("2027.01", units, POLICY).packs]
    assert order.index("usa") < order.index("usa-zip") and order.index("world") < order.index("world-towns")
    assert order[-1] == "usa-names-es"


def test_a_cycle_in_requires_is_refused():
    units = [
        loc("a", "US", 3_000, kind="postal", family="a", requires=("b",)),
        loc("b", "CA", 3_000, kind="postal", family="b", requires=("a",)),
    ]
    with pytest.raises(PlanError, match="cycle"):
        plan("2027.01", units, POLICY)


def test_over_budget_fails_and_says_how_much_scaling_would_fit():
    units = [WORLD] + [loc(f"c{c}", c, 1_000) for c in ("DE", "FR", "IT", "ES", "PL", "JP")]
    policy = Policy(budget=5, location=SMALL, extra_assets=("index-v3.json", "SHA256SUMS"))
    with pytest.raises(
        BudgetError, match=r"9 release assets over the budget of 5 .*scaling every threshold 4x would give 5"
    ):
        plan("2027.01", units, policy)
    assert plan("2027.01", units, policy, check_budget=False).assets == 9


def test_no_schema_2_archives_count_against_the_budget():
    # index.json is frozen at 2026.11.1: a release publishes no schema-2 archive, and plans none;
    # it does carry the frozen index.json pointer (packbuild.frozen), one asset like index-v3.json
    assert {"index.json", "index-v3.json"} <= set(EXTRA_ASSETS)
    assert not any(a.endswith(".tar.xz") for a in EXTRA_ASSETS)
    assert plan("2027.01", [WORLD], Policy(budget=3, extra_assets=("a",) * 2)).assets == 3
    with pytest.raises(PlanError, match="schema-2 archives"):
        policy_from_dict({"legacy_assets": 14})
    assert policy_from_dict({"legacy_assets": 0}) == Policy()


def test_a_unit_over_githubs_asset_limit_is_refused():
    with pytest.raises(PlanError, match="per-asset limit"):
        small = Thresholds(1_000, 2_000)
        plan(
            "2027.01",
            [loc("big", "US", 3_000, fallback=())],
            Policy(location=small, names=small, worldview=small, max_asset_bytes=2_500),
        )


def test_the_plan_does_not_depend_on_input_order():
    units = [WORLD, loc("usa", "US", 30_000)] + [
        loc(f"c{c}", c, 300 + i) for i, c in enumerate(("LU", "AT", "BE", "JM", "BB"))
    ]
    units += [names("world", lang, c, 60) for lang in ("sm", "de", "fr") for c in ("DE", "WS", "US")]
    shuffled = units[:]
    random.Random(7).shuffle(shuffled)
    assert to_dict(plan("2027.01", units, POLICY)) == to_dict(plan("2027.01", shuffled, POLICY))


@pytest.mark.parametrize(
    ("unit", "message"),
    [
        ({"id": "x", "kind": "country", "region": "Deutschland", "bytes": 1, "installed_bytes": 1}, "region"),
        ({"id": "x", "kind": "nation", "region": "DE", "bytes": 1, "installed_bytes": 1}, "kind"),
        (
            {"id": "x", "kind": "names", "region": "DE", "bytes": 1, "installed_bytes": 1, "target": "world"},
            "language",
        ),
        ({"id": "x", "kind": "parks", "region": "DE", "bytes": 1, "installed_bytes": 1}, "family"),
        ({"id": "x", "kind": "country", "region": "DE", "bytes": -1, "installed_bytes": 1}, "bytes"),
        (
            {"id": "x", "kind": "country", "region": "DE", "bytes": 1, "installed_bytes": 1, "colour": 1},
            "unknown key",
        ),
    ],
)
def test_measurements_are_validated(unit, message):
    with pytest.raises(PlanError, match=message):
        parse({"schema": 1, "version": "2027.01", "units": [unit]})


def test_references_must_name_known_location_units():
    with pytest.raises(PlanError, match="unknown unit"):
        plan("2027.01", [WORLD, names("nowhere", "de", "DE", 10)], POLICY)
    with pytest.raises(PlanError, match="not a location unit"):
        plan(
            "2027.01",
            [WORLD, names("world", "de", "DE", 10), names("names/world/de/DE", "fr", "DE", 10)],
            POLICY,
        )


def test_the_report_counts_assets_and_lists_every_pack():
    result = plan("2027.01", [WORLD, loc("usa", "US", 30_000)], POLICY)
    doc = to_dict(result)
    assert doc["assets"] == {
        "count": 3,
        "budget": 800,
        "packs": 2,
        "other": ["index-v3.json"],
        "attestations": ATTESTATIONS,
    }
    assert doc["packs"]["usa"]["fallback"] == ["world"] and doc["packs"]["usa"]["units"] == ["usa"]
    assert "**3 release assets** of a budget of 800" in summary(result)
