"""The licence gate (placewise#28): licences are classified by family; public-domain and
attribution licences pass once analysed, share-alike ones only into -sa packs, and non-commercial,
no-derivatives, restricted and unlicensed data never; each accepted licence points to its analysis
in placewise-data, which packbuild.research checks."""

import json

import pytest

from packbuild import datasets, freshness, research
from placewise import attribution
from placewise.constants import licences
from placewise.model import Source

DATA_REPO = datasets.root().parent  # ../placewise-data, or $PACKBUILD_DATASETS/..


def _source(licence, sid="demo", **extra):
    return Source(id=sid, name="Demo", url="https://example.org", licence=licence, credit="Demo", **extra)


def test_every_listed_licence_has_a_family_and_an_analysis_path():
    for lic in licences.LICENCES.values():
        assert lic.family in licences.FAMILIES
        assert lic.analysis == f"research/licences/{lic.id}.md"
    assert licences.KNOWN == {i for i, lic in licences.LICENCES.items() if lic.accepted}
    assert licences.SHARE_ALIKE == {"ODbL-1.0", "CC-BY-SA-4.0"}
    # the first analyses placewise#28 asked for
    first = {"OGL-UK-3.0", "OGDL-Taiwan-1.0", "OGL-Canada-2.0", "etalab-2.0", "DL-DE-BY-2.0", "CC-BY-3.0-IGO"}
    assert first | {"LicenseRef-CC-BY-2.5-IN"} <= licences.KNOWN


def test_the_korean_and_mexican_licences_pass_and_salb_ibge_and_ign_argentina_do_not():
    # placewise-data research/licences/, 2026-12-15: KOGL Type 1 and INEGI's terms are attribution
    # only; SALB is non-commercial, IGN Argentina's terms restrict commercial use, IBGE states none
    assert {"LicenseRef-KOGL-Type-1", "LicenseRef-INEGI-Terminos-de-Libre-Uso"} <= licences.KNOWN
    for refused in (
        "LicenseRef-UN-SALB-Terms-of-Use",
        "LicenseRef-IBGE-Terms",
        "LicenseRef-IGN-Argentina-Terminos",
    ):
        assert refused not in licences.LICENCES
        with pytest.raises(ValueError, match="no accepted analysis"):
            _source(refused)


def test_attribution_only_licences_pass_once_analysed():
    assert _source("LicenseRef-CC-BY-2.5-IN").licence == "LicenseRef-CC-BY-2.5-IN"  # refused before #28
    assert not _source("CC-BY-4.0").share_alike


def test_an_unanalysed_licence_is_refused_naming_the_missing_analysis():
    with pytest.raises(
        ValueError, match=r"no accepted analysis: add research/licences/LicenseRef-Made-Up\.md"
    ):
        _source("LicenseRef-Made-Up")


@pytest.mark.parametrize("licence", ["CC-BY-NC-4.0", "CC-BY-NC-SA-4.0", "CC-BY-ND-4.0", "CC-BY-NC-ND-4.0"])
def test_nc_and_nd_licences_are_refused_by_family(licence):
    with pytest.raises(ValueError, match="never pass the gate"):
        _source(licence)


def test_a_refused_family_is_refused_even_with_an_analysis(monkeypatch):
    nc = licences.Licence("LicenseRef-Some-NC", licences.NON_COMMERCIAL, "Some NC", "https://example.org")
    monkeypatch.setitem(licences.LICENCES, nc.id, nc)
    with pytest.raises(ValueError, match="non-commercial licences never pass"):
        _source(nc.id)
    for family in (licences.NO_DERIVATIVES, licences.RESTRICTED, licences.NONE):
        lic = licences.Licence(f"LicenseRef-{family}", family, family, None)
        monkeypatch.setitem(licences.LICENCES, lic.id, lic)
        with pytest.raises(ValueError, match="refused"):
            _source(lic.id)


