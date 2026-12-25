"""packbuild.quality_previous: what the last release had and this one hasn't (`missing`, `fewer`)."""

from packbuild.quality_previous import check_against


def _keys(found):
    return [(f.check, f.key) for f in found]


def test_what_the_last_release_had():
    before = {
        "eur-parks": {"layers": {"parks": 100}},
        "can": {"layers": {"fsa": 1000}, "languages": {"fr": 100, "iu": 5}},
    }
    now = {"canada": {"layers": {"fsa": 900}, "languages": {"fr": 99}}}  # renamed: its layer is there
    found = check_against({"packs": now}, {"packs": before})
    assert _keys(found) == [("missing", "eur-parks"), ("fewer", "fsa"), ("missing", "names:iu")]
    assert check_against({"packs": before}, {"packs": before}) == []


def test_a_country_that_lost_its_layer():
    """Italy's districts all left, and other packs still have an admin2 layer."""
    south, north = {"layers": {"admin2": 100}, "covers": ["IT"]}, {"layers": {"admin2": 9900}}
    before = {"south": south, "north": {**north, "covers": ["GB", "NO"]}}
    found = check_against(
        {"packs": {"north": {"layers": {"admin2": 9850}, "covers": ["GB"]}}}, {"packs": before}
    )
    assert _keys(found) == [("missing", "admin2:IT"), ("missing", "admin2:NO")]
    assert found[0].text == "no pack has admin2 of Italy; south did"
    asia = {"layers": {"admin2": 2, "provinces": 1}, "covers": ["CN", "KZ"]}  # China's provinces
    now = {"asia": {"layers": {"admin2": 1, "provinces": 1}, "covers": ["CN"]}}
    assert ("missing", "admin2:KZ") in _keys(check_against({"packs": now}, {"packs": {"asia": asia}}))
    assert "provinces" not in str(check_against({"packs": now}, {"packs": {"asia": asia}}))
    world = {"packs": {"all": {"layers": {"admin2": 10000}, "covers": ["*"]}}}
    assert check_against(world, {"packs": before}) == []
