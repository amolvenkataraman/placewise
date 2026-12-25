"""packbuild.drawn: which town or postcode a text means, and which datasets may be read. No network."""

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("pyarrow")

from packbuild.drawn.names import codes, link, refine
from packbuild.drawn.names import gazetteer as gz
from packbuild.drawn.sources import address_licences, evidence
from packbuild.drawn.sources import licences as lic
from placewise.constants import licences as gate


def cities(rows, states=()):
    """A Gazetteer of (name, lat, lon, population, section)."""
    names = [r[0] for r in rows]
    by_key = {}
    for i, n in enumerate(names):
        by_key.setdefault(gz.key(n), []).append(i)
    return gz.Gazetteer(
        ids=[f"geonames:{i + 1}" for i in range(len(rows))], names=names,
        lat=np.array([r[1] for r in rows], float), lon=np.array([r[2] for r in rows], float),
        population=np.array([r[3] for r in rows], float), section=np.array([r[4] for r in rows], bool),
        by_key=by_key, states=frozenset(gz.key(s) for s in states), country="IN",
    )  # fmt: skip


def cloud(lat, lon, n, km, seed):
    rng = np.random.Generator(np.random.PCG64(seed))
    return lat + (rng.random(n) - 0.5) * 2 * km / 111, lon + (rng.random(n) - 0.5) * 2 * km / 111


def places(*groups):
    """(lat, lon, texts) of (text, lat, lon, n, half width in km) groups."""
    parts = [(*cloud(y, x, n, km, i), [t] * n) for i, (t, y, x, n, km) in enumerate(groups)]
    texts = [t for p in parts for t in p[2]]
    return np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts]), texts


def refined(g, lat, lon, texts):
    texts = evidence.respell(texts, refine.without_area_word)
    g = refine.sections(g, lat, lon, texts)
    town, towns = link.link(g, lat, lon, texts, refine.parents(g))
    town = refine.twins(refine.spellings(g, town, towns), towns, texts)
    towns = refine.respelled(town, towns, texts)
    return refine.countryside(g, lat, lon, town, towns, texts)


def said(town, towns):
    return sorted({towns.names[t] for t in town if t != link.NONE})


def test_a_big_section_that_holds_its_ground_is_a_town_and_another_means_its_city():
    g = cities([("Mumbai", 19.07, 72.88, 1e7, False), ("Navi Mumbai", 19.03, 73.03, 2.6e6, True),
                ("Andheri", 19.12, 72.85, 1e5, True)])  # fmt: skip
    lat, lon, texts = places(
        ("Mumbai", 19.12, 72.85, 900, 3),
        ("Andheri", 19.12, 72.85, 60, 3),
        ("Navi Mumbai", 19.03, 73.03, 400, 4),
    )
    town, towns, _ = refined(g, lat, lon, texts)
    assert said(town, towns) == ["Mumbai", "Navi Mumbai"]


def test_a_taluk_that_holds_other_towns_is_countryside():
    g = cities([("Mapusa", 15.59, 73.81, 40000, False), ("Calangute", 15.54, 73.76, 17000, False)])
    lat, lon, texts = places(
        ("Bardez", 15.56, 73.78, 2000, 7),
        ("Mapusa", 15.59, 73.81, 100, 1),
        ("Calangute", 15.54, 73.76, 90, 1),
    )
    town, towns, rural = refined(g, lat, lon, texts)
    assert said(town, towns) == ["Calangute", "Mapusa", refine.COUNTRYSIDE]
    assert (town[:2000] == rural).all()


def test_a_town_s_name_far_out_means_its_taluk():
    g = cities([("Manali", 32.24, 77.19, 8000, False)])
    lat, lon, texts = places(("Manali", 32.24, 77.19, 300, 1), ("Manali Sub-District", 32.31, 77.19, 40, 1))
    town, _, rural = refined(g, lat, lon, texts)
    assert (town[:300] == 0).all() and (town[300:] == rural).all()


def test_the_local_spelling_is_kept_but_never_another_name():
    g = cities([("Gh\u0101zi\u0101b\u0101d", 28.67, 77.45, 1e6, False), ("Panjim", 15.49, 73.83, 7e4, False)])
    g.by_key[gz.key("Panaji")] = [1]
    lat, lon, texts = places(("Ghaziabad", 28.67, 77.45, 100, 2), ("Panaji", 15.49, 73.83, 100, 1))
    town, towns, _ = refined(g, lat, lon, texts)
    assert said(town, towns) == ["Ghaziabad", "Panjim"]


def test_a_town_spelled_otherwise_nearby_is_that_town():
    g = cities([("Kotamangalam", 10.06, 76.63, 40000, False)])
    lat, lon, texts = places(("Kothamangalam", 10.06, 76.63, 100, 2))
    town, towns, _ = refined(g, lat, lon, texts)
    assert said(town, towns) == ["Kotamangalam"]


def test_states_are_no_towns():
    g = cities([("Panaji", 15.49, 73.83, 7e4, False)], states=["Goa"])
    lat, lon, texts = places(("Goa", 15.49, 73.83, 100, 1))
    assert (link.link(g, lat, lon, texts)[0] == link.NONE).all()


