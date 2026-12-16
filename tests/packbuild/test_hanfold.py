"""The Han fold table's generator (packbuild.hanfold) on a few rules of CLDR's transform's shape."""

from packbuild import hanfold

XML = """
$SCDigit = [零一二三] ;
于飞↔于飛;
台↔台;
台←颱;
台←臺;
湾↔灣;
丰}[度情]→丰;
仑↔侖;
仑←崙;
干←乾;
乾←亁;
"""


def test_single_character_rules_fold_traditional_to_simplified():
    fold = hanfold.pairs(XML)
    assert fold["臺"] == "台" and fold["颱"] == "台" and fold["灣"] == "湾"
    assert fold["侖"] == "仑" and fold["崙"] == "仑"
    assert "台" not in fold and "于飛" not in fold and "丰" not in fold


def test_chains_reach_a_fixed_point():
    fold = hanfold.pairs(XML)
    assert fold["亁"] == "干" and fold["乾"] == "干"
    assert all(s not in fold for s in fold.values())


def test_render_has_provenance_and_sorted_pairs():
    text = hanfold.render({"灣": "湾", "臺": "台"}, "ab" * 32)
    assert "Unicode-3.0" in text and "ab" * 32 in text
    assert text.index("'灣'") < text.index("'臺'")
    assert "[(char, char); 2]" in text
