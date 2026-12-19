"""Population-weighted names coverage: packbuild.coverage's metrics, with each layer's name
languages taken from the candidate table instead of the packs' name fields.

For every spatial layer the keys are `<layer>:*` (any feature), `:en` (a name in English, kind
official or local), `:local` (a name in a local language of the feature's country) and
`:local-nonen` (a local language other than English: the share that is not carried by English in
countries where English is official). Local languages are placewise-data's language policy
(datasets/languages, the feature's first-level region's list, else its country's; CLDR's official
ones where the datasets folder lacks it: packbuild.localnames.pipeline.canon_and_languages).
The population-weighted share of key k in country C is then metrics.P(C, k): the share of C's
people (GHS-POP) living where the packs answer that layer with a name in that language.
"""

import numpy as np

from ..coverage import layers
from ..coverage.compute import Coverage

EN, LOCAL, LOCAL_X = "en", layers.LOCAL, "local-nonen"


class NamesCoverage(Coverage):
    def __init__(self, packs, present, local, views=()):
        """`present` {fid: (local, local_non_en, en)} (analysis.presence); `local` {iso2: [tags]}."""
        self._present = present
        self._pack_of = {}
        for p in packs:
            for layer in p:
                self._pack_of[id(layer)] = p.name
        self._local = local
        super().__init__(packs, views=list(views))
        self.languages = {c: {t.split("-")[0] for t in ts} for c, ts in local.items()}

    def names_of(self, layer, spec, country, admin1=None):
        pack = self._pack_of.get(id(layer), "")
        ids = layer.column("id")
        n = layer.count
        loc, loc_x, en = (np.zeros(n, dtype=bool) for _ in range(3))
        for i, fid in enumerate(ids):
            got = self._present.get(f"{pack}/{layer.name}/{fid}")
            if got:
                loc[i], loc_x[i], en[i] = got
        return {EN: en, LOCAL: loc, LOCAL_X: loc_x}


def shipped_presence(names_path, local):
    """{fid: (local, local_non_en, en)} of what ships: each feature's display names in the final
    names table (packbuild.localnames.ship.tables; the first entry of a tag's group when it is
    official or local), in location and names packs alike, judged against the feature's own region
    (a country's its code, an admin-1 unit's its ISO 3166-2 code) rather than its point's."""
    from . import tags
    from .candidates import LOCAL as KIND_LOCAL
    from .candidates import OFFICIAL
    from .ship.tables import read_table

    out = {}
    for (pack, layer, ident), region, entries in read_table(names_path):
        country = region.split("-")[0]
        sub = region if "-" in region else ""
        loc = loc_x = en = False
        seen = set()
        for tag, text, kind, _source, _where in entries:
            if tag in seen:
                continue
            seen.add(tag)
            if kind not in (OFFICIAL, KIND_LOCAL):
                continue
            if tags.one_name(country, tag):
                en = loc = True
                loc_x = loc_x or local.beyond_english(country, sub)
            if tag == tags.UND:
                continue
            if tags.language(tag) == "en":
                en = True
            if not (loc and loc_x):
                a, b = local.matches(country, tag, text, sub)
                loc, loc_x = loc or a, loc_x or b
        out[f"{pack}/{layer}/{ident}"] = (loc, loc_x, en)
    return out
