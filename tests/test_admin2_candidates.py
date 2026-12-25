"""packbuild.admin2.candidates: COD-AB's per-country class and the choice of a source per country
(placewise-data#9)."""

import pytest

from packbuild.admin2 import candidates as cand
from placewise import attribution
from placewise.constants import licences


def test_codab_upstreams_are_classed_by_the_licence_gate():
    assert cand.codab_class("Bangladesh Bureau of Statistics (BBS)") == cand.CODAB
    assert cand.codab_class("GADM") == cand.REFUSED
    assert cand.codab_class("UN SALB") == cand.REFUSED
    assert cand.codab_class("Second Administrative Level Boundaries (SALB) Project") == cand.REFUSED
    assert cand.codab_class("CAPMAS; SALB") == cand.REFUSED
    assert cand.codab_class("OpenStreetMap") == cand.REFUSED
    assert cand.codab_class("geoBoundaries (OpenStreetMap contributors); OCHA ROMENA") == cand.REFUSED
    assert cand.codab_class("HDX COD-AB (OCHA)") == cand.BLOCKED
    # FAO's unattested contributions: the four the maintainer signed off (2026-12-16) ship
    for alpha3 in ("CHN", "CUB", "MAR", "TJK"):
        assert cand.codab_class("HDX COD-AB (OCHA)", alpha3) == cand.CODAB
    for alpha3 in ("GHA", "JPN", "UZB"):
        assert cand.codab_class("HDX COD-AB (OCHA)", alpha3) == cand.BLOCKED
    assert cand.codab_class("GADM", "CHN") == cand.REFUSED
    assert cand.codab_class("") == cand.BLOCKED  # no origin at all


EDGE = "Boundaries from {}, published by OCHA, edge-matched to the FAO GAUL admin 0 layer."
HDX = [  # what HDX's metadata said on 2026-12-25: source, methodology, caveats
    ("HUN", "OSM", "Provided by UNHCR from OSM", "", cand.REFUSED),
    ("KAZ", "UNHCR from Open Street Map", EDGE.format("UNHCR from Open Street Map"), "", cand.REFUSED),
    ("MYS", "UNHCR", "Acquired by UNCHR from www.gadm.org with verification", "", cand.REFUSED),
    ("ATG", "www.gadm.org", EDGE.format("www.gadm.org"), "", cand.REFUSED),
    ("BLZ", "Geoboundaries", EDGE.format("Geoboundaries"), "", cand.REFUSED),
    ("AZE", "FAO GAUL 2015", EDGE.format("FAO GAUL 2015"), "", cand.BLOCKED),
    ("BLR", "UNICEF", "adapted from GAUL", "", cand.BLOCKED),
    ("COG", "GAUL revised by WFP; WFP CO (OPERATIONAL)", "", "", cand.BLOCKED),
    ("TGO", "Global Administrative Unit Layers (GAUL)", "", "", cand.BLOCKED),
    ("TUR", "General Command of Mapping", "is the property of General Command of Mapping, Turkey. This "
     "dataset was shared through http://www.hgk.msb.gov.tr/ for humanitarian use only.", "", cand.BLOCKED),
    ("MOZ", "INE", "", "This dataset is intended for humanitarian use only.", cand.BLOCKED),
    ("CAF", "ICASEES", "Government", "for humanitarian purposes onlyon 2025", cand.BLOCKED),
    ("CMR", "Institut National de Cartographie (INC)", "", "The gazetteer contains reference at the "
     "administrative 3 (arrondissement) level to OSM feature IDs", cand.REFUSED),
    ("OMN", "National Centre for Statistics and Information", "", "so the Ministry of Interior's reuse "
     "terms are unconfirmed.", cand.BLOCKED),
    ("CHE", "Federal Office of Topography", "Boundaries from Federal Office of Topography, published by "
     "EuroGeographics, edge-matched to the FAO GAUL admin 0 layer.", "", cand.BLOCKED),
    # the outer edge is GAUL's in every file, and another map may be named only to differ from it
    ("ARG", "Instituto Geografico Nacional and UNHCR", EDGE.format("IGN"), "", cand.CODAB),
    ("BGD", "Bangladesh Bureau of Statistics (BBS)", "government surveys",
     "Any discrepancies with other datasets (e.g., OpenStreetMap) are due to different sources", cand.CODAB),
    ("CHN", "HDX COD-AB (OCHA)", EDGE.format("HDX COD-AB (OCHA)"), "", cand.CODAB),
]  # fmt: skip


