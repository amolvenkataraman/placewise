"""`python -m packbuild.admin2.packs`: admin 2 worldwide as schema-3 packs (placewise#25).

Every country without a country pack of its own gets its admin 2 from its chosen source
(packbuild.admin2.units; placewise-data research/admin2-sources.md): a national portal (Japan,
Germany, France, the UK, Australia), OCHA COD-AB's global admin 2 where its upstream is national,
an IGO or an NGO, or FAO's contribution the maintainer signed off (CUB, MAR, TJK; and CHN in
packbuild.china's `chn`), or geoBoundaries (gbOpen, IGO and public-domain files). A pack holding a
signed-off FAO contribution carries COD-AB's provenance caveat in its manifest (`caveats`, {source
id: text}; packbuild.admin2.candidates.caveats). GAUL's disputed units in the global file (`XAC`,
`XAP`, `XPI`, `XSI`, `XSK`, `XSR`, `XXX`, and `XJK`'s units) have no ISO code and are never taken:
the worldview tables answer that ground. The steps, each kept in
`--work` so a later step reruns alone:

1. `prepare`: read each country, simplify its outlines (`--tolerance-m`, in metres on World
   Mollweide), and keep it as `prepared/<ISO3>.pkl` with the inputs it was read from;
2. `measure`: write each country alone as a schema-3 file and record its size, giving
   `measurements-admin2.json`, a unit `admin2/<ISO2>` per country (provenance `measured`);
3. `plan`: packbuild.planner over the release's other units (packbuild.planner.estimate) with the
   admin 2 placeholders replaced by these measurements: which countries share a pack, and the
   release's asset count against the 800 budget;
4. `assemble`: each planned pack holding admin 2 units as a schema-2 pack (one `admin2` layer, its
   name index and its own inputs record), then converted to `<name>-<version>.pw`.

OpenStreetMap (`--with-osm STUDY_DIR`) goes into its own output folders and is measured, never
released in these packs (share-alike: `-sa` packs only).

The `admin2` layer (the engine answers it for points the world pack places in the feature's
`country`, on undisputed ground; crates/placewise-engine naming/admin2.rs):

| Column | |
|---|---|
| `id` | the source's code under its prefix (packbuild.admin2.units) |
| `name` | the English name where the source gives one, else its primary name; empty where it has none |
| `name_<tag>` | the name in each language the source tags (`name_zh_Hant_TW`: BCP-47, `-` as `_`) |
| `country` | ISO 3166-1 alpha-2 |
| `type` | the unit's kind where the source says (Taiwan's district, township, city) |
| `source` | the row's source id, where the layer has several (else the layer's one source) |
"""

import argparse
import json
import logging
import pickle
import sys
import time
from pathlib import Path

from placewise.constants.countries.countries import BY_ALPHA3

from .. import lockfile
from ..fetch import DEFAULT_CACHE
from ..layer import LayerData, write_pack
from ..names import LayerNames, Rank
from ..names import build as build_names
from ..osm.study import features
from . import candidates as cand
from . import units as read

log = logging.getLogger("packbuild.admin2.packs")
LAYER = "admin2"
VERSION = "2026.12"
CREATED = "2026-12-16T00:00:00Z"
TOLERANCE_M = 25.0
# countries whose admin 2 a country pack of their own answers (usa, can, ind; the China family's
# twn, and chn, hkg and mac, packbuild.china)
COUNTRY_PACKS = frozenset(("USA", "CAN", "IND", "TWN", "CHN", "HKG", "MAC"))
RANK = Rank(base=0.45)  # an admin 2 unit's name rank: a county without its population (name_specs)


def tag_field(tag):
    return "name_" + tag.replace("-", "_")


def field_tag(name):
    """The BCP-47 tag of a `name_<tag>` column."""
    return name.removeprefix("name_").replace("_", "-")


