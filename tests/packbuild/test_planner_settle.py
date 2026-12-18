"""Names pools settle: the planner bins thin languages in key order and keeps the previous plan's
pools while they still fit (packbuild/planner/place.py bins; docs/pack-planning.md)."""

from test_planner import POLICY, WORLD, names

from packbuild.planner import plan
from packbuild.planner.place import KEEP_OVER, SLACK, Item, bins

LANGS = ("aa", "bb", "cc", "dd", "ee", "ff", "gg")


def _thin(sizes):
    """Thin world languages, each spoken in one root-level region (so they pool at the root)."""
    return [WORLD] + [names("world", lang, "AQ", size) for lang, size in zip(LANGS, sizes, strict=True)]


def _misc(result):
    return {p.name: tuple(lang for lang, _ in p.languages) for p in result.packs if p.cls == "names"}


def test_key_ordered_bins_hold_consecutive_keys_filled_short_of_the_brim():
    items = [Item("*", b, k, ()) for k, b in (("a", 4), ("b", 4), ("c", 2), ("d", 3))]
    keys = lambda got: [[i.key for i in b] for b in got]  # noqa: E731
    # 4+4+2 would fill the bin to the brim; short of it, two bins all the same
    assert keys(bins(items, 10, in_key_order=True)) == [["a", "b"], ["c", "d"]]
    assert SLACK > 0
    # but never a bin more for the slack: 4+4+2 and 4+4+2 fit two bins only to the brim
    more = [*items[:3], Item("*", 4, "e", ()), Item("*", 4, "f", ()), Item("*", 2, "g", ())]
    assert keys(bins([i for i in more if i.key != "d"], 10, in_key_order=True)) == [
        ["a", "b", "c"], ["e", "f", "g"]
    ]  # fmt: skip


def test_a_size_that_moves_a_little_keeps_the_previous_pools():
    # pool 1,000 bytes: 98 + 98 ... languages in two -misc pools; then every size wobbles a little,
    # as names units measured against the last plan do, and the pools stay as they were
    first = plan("2027.01", _thin([97, 97, 97, 97, 97, 97, 97]), POLICY)
    misc = {n: p for n, p in _misc(first).items() if "misc" in n}
    assert sum(len(v) for v in misc.values()) == 7
    wobble = [97, 99, 96, 98, 97, 96, 99]
    previous = {p.name: p.units for p in first.packs}
    again = plan("2027.01", _thin(wobble), POLICY, previous=previous)
    assert _misc(again) == _misc(first)
    assert (
        plan("2027.01", _thin(wobble), POLICY, previous={p.name: p.units for p in again.packs}).packs
        == again.packs
    )


def test_previous_pools_that_no_longer_fit_are_binned_afresh():
    first = plan("2027.01", _thin([97] * 7), POLICY)
    previous = {p.name: p.units for p in first.packs}
    grown = plan("2027.01", _thin([300] * 7), POLICY, previous=previous)
    assert all(sum(s for _, s in p.languages) <= 1_000 for p in grown.packs if p.cls == "names")
    assert _misc(grown) == _misc(plan("2027.01", _thin([300] * 7), POLICY))


def test_keeping_the_previous_pools_never_costs_an_extra_pack():
    first = plan("2027.01", _thin([97] * 7), POLICY)
    previous = {p.name: p.units for p in first.packs}
    shrunk = plan("2027.01", _thin([40] * 7), POLICY, previous=previous)
    assert shrunk.assets == plan("2027.01", _thin([40] * 7), POLICY).assets


def test_a_language_the_last_plan_split_stays_split():
    # 1,200 bytes of de over a 1,000-byte pool: split in two; measured split it comes to 900 (the
    # parts compress better), which would fit whole, but measured whole it is 1,200 again
    big = [WORLD] + [names("world", "de", c, 300) for c in ("DE", "AT", "FR", "BE")]
    first = plan("2027.01", big, POLICY)
    split = sorted(p.name for p in first.packs if p.cls == "names")
    assert len(split) > 1
    smaller = [WORLD] + [names("world", "de", c, 225) for c in ("DE", "AT", "FR", "BE")]
    previous = {p.name: p.units for p in first.packs}
    again = plan("2027.01", smaller, POLICY, previous=previous)
    assert sorted(p.name for p in again.packs if p.cls == "names") == split
    # without the previous plan the same sizes make one pack
    assert len([p for p in plan("2027.01", smaller, POLICY).packs if p.cls == "names"]) == 1


def test_a_previous_bin_is_kept_a_little_over_its_capacity():
    items = [Item("*", b, k, ()) for k, b in (("a", 5), ("b", 5), ("c", 5), ("d", 4))]
    previous = {"a": "p1", "b": "p1", "c": "p2", "d": "p2"}
    keys = lambda got: [[i.key for i in b] for b in got]  # noqa: E731
    # a+b measure 10 against a capacity of 10, c+d 9: both kept as they were
    assert keys(bins(items, 10, in_key_order=True, previous=previous)) == [["a", "b"], ["c", "d"]]
    grown = [Item("*", b, k, ()) for k, b in (("a", 5), ("b", 5.9), ("c", 5), ("d", 4))]
    assert 10.9 <= 10 * (1 + KEEP_OVER)
    assert keys(bins(grown, 10, in_key_order=True, previous=previous)) == [["a", "b"], ["c", "d"]]
    # past the band the bin is binned afresh
    burst = [Item("*", b, k, ()) for k, b in (("a", 5), ("b", 7), ("c", 5), ("d", 4))]
    assert keys(bins(burst, 10, in_key_order=True, previous=previous)) != [["a", "b"], ["c", "d"]]