def test_postcodes_of_the_country_s_shape_only():
    lat, lon, texts = places(
        ("560001", 12.98, 77.6, 50, 1), ("560 095", 12.93, 77.62, 50, 1), ("Bengaluru", 12.98, 77.6, 30, 1),
        ("0", 12.98, 77.6, 2, 1), ("000000", 12.98, 77.6, 40, 1), ("999999", 20.0, 77.0, 40, 900),
    )  # fmt: skip
    row, units = codes.link(lat, lon, texts)
    assert sorted({units.ids[r] for r in row if r != link.NONE}) == ["560 095", "560001"]


def test_evidence_reads_the_same_whatever_its_order(tmp_path):
    import pyarrow as pa

    lat, lon, texts = places(("A", 1, 1, 50, 1), ("B", 1.01, 1.01, 50, 1))
    table = pa.table(
        {"lat_e7": (lat * 1e7).astype("int32"), "lon_e7": (lon * 1e7).astype("int32"), "town": texts}
    )
    for name in evidence.SCHEMA.names[3:]:
        table = table.append_column(name, pa.repeat("", len(table)))
    evidence.write(tmp_path / "a.parquet", table)
    evidence.write(tmp_path / "b.parquet", table.take(np.arange(len(table))[::-1].copy()))
    assert (tmp_path / "a.parquet").read_bytes() == (tmp_path / "b.parquet").read_bytes()
    y, _, t = evidence.read([tmp_path / "a.parquet"], "town")
    assert len(y) == 100 and t.table == ["A", "B"]


@pytest.mark.parametrize(
    ("theme", "dataset", "licence", "status"),
    [
        ("places", "meta", "CDLA-Permissive-2.0", lic.USABLE),
        ("places", "Foursquare", "Apache-2.0", lic.ANALYSIS),
        ("places", "AllThePlaces", "CC0-1.0", lic.ANALYSIS),
        ("places", "OpenStreetMap", "ODbL-1.0", lic.REFUSED),
        ("places", "somebody new", "CC0-1.0", lic.REFUSED),
        ("places", "meta", "", lic.REFUSED),
        ("addresses", "us/mi/kent", "CC0-1.0", lic.REFUSED),
        ("addresses", "br/anything", "CC0-1.0", lic.REFUSED),
        ("addresses", "xx/anything", "CC-BY-SA-4.0", lic.REFUSED),
        ("addresses", "xx/anything", "", lic.REFUSED),
        ("addresses", "nl/countrywide", "CC0-1.0", lic.USABLE),
    ],
)
def test_licence_verdicts(theme, dataset, licence, status):
    assert lic.judge(theme, dataset, licence).status == status


def test_every_usable_licence_passes_the_gate_and_the_switch_does_not_skip_it():
    for verdict in (*lic.PLACES.values(), *address_licences.BY_DATASET.values()):
        if verdict.status == lic.USABLE:
            gate.check(verdict.licence, "x")
    assert not lic.usable("places", "Foursquare", "Apache-2.0")
    assert not lic.usable("places", "OpenStreetMap", "ODbL-1.0", also=frozenset({"openstreetmap"}))


def test_arabic_spellings_and_words_around_a_town():
    same = [
        gz.bare(gz.key(t))
        for t in ("مركز شبرا الخيمة", "شبرا الخيمه", "شبرا الخيمة قسم 2", "مدينة شبرا الخيمة")
    ]
    assert len(set(same)) == 1


def test_a_taluk_s_name_never_takes_a_bigger_town():
    g = cities([("Domchanch", 24.47, 85.69, 15800, False), ("Jhumri Telaiya", 24.43, 85.64, 87000, False)])
    lat, lon, texts = places(("Domchanch", 24.43, 85.64, 300, 1), ("Domchanch", 24.47, 85.69, 50, 1))
    town, _, rural = refined(g, lat, lon, texts)
    assert (town[:300] == rural).all() and (town[300:] == 0).all()


def test_a_big_city_keeps_its_name_in_a_taluk_counted_bigger():
    g = cities([("Kochi", 9.94, 76.26, 633000, False), ("Kanayannur", 9.98, 76.30, 851000, False)])
    lat, lon, texts = places(("Kochi", 9.98, 76.30, 300, 1), ("Kochi", 9.94, 76.26, 50, 1))
    town, _, _ = refined(g, lat, lon, texts)
    assert (town == 0).all()


def test_one_town_in_two_scripts_is_one():
    same = {"بوسكورة": "Bouskoura", "برشيد": "Berrechid", "عين حرودة": "Aïn Harrouda", "الخفجي": "Al Khafji",
            "ورزازات": "Ouarzazate", "القنفذة": "Al Qunfudhah"}  # fmt: skip
    for arabic, latin in same.items():
        assert refine.skeleton(gz.bare(gz.key(arabic))) == refine.skeleton(gz.bare(gz.key(latin))), latin


def test_with_words_only_the_texts_that_say_so_are_countryside():
    g = cities([("Sharm", 27.92, 34.33, 70000, False)])
    lat, lon, texts = places(
        ("Sharm", 27.92, 34.33, 200, 1), ("Sharm", 28.02, 34.43, 100, 1), ("مركز Sharm", 28.02, 34.43, 40, 1)
    )
    town, towns = link.link(g, lat, lon, texts)
    town, _, rural = refine.countryside(g, lat, lon, town, towns, texts, refine.names_area(texts))
    assert (town[:300] == 0).all() and (town[300:] == rural).all()