def test_share_alike_is_accepted_but_marked_for_sa_packs_only():
    assert _source("CC-BY-SA-4.0").share_alike
    assert _source("ODbL-1.0", derived_database="https://example.org/db").share_alike
    assert licences.family_of("CC-BY-SA-3.0") == licences.SHARE_ALIKE_FAMILY  # inferred, still unanalysed
    with pytest.raises(ValueError, match="no accepted analysis"):
        _source("CC-BY-SA-3.0")


def test_attribution_lists_each_licence_once_with_its_notice_and_analysis():
    text = attribution.render_markdown()
    assert text.count("(`Unicode-3.0`): attribution; analysis:") == 1
    assert "COPYRIGHT AND PERMISSION NOTICE" in text  # Unicode License v3's notice travels with the data
    assert "research/licences/CC-BY-4.0.md" in text
    assert "- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons" in text
    subset = attribution.render_markdown(only=["naturalearth"])
    assert "Unicode" not in subset and "LicenseRef-public-domain.md" in subset


# --- credit lines: each source's credit carries what its licence's notice requires ---

# notices one source's terms add to its licence's (placewise-data research/sources/<id>.md, Terms)
SOURCE_NOTICES = {
    # the postal readme's line for the UK codes (export/zip/readme.txt)
    "geonames": ("Contains Royal Mail data Royal Mail copyright and database right 2022",),
    # the reference guide's and table 98-10-0019-01's Canada Post notice
    "statcan-fsa-2021": (
        "This data includes information copied with permission from Canada Post Corporation.",
        "Postal code is an official mark of Canada Post",
    ),
    "statcan-population-2021": (
        "This data includes information copied with permission from Canada Post Corporation.",
        "Postal code is an official mark of Canada Post Corporation.",
    ),
    "ghsl": ("© European Union, 1995-",),  # the copyright notice CC BY 4.0 says to keep
    "abs-asgs": ("© Commonwealth of Australia",),
    "gdw": ("This product incorporates data from the GDW database © Global Dam Watch",),
    "ons-lad": (
        "Source: Office for National Statistics licensed under the Open Government Licence",
        "Contains OS data © Crown copyright and database right",
    ),
    "mlit-ksj-n03": ("を加工して作成",),
    "naturalearth": ("Made with Natural Earth.",),
}


@pytest.mark.parametrize("source", sorted(attribution.load_sources()))
def test_every_registry_credit_meets_its_licence_notice(source):
    s = attribution.load_sources()[source]
    assert licences.LICENCES[s.licence].credit_gaps(s.credit) == [], f"{source}: {s.credit}"


@pytest.mark.parametrize("source", sorted(SOURCE_NOTICES))
def test_source_specific_notices_are_in_the_credit(source):
    credit = attribution.load_sources()[source].credit
    for notice in SOURCE_NOTICES[source]:
        assert notice in credit, f"{source}'s credit lacks {notice!r}"


def test_credit_gaps_names_each_missing_element():
    godl = licences.LICENCES["LicenseRef-GODL-India"]
    old = (
        "Department of Posts, Ministry of Communications, Government of India. All India Pincode "
        "Directory, sourced from the Open Government Data (OGD) Platform India (data.gov.in), under the "
        "Government Open Data Licence - India (GODL), https://www.data.gov.in/Godl"
    )
    assert godl.credit_gaps(old) == [
        "the year of publication",
        "the date of publication (dd/mm)",
        "the URL of the data",
        "the licence's name and URL",
    ]
    statcan = licences.LICENCES["LicenseRef-StatCan-Open-Licence"]
    assert statcan.credit_gaps("Statistics Canada, 2021 Census") == ["the Value-added Product notice"]
    assert licences.LICENCES["CC0-1.0"].credit_gaps("anything") == []  # nothing required