def layer_data(countries, name=LAYER, tolerance_m=TOLERANCE_M, prepared=None):
    """One polygon LayerData of the units of `countries` (read.Country), by country then id; ids
    made unique with `#2`, `#3`. `prepared` ([(Country, features)]) skips the simplification."""
    rows, feats = [], []
    if prepared is None:
        prepared = [(c, prepare_features(c, tolerance_m)) for c in countries]
    for c, fs in sorted(prepared, key=lambda x: x[0].alpha2):
        for u, f in zip(c.units, fs, strict=True):
            rows.append(u)
            feats.append(f)
    tags = sorted({t for u in rows for t in u.names})
    columns = {
        "id": [u.id for u in rows],
        "name": [u.names.get("en") or next(iter(u.names.values()), "") for u in rows],
        "country": [u.country for u in rows],
        "type": [u.type for u in rows],
    }
    by_unit = [c.source for c, fs in sorted(prepared, key=lambda x: x[0].alpha2) for _ in c.units]
    if len(set(by_unit)) > 1:  # a pack of several sources: each row's own, as Place.source
        columns["source"] = by_unit
    for t in tags:
        columns[tag_field(t)] = [u.names.get(t, "") for u in rows]
    sources = tuple(dict.fromkeys(c.source for c, _ in prepared))
    return LayerData(name, "polygon", columns, sources, features=feats)


def prepare_features(country, tolerance_m=TOLERANCE_M):
    """Unique ids and simplified Features of a country's units (in its units' order)."""
    seen = {}
    for u in country.units:
        n = seen[u.id] = seen.get(u.id, 0) + 1
        if n > 1:
            u.id = f"{u.id}#{n}"
    return features([(u.polys, u.id) for u in country.units], tolerance_m)


def name_spec(layer, kind="admin2"):
    """The name index of an admin 2 layer: `name`, and each `name_<tag>` as another name."""
    others = tuple(f for f in layer.columns if f.startswith("name_"))
    return LayerNames(layer.name, kind, aliases=others, rank=RANK)


def caveats(countries):
    """{source id: caveat} of the read.Country objects a pack holds (candidates.caveats)."""
    out = {}
    for c in countries:
        out.update(cand.caveats(c.source, [c.alpha3]))
    return out


def write(out_dir, name, version, layers, inputs, about, specs=None):
    """write_pack with a name index (`specs`, default name_spec of every layer), then the pack's own
    inputs record."""
    names = build_names(layers, specs if specs is not None else [name_spec(layer) for layer in layers])
    path = write_pack(out_dir, name, version, layers, created=CREATED, names=names, about=about)
    lockfile.write_inputs(path, _merge(inputs))
    return path


def _merge(inputs):
    """Inputs records with one entry per (source, file), the parts of each joined (None: whole)."""
    out = {}
    for r in inputs:
        key = (r["source"], r["file"])
        prev = out.get(key)
        if prev is None:
            out[key] = dict(r)
            continue
        if "parts" in prev and "parts" in r:
            prev["parts"] = sorted(set(prev["parts"]) | set(r["parts"]))
        else:
            prev.pop("parts", None)
    return [out[k] for k in sorted(out)]


def convert(pack_dir, out_dir):
    """packbuild.pack3's conversion of one schema-2 pack: (.pw path, its size)."""
    from ..pack3.convert import convert as to_pw

    manifest = json.loads((Path(pack_dir) / "pack.json").read_text(encoding="utf-8"))
    out = Path(out_dir) / f"{manifest['name']}-{manifest['version']}.pw"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        report = to_pw(pack_dir, out, level=19, threads=4)
        (out.with_suffix(".report.json")).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return out, out.stat().st_size


# --- steps ------------------------------------------------------------------------------------------


