"""The release check against the last release's index file (packbuild.quality): `missing` and `fewer`.

- A pack gone with a layer no pack has now (`eur-parks`); one split or merged by the planner is no loss.
- A country whose layer no pack covers now, `admin2:IT`. The totals don't say it: data 2026.12.2 leaves
  out the districts of 47 countries, all of nine in one pack, and "fewer admin2" named none of them.
- A layer, or the names of a language, down by more than FEWER_SHARE.
"""

from collections import defaultdict

from placewise.constants.countries import countries
from placewise.constants.store import COVERS_WORLD

FEWER_SHARE = 0.02


def check_against(index, previous):
    """`missing` and `fewer`: this release's index-v3.json (or index.json) against the last one's."""
    from .quality import Finding

    out = []
    now, before = index["packs"], previous["packs"]
    layers, old_layers = _layers(now), _layers(before)
    for name in sorted(set(before) - set(now)):
        if lost := sorted(k for k in before[name].get("layers") or [name] if k not in layers):
            out.append(Finding("missing", name, f"the pack is gone, and with it {', '.join(lost)}"))
    covers, old_covers = _covers(now), _covers(before)
    for layer in sorted(set(covers) & set(old_covers)):
        if COVERS_WORLD in covers[layer]:
            continue
        for code in sorted(set(old_covers[layer]) - set(covers[layer]) - {COVERS_WORLD}):
            if all(_count(now, p, layer) == _count(before, p, layer) for p in old_covers[layer][code]):
                continue  # another country's layer: asia lost Kazakhstan, and none of China's provinces
            country = countries.BY_ALPHA2[code].name if code in countries.BY_ALPHA2 else code
            text = f"no pack has {layer} of {country}; {', '.join(old_covers[layer][code])} did"
            out.append(Finding("missing", f"{layer}:{code}", text))
    for layer in sorted(set(layers) & set(old_layers)):
        if layers[layer] < old_layers[layer] * (1 - FEWER_SHARE):
            text = f"{layers[layer]:,} features, {old_layers[layer]:,} before"
            out.append(Finding("fewer", layer, text))
    spoken, old_spoken = _languages(now), _languages(before)
    for tag, n in sorted(old_spoken.items()):
        if spoken.get(tag, 0) < n * (1 - FEWER_SHARE):
            check = "fewer" if tag in spoken else "missing"
            out.append(Finding(check, f"names:{tag}", f"{spoken.get(tag, 0):,} names, {n:,} before"))
    return out


def _layers(packs):
    total = defaultdict(int)
    for p in packs.values():
        layers = p.get("layers") or {}
        for k, n in layers.items() if isinstance(layers, dict) else ((k, 1) for k in layers):
            total[k] += n
    return total


def _count(packs, name, layer):
    layers = packs.get(name, {}).get("layers") or {}
    return layers.get(layer) if isinstance(layers, dict) else layer in layers


def _covers(packs):
    """{layer: {country, or COVERS_WORLD: the packs with it}}. A pack says what it covers as a whole, not
    layer by layer, so a loss may go unseen where another layer of the pack still has the country."""
    out = defaultdict(lambda: defaultdict(list))
    for name, p in sorted(packs.items()):
        for layer in p.get("layers") or ():
            for code in p.get("covers") or ():
                out[layer][code].append(name)
    return out


def _languages(packs):
    total = defaultdict(int)
    for p in packs.values():
        languages = p.get("languages") or {}
        if isinstance(languages, dict):
            for tag, n in languages.items():
                total[tag] += n
    return total