def test_every_attribution_licence_says_what_a_credit_needs():
    for lic in licences.LICENCES.values():
        if lic.family != licences.PUBLIC_DOMAIN and lic.id != "CDLA-Permissive-2.0":  # its text ships
            assert lic.credit, f"{lic.id}: no credit requirements"


# --- packbuild.research: the analyses in placewise-data agree with the gate ---


def _analysis(root, licence_id, family, verdict="accepted"):
    path = root / "research" / "licences" / f"{licence_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nid: {licence_id}\nfamily: {family}\nverdict: {verdict}\n---\n\n# {licence_id}\n")


def _record(root, sid, text="", updates="annual"):
    path = root / "research" / "sources" / f"{sid}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nupdates: {updates}\n---\n\n# {sid}\n{text}")


def _repo(tmp_path):
    known = {k: licences.LICENCES[k] for k in ("CC-BY-4.0", "CC0-1.0")}
    _analysis(tmp_path, "CC-BY-4.0", "attribution")
    _analysis(tmp_path, "CC0-1.0", "public-domain")
    _record(tmp_path, "demo", "| `a/b.csv` | 2026-12-15 | 3 | `" + "ab" * 32 + "` | yes |")
    registry = {"demo": _source("CC-BY-4.0")}
    entry = {"source": "demo", "file": "a/b.csv", "sha256": "ab" * 32, "licence": "CC-BY-4.0"}
    return known, registry, [entry]


def test_research_check_passes_a_complete_repo(tmp_path):
    known, registry, entries = _repo(tmp_path)
    assert research.check(tmp_path, registry=registry, entries=entries, known=known) == []


def test_research_check_finds_every_gap(tmp_path):
    known, registry, entries = _repo(tmp_path)
    (tmp_path / "research" / "licences" / "CC0-1.0.md").unlink()
    _analysis(tmp_path, "CC-BY-4.0", "share-alike")
    registry["other"] = _source("CC0-1.0", sid="other")
    entries.append({"source": "demo", "file": "c.zip", "sha256": "cd" * 32, "licence": "CC0-1.0"})
    problems = research.check(tmp_path, registry=registry, entries=entries, known=known)
    text = "\n".join(problems)
    assert "licence CC0-1.0 (used by other): no analysis research/licences/CC0-1.0.md" in text
    assert "analysis says family 'share-alike', the gate 'attribution'" in text
    assert "source other: no research/sources/other.md" in text
    assert "lockfile demo c.zip: demo.md doesn't list its SHA-256" in text
    assert "lockfile demo c.zip: licence CC0-1.0, the registry says CC-BY-4.0" in text


def test_research_check_wants_each_sources_cadence(tmp_path):
    known, registry, entries = _repo(tmp_path)
    _record(tmp_path, "demo", "| `a/b.csv` | 2026-12-15 | 3 | `" + "ab" * 32 + "` | yes |", updates="often")
    problems = research.check(tmp_path, registry=registry, entries=entries, known=known)
    words = ", ".join(freshness.UPDATES)
    assert len(problems) == 1 and problems[0].endswith(f"/demo.md: updates 'often' is not one of {words}")


def test_research_check_refuses_an_accepted_verdict_on_a_refused_family(tmp_path):
    known, registry, entries = _repo(tmp_path)
    nc = licences.Licence("CC-BY-NC-4.0", licences.NON_COMMERCIAL, "NC", None)
    _analysis(tmp_path, nc.id, licences.NON_COMMERCIAL)
    problems = research.check(tmp_path, registry=registry, entries=entries, known={**known, nc.id: nc})
    assert any("always refused, analysis or not" in p for p in problems)


@pytest.mark.skipif(not (DATA_REPO / "research").is_dir(), reason="no placewise-data checkout with research/")
def test_the_placewise_data_checkout_agrees_with_the_gate():
    entries = json.loads((DATA_REPO / "sources.lock.json").read_text())["inputs"]
    assert research.check(DATA_REPO, entries=entries) == []