@pytest.mark.parametrize(("alpha3", "source", "methodology", "caveats", "expected"), HDX)
def test_the_whole_metadata_row_decides_not_the_source_alone(alpha3, source, methodology, caveats, expected):
    # Malaysia's `source` is "UNHCR": up to 2026.12.1 it shipped as CC BY from GADM
    assert cand.codab_class(source, alpha3, "OCHA", methodology, caveats) == expected
    assert cand.codab_class(source, None, "OCHA", methodology, caveats) == (
        expected if source != cand.FAO_UNATTESTED else cand.BLOCKED
    )  # by the text alone


def test_a_country_held_or_refused_stays_out_when_its_metadata_is_reworded():
    assert cand.codab_class("National Cosmic Survey", "MYS") == cand.REFUSED
    assert cand.codab_class("National Cosmic Survey", "TUR") == cand.BLOCKED
    assert not set(cand.COD_HELD) & (set(cand.COD_REFUSED) | cand.SIGNED_OFF)


@pytest.mark.parametrize(
    "name", ["Open-Street-Map", "openstreetmap.org", "Open_Street_Map", "OSM_id", "osm2024"]
)
def test_openstreetmap_is_refused_in_any_spelling(name):
    assert cand.codab_class(f"from {name}") == cand.REFUSED


def test_a_metadata_table_without_a_column_the_gate_reads_is_an_error(tmp_path):
    table = tmp_path / "meta.csv"
    head, row = (
        "country_iso3,source,contributor,methodology_dataset,caveats",
        "MYS,UNHCR,OCHA,from www.gadm.org,",
    )
    table.write_text(f"{head}\n{row}\n", encoding="utf-8")
    assert cand.codab_classes(table) == {"MYS": (cand.REFUSED, "UNHCR")}
    table.write_text("country_iso3,source\nMYS,UNHCR\n", encoding="utf-8")
    with pytest.raises(ValueError, match="methodology_dataset"):
        cand.codab_classes(table)


def test_a_country_takes_the_first_class_it_has():
    fao = "HDX COD-AB (OCHA)"
    codab = {
        "DEU": (cand.CODAB, "x"),
        "EGY": (cand.REFUSED, "SALB"),
        "CHN": (cand.BLOCKED, fao),
        "GHA": (cand.BLOCKED, fao),
        "BGD": (cand.CODAB, "BBS"),
    }
    m = cand.members(codab)
    assert cand.choose("DEU", m) == (cand.NATIONAL, "bkg-vg250")
    assert cand.choose("IND", m) == (cand.NATIONAL, "indiapost-pincode-directory")
    assert cand.choose("BGD", m) == (cand.CODAB, "ocha-cod-ab")
    assert cand.choose("EGY", m) == (cand.GEOBOUNDARIES, "geoboundaries-igo")
    assert cand.choose("GHA", m) == (cand.GEOBOUNDARIES, "geoboundaries")
    assert cand.choose("CHN", m) == (cand.BLOCKED, "ocha-cod-ab")
    assert cand.choose("RUS", m) == (None, None)
    assert "geoboundaries-chn" in m[cand.REFUSED].values()


def test_every_candidate_source_is_registered_under_the_licence_named():
    sources = attribution.load_sources()
    layers = (*cand.NATIONAL_LAYERS, *cand.GEOBOUNDARIES_LAYERS, *cand.REFUSED_LAYERS)
    for layer in layers:
        assert layer.download in sources[layer.source].downloads, (layer.source, layer.download)
    for source, licence in cand.SOURCE_LICENCES.items():
        assert sources[source].licence == licence, source
        assert licences.LICENCES[licence].accepted
