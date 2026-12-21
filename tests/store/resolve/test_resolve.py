"""The pack resolver (placewise.store.resolve, docs/pack-planning.md): preferences in, the ordered
pack set out."""

import pytest
from resolve_kit import VERSION, index, pack

from placewise.store.resolve import MixedVersionError, Preferences, ResolveError, resolve


def names(resolution):
    return [c.name for c in resolution.packs]


def test_hong_kong_with_simplified_chinese_names():
    r = resolve(index(), Preferences.make(languages=["local", "zh-Hans"], regions=["HK"]))
    assert names(r) == ["world", "hkg", "hkg-names-zh-hans", "world-names-zh-hans-eastern-asia"]
    reasons = {c.name: c.reasons for c in r.packs}
    assert reasons["hkg"] == ("country: covers HK", "required by hkg-names-zh-hans")
    assert reasons["hkg-names-zh-hans"] == ("names zh-Hans for HK",)
    assert r.optional == () and r.gaps == ()


def test_the_india_view_with_tamil_for_tamil_nadu():
    prefs = Preferences.make(languages=["local", "ta"], regions=["IN-TN"], worldviews=["IN"])
    r = resolve(index(), prefs)
    assert names(r) == ["world", "ind", "world-view-in", "world-names-ta", "ind-names-ta"]
    assert dict((c.name, c.reasons) for c in r.packs)["world-view-in"] == ("worldview IN for IN-TN",)


def test_world_admin_alone_for_a_phone():
    r = resolve(index(), Preferences.make(kinds=["admin"]))
    assert names(r) == ["world-admin"]
    assert r.download_bytes == 4_500 and r.installed_bytes == 9_000
    assert r.optional == () and r.gaps == ()


def test_local_names_need_no_names_pack():
    r = resolve(index(), Preferences.make(languages=["local"], regions=["HK"]))
    assert names(r) == ["world", "hkg"]


def test_requires_are_followed_and_come_first():
    r = resolve(index(), Preferences.make(regions=["US"], kinds=["postal"]))
    assert names(r) == ["usa", "usa-zip"]
    assert r.packs[0].reasons == ("required by usa-zip",)


def test_fallbacks_are_listed_as_optional():
    r = resolve(index(), Preferences.make(regions=["HK"], kinds=["country"]))
    assert names(r) == ["hkg"]
    assert [(c.name, c.reasons) for c in r.optional] == [("world", ("fallback of hkg",))]


def test_a_region_no_pack_of_a_kind_covers_is_a_gap_answered_by_the_world():
    r = resolve(index(), Preferences.make(regions=["FR"]))
    assert names(r) == ["world"]
    assert [(g.what, g.value, g.region) for g in r.gaps] == [("kind", "country", "FR")]
    assert "answers come from world" in r.gaps[0].note


def test_a_language_or_view_nobody_has_is_a_gap():
    r = resolve(index(), Preferences.make(languages=["eo"], regions=["HK"], worldviews=["de_facto", "XX"]))
    assert {(g.what, g.value) for g in r.gaps} == {("language", "eo"), ("worldview", "XX")}


def test_names_packs_never_pull_in_their_location_pack():
    r = resolve(index(), Preferences.make(languages=["ta"], regions=["IN"], kinds=["base"]))
    assert names(r) == ["world", "world-names-ta"]
    assert [(g.what, g.note) for g in r.gaps] == [("names", "ind-names-ta needs ind, not chosen")]


def test_language_tags_match_more_and_less_specific_forms():
    zh = resolve(index(), Preferences.make(languages=["zh"], regions=["CN"]))
    assert "world-names-zh-hans-eastern-asia" in names(zh)
    pt = resolve(index(), Preferences.make(languages=["pt-BR"]))
    assert names(pt) == ["world", "world-names-pt"]


def test_operator_overrides_need_their_names_where_they_apply():
    prefs = Preferences.make(regions=["IN"], region_languages={"IN-TN": ["ta", "en"], "JP": ["ja"]})
    assert names(resolve(index(), prefs)) == ["world", "ind", "world-names-ta", "ind-names-ta"]


def test_a_bbox_selects_the_packs_it_overlaps():
    chennai = (12.8, 80.0, 13.3, 80.4)
    r = resolve(index(), Preferences.make(languages=["ta"], regions=[chennai]))
    assert names(r) == ["world", "ind", "world-names-ta", "ind-names-ta"]


def test_a_bbox_across_the_antimeridian():
    fiji = (-19, 177, -16, -179)
    assert names(resolve(index(), Preferences.make(regions=[fiji]))) == ["world", "melanesia"]