def step_prepare(work, cache_dir, inputs, tolerance_m, only=None):
    codab, membership = read.codab_membership(cache_dir)
    cls_of = {a: c for a, (c, _) in codab.items()}
    everyone = sorted(set().union(*(set(m) for m in membership.values())))
    if inputs.osm is not None:
        everyone = sorted(set(everyone) | set(read.osm_countries(inputs.osm)))
    if odd := sorted(a for a in everyone if a not in BY_ALPHA3):
        # COD-AB's own units for disputed ground (XJK, Jammu and Kashmir): no country answers them
        log.info("prepare: left out, not ISO 3166-1 countries: %s", " ".join(odd))
    todo = [a for a in everyone if a in BY_ALPHA3 and a not in COUNTRY_PACKS and (not only or a in only)]
    folder = work / "prepared"
    folder.mkdir(parents=True, exist_ok=True)
    todo = [a for a in todo if not (folder / f"{a}.pkl").exists()]
    chosen = {a: read.choose(a, membership, inputs, read.osm_countries(inputs.osm) if inputs.osm else {})
              for a in todo}  # fmt: skip
    todo = [a for a in todo if chosen[a][0] is not None]
    log.info("prepare: %d countries", len(todo))
    for k in range(0, len(todo), 12):
        part = todo[k : k + 12]
        got = read.read(part, cache_dir, inputs, membership, cls_of)
        for a3, c in got.items():
            fs = prepare_features(c, tolerance_m)
            c.units = [read.Unit(u.id, u.names, None, u.country, u.type) for u in c.units]  # drop raw rings
            with open(folder / f"{a3}.pkl", "wb") as f:
                pickle.dump((c, fs), f, protocol=pickle.HIGHEST_PROTOCOL)
            log.info("prepared %s: %s %s, %d units", a3, c.cls, c.source, len(c.units))
        del got


def load(work, alpha3):
    with open(work / "prepared" / f"{alpha3}.pkl", "rb") as f:
        return pickle.load(f)


def prepared(work):
    return sorted(p.stem for p in (work / "prepared").glob("*.pkl"))


def step_measure(work):
    """A unit `admin2/<ISO2>` per prepared country, measured as a schema-3 file of its own."""
    units = []
    s2, s3 = work / "units", work / "units-pw"
    for a3 in prepared(work):
        c, fs = load(work, a3)
        name = f"a2u-{a3.lower()}"
        src = s2 / f"{name}-{VERSION}"
        if not src.exists():
            layer = layer_data([c], prepared=[(c, fs)])
            about = {"kind": "country", "covers": [c.alpha2]}
            if found := caveats([c]):
                about["caveats"] = found
            write(s2, name, VERSION, [layer], c.inputs, about)
        _, size = convert(src, s3)
        installed = sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
        bbox = _bbox(fs)
        units.append(
            {
                "id": f"admin2/{c.alpha2}",
                "kind": "country",
                "family": "",
                "region": c.alpha2,
                "bytes": size,
                "installed_bytes": installed,
                "features": len(c.units),
                "fallback": ["world"],
                "sources": [c.source],
                "bbox": bbox,
                "provenance": "measured",
                "notes": f"#25: admin 2 from {c.source} ({c.cls})",
            }
        )
        log.info("measured %s: %d units, %d bytes", a3, len(c.units), size)
    out = work / "measurements-admin2.json"
    out.write_text(json.dumps(units, indent=1) + "\n", encoding="utf-8")
    return out


def _bbox(fs):
    s, w, n, e = 90.0, 180.0, -90.0, -180.0
    for f in fs:
        for o in f.outlines:
            for ring in o.rings:
                for la, lo in ring:
                    s, n, w, e = min(s, la), max(n, la), min(w, lo), max(e, lo)
    return [round(s, 4), round(w, 4), round(n, 4), round(e, 4)]


CHINA_UNITS = ("twn", "hkg", "chn")  # packbuild.china's packs, which the planner may pool with these


def _china(uid, cache_dir):
    from .. import china

    if uid == "twn":
        return china.twn(cache_dir)
    if uid == "hkg":
        return china.hkg(cache_dir)
    return china.chn(cache_dir)


def merge_layers(layers):
    """Layers of the same name as one (an `admin2` layer of several sources): rows in the order
    given, columns the union (\"\" where a layer lacks one)."""
    groups = {}
    for layer in layers:
        groups.setdefault(layer.name, []).append(layer)
    out = []
    for name, group in groups.items():
        if len(group) == 1:
            out.append(group[0])
            continue
        fields = list(dict.fromkeys(c for layer in group for c in layer.columns))
        columns = {
            f: [v for layer in group for v in (list(layer.columns[f]) if f in layer.columns
                                                 else [""] * len(layer.features))]
            for f in fields
        }  # fmt: skip
        sources = tuple(dict.fromkeys(s for layer in group for s in layer.sources))
        out.append(
            LayerData(name, "polygon", columns, sources, features=[f for g in group for f in g.features])
        )
    return out


