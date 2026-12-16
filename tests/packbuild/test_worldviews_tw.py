"""packbuild.worldviews: names in other languages (`languages`) and the TW view of decision 0051,
over test_worldviews' synthetic documents and, when a placewise-data checkout is beside this one,
the real dataset."""

from datasets_kit import needs_datasets
from test_worldviews import _real, check, docs, register

from packbuild.worldviews.tables import compile_tables


def test_names_in_other_languages_compile_tagged_english_first():
    d = docs()
    d["names"]["names"]["ne:1"]["languages"] = {"AA": {"zh-Hant": "乙山", "fr": "Colline de B"}}
    assert check(d, register()) == []
    tables = compile_tables(d)
    manifest, sections = tables.sections({"ne:1"})
    assert manifest["worldview_tags"] == ["en", "fr", "zh-Hant"]
    tags = [manifest["worldview_tags"][i] for i in sections["worldview/names/tag"]]
    # per feature and view, English first: a reader without tags takes the first as English
    assert tags == ["en", "en", "fr", "zh-Hant"]


@needs_datasets
def test_the_real_tw_view_is_de_facto_outside_taiwan():
    """0051 (revised 2026-12-16): under TW every place outside Taiwan answers de facto, except the
    ROC's practical contests (the Paracels, Spratlys and Diaoyutai), and China is the People's
    Republic of China."""
    docs_, _ = _real()
    kept = {"ne:1159320477", "ne:1159321165", "ne:1159320959", "ne:PGA"}
    for kind in ("areas", "units"):
        for key, e in docs_[kind][kind].items():
            tw = e.get("views", {}).get("TW")
            if tw is None or key in kept:
                continue
            assert tw["country"] == e["holder"], (key, tw)
    for key, e in docs_["subdivisions"]["subdivisions"].items():
        assert "TW" not in e.get("views", {}), key
    china = docs_["names"]["names"]["iso:CN"]
    assert china["views"] == {"TW": "People's Republic of China"}
    assert china["languages"]["TW"]["zh-Hant"] == "中華人民共和國"
