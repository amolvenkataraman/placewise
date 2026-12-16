"""packbuild.worldviews.ne_names: the dataset's `ne_name` labels against Natural Earth's own name
fields, on the synthetic documents of test_worldviews (and the real dataset with the raw archive)."""

import pytest
from datasets_kit import needs_datasets
from test_worldviews import _real, docs, register

from packbuild.worldviews import check


def _ne(**unit_changes):
    from packbuild.worldviews.ne_names import NaturalEarth

    unit = {"NAME": "Xc", "NAME_LONG": "Xc Republic", "ADMIN": "Xc", "NAME_EN": "Xc"}
    unit.update(unit_changes)
    return NaturalEarth(units={"iso:XC": unit}, areas={"ne:1": {"BRK_NAME": "\ufeffContested Hill"}})


def test_ne_names_that_match_a_name_field_pass():
    assert check(docs(), register(), ne=_ne()) == []
    d = docs()
    d["units"]["units"]["iso:XC"]["ne_name"] = "xc republic"  # case and spacing aside
    assert check(d, register(), ne=_ne()) == []


def test_a_name_en_naming_another_place_fails():
    """units.json's ne:PGA said "Wake Island", Natural Earth's NAME_EN for the Spratly Islands."""
    d = docs()
    d["units"]["units"]["iso:XC"]["ne_name"] = "Wake Island"
    ne = _ne(NAME="Spratly Is.", NAME_LONG="Spratly Islands", ADMIN="Spratly Islands", NAME_EN="Wake Island")
    problems = check(d, register(), ne=ne)
    assert problems == [
        "units.json iso:XC: ne_name 'Wake Island' is not Natural Earth's (NAME 'Spratly Is.', "
        "NAME_LONG 'Spratly Islands', ADMIN 'Spratly Islands', NAME_EN 'Wake Island')"
    ]
    d["units"]["units"]["iso:XC"]["ne_name"] = "Spratly Islands"
    assert check(d, register(), ne=ne) == []


def test_a_name_en_sharing_a_word_with_the_row_passes():
    d = docs()
    d["units"]["units"]["iso:XC"]["ne_name"] = "Scarborough Shoal"
    reef = "Scarborough Reef"
    ne = _ne(NAME=reef, NAME_LONG=reef, ADMIN=reef, NAME_EN="Scarborough Shoal")
    assert check(d, register(), ne=ne) == []


def test_area_labels_are_the_brk_name_with_the_builds_corrections():
    from packbuild.worldviews.ne_names import NaturalEarth

    d = docs()
    assert check(d, register(), ne=_ne()) == []  # the byte-order mark aside
    d["areas"]["areas"]["ne:1"]["ne_name"] = "Shaksgam Valley"
    ne = NaturalEarth(units=_ne().units, areas={"ne:1": {"BRK_NAME": "Shaksam Valley"}})
    assert check(d, register(), ne=ne) == []  # AREA_NAMES corrects Natural Earth's typo
    d["areas"]["areas"]["ne:1"]["ne_name"] = "Siachen Glacier"
    assert any("ne:1: ne_name 'Siachen Glacier'" in p for p in check(d, register(), ne=ne))


def test_an_id_natural_earth_lacks_fails():
    from packbuild.worldviews.ne_names import NaturalEarth

    problems = check(docs(), register(), ne=NaturalEarth(units={}, areas={}))
    assert any("iso:XC: no unit of Natural Earth's countries file" in p for p in problems)
    assert any("ne:1: no area of Natural Earth's disputed areas" in p for p in problems)


@needs_datasets
def test_the_real_dataset_labels_are_natural_earths():
    from packbuild.worldviews.ne_names import NaturalEarth

    docs_, reg = _real()
    ne = NaturalEarth.from_archive()
    if ne is None:
        pytest.skip("no Natural Earth files in the raw archive ($PACKBUILD_ARCHIVE)")
    assert check(docs_, reg, ne=ne) == []
    assert docs_["units"]["units"]["ne:PGA"]["ne_name"] == "Spratly Islands"