def step_assemble(work, plan_path, out, cache_dir, version=None):
    """Build every planned pack holding admin 2 units (and packbuild.china's packs where the planner
    pools or keeps them): `<out>/<name>-<version>` and its `.pw` in `<out>/pw/`, the version being
    the plan's unless given. Returns {pack name: (.pw path, size)}."""
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    version = version or plan["version"]
    done = {}
    for name, pack in plan["packs"].items():
        ids = pack["units"]
        ours = [u for u in ids if u.startswith("admin2/") or u in CHINA_UNITS]
        if not ours:
            continue
        if other := sorted(set(ids) - set(ours)):
            raise ValueError(f"{name}: admin 2 units pooled with data this step doesn't build: {other}")
        layers, specs, inputs, covers, notes = [], [], [], [], {}
        members = []
        for uid in sorted(u for u in ids if u.startswith("admin2/")):
            code = uid.split("/")[1]
            a3 = next(a for a in prepared(work) if read.alpha2(a) == code)
            members.append(load(work, a3))
        if members:
            layers.append(layer_data([c for c, _ in members], prepared=members))
            inputs += [r for c, _ in members for r in c.inputs]
            covers += [c.alpha2 for c, _ in members]
            notes.update(caveats([c for c, _ in members]))
        for uid in sorted(u for u in ids if u in CHINA_UNITS):
            lockfile.reset()
            got, got_specs, about = _china(uid, cache_dir)
            layers += got
            specs += got_specs
            inputs += lockfile.read()
            covers += about["covers"]
            notes.update(about.get("caveats", {}))
        layers = merge_layers(layers)
        specs = [s for s in specs if s.layer != LAYER]
        specs += [name_spec(layer) for layer in layers if layer.name == LAYER]
        about = {"kind": "country", "covers": sorted(set(covers)), "fallback": ["world"]}
        if notes:
            about["caveats"] = dict(sorted(notes.items()))
        src = Path(out) / f"{name}-{version}"
        if not src.exists():
            write(out, name, version, layers, inputs, about, specs)
        done[name] = convert(src, Path(out) / "pw")
        log.info("%s: %s, %d bytes", name, " ".join(sorted(set(covers))), done[name][1])
    return done


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m packbuild.admin2.packs", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("step", choices=("prepare", "measure", "assemble", "all"))
    parser.add_argument(
        "--work", type=Path, required=True, help="working folder (prepared units, measurements)"
    )
    parser.add_argument("--out", type=Path, help="pack output folder (assemble)")
    parser.add_argument("--plan", type=Path, help="the planner's plan-<version>.json (assemble)")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--tolerance-m", type=float, default=TOLERANCE_M)
    parser.add_argument("--only", nargs="*", help="ISO 3166-1 alpha-3 codes (prepare)")
    osm_help = "also OpenStreetMap from packbuild.osm's <alpha3>-sa packs (-sa only)"
    parser.add_argument("--with-osm", type=Path, metavar="STUDY_DIR", help=osm_help)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    started = time.monotonic()
    inputs = read.Inputs(osm=args.with_osm)
    if args.step in ("prepare", "all"):
        step_prepare(args.work, args.cache_dir, inputs, args.tolerance_m, set(args.only or ()))
    if args.step in ("measure", "all"):
        step_measure(args.work)
    if args.step == "assemble":
        if not (args.plan and args.out):
            parser.error("assemble needs --plan and --out")
        step_assemble(args.work, args.plan, args.out, args.cache_dir)
    log.info("done (%.0f s)", time.monotonic() - started)
    return 0


__all__ = ["cand", "field_tag", "layer_data", "main", "name_spec", "tag_field"]

if __name__ == "__main__":
    sys.exit(main())