def test_a_bbox_needs_every_regional_pack_to_have_one():
    doc = index()
    del doc["packs"]["usa"]["bbox"]
    with pytest.raises(ResolveError, match="'usa' has no bbox"):
        resolve(doc, Preferences.make(regions=[(0, 0, 1, 1)]))


def test_installed_packs_are_kept_replaced_or_reported_stale():
    installed = {"world": VERSION, "hkg": "2026.11.1", "chn": "2026.11.1"}
    r = resolve(index(), Preferences.make(regions=["HK"]), installed)
    assert [(c.name, c.action) for c in r.packs] == [("world", "keep"), ("hkg", "replace")]
    assert r.download_bytes == 800
    assert r.stale == (("chn", "2026.11.1"),)


def test_a_mixed_version_set_is_refused_when_nothing_may_be_replaced():
    with pytest.raises(MixedVersionError, match="hkg"):
        resolve(
            index(),
            Preferences.make(regions=["HK"]),
            {"world": VERSION, "hkg": "2026.11.1"},
            allow_replace=False,
        )
    with pytest.raises(MixedVersionError, match="chn"):
        resolve(index(), Preferences.make(regions=["HK"]), {"chn": "2026.11.1"}, allow_replace=False)
    same = resolve(
        index(), Preferences.make(regions=["HK"]), {"world": VERSION, "hkg": VERSION}, allow_replace=False
    )
    assert {c.action for c in same.packs} == {"keep"}


def test_an_index_lists_packs_of_earlier_releases_never_later_ones():
    earlier = index(odd={**pack("country", ["FR"], 1), "version": "2026.11.1"})
    r = resolve(earlier, Preferences.make(regions=["FR"]), {"odd": "2026.11.1"}, allow_replace=False)
    assert [(c.name, c.action) for c in r.packs if c.name == "odd"] == [("odd", "keep")]
    later = index(odd={**pack("country", ["FR"], 1), "version": "2027.02"})
    with pytest.raises(ResolveError, match=r"'odd' at 2027\.02"):
        resolve(later)


@pytest.mark.parametrize(
    ("doc", "message"),
    [
        ({"schema": 2, "packs": {}}, "schema must be 3"),
        (index(bad=pack("country", ["FR"], 1, requires=["nowhere"])), "lacks: nowhere"),
        (index(bad={**pack("country", ["FR"], 1), "size_bytes": -1}), "size_bytes"),
    ],
)
def test_a_broken_index_is_refused(doc, message):
    with pytest.raises(ResolveError, match=message):
        resolve(doc)


def test_a_requires_cycle_is_refused():
    doc = index(a=pack("postal", ["FR"], 1, requires=["b"]), b=pack("postal", ["FR"], 1, requires=["a"]))
    with pytest.raises(ResolveError, match="cycle"):
        resolve(doc, Preferences.make(regions=["FR"], kinds=["postal"]))


def test_the_same_wishes_in_any_order_resolve_the_same():
    chennai = (12.8, 80.0, 13.3, 80.4)
    a = Preferences.make(
        languages=["ta", "zh-Hans"], regions=["IN", "HK", chennai], worldviews=["IN", "de_facto"]
    )
    b = Preferences.make(
        languages=["ta", "zh-Hans", "ta"],
        regions=[(12.8, 80, 13.3, 80.4), "hk", "IN"],
        worldviews=["de_facto", "IN"],
    )
    assert a == b
    assert resolve(index(), a) == resolve(index(), b)
    # language order is the caller's preference for naming; the packs don't depend on it
    c = Preferences.make(languages=["zh-Hans", "ta"], regions=["IN", "HK", chennai], worldviews=["IN"])
    assert resolve(index(), c).packs == resolve(index(), a).packs


def test_the_whole_world_takes_every_pack_of_the_kinds_asked_for():
    r = resolve(index(), Preferences.make(regions=["*"], kinds=["country", "postal"]))
    assert names(r) == ["chn", "hkg", "ind", "melanesia", "usa", "usa-zip"]
    assert [c.name for c in r.optional] == ["world"]


def test_share_alike_packs_are_chosen_only_with_the_opt_in():
    doc = index(
        **{
            "rus-sa": pack("country", ["RU"], 17_000, [41, 19, 82, -169]),
            "world-sa": {**pack("country", ["HK", "MO"], 3_000, [22, 113, 23, 115]), "share_alike": True},
        }
    )
    prefs = {"regions": ["RU", "HK"]}
    assert names(resolve(doc, Preferences.make(**prefs))) == ["world", "hkg"]
    assert names(resolve(doc, Preferences.make(**prefs, share_alike=True))) == [
        "world",
        "hkg",
        "rus-sa",
        "world-sa",
    ]
