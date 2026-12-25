"""packbuild.quality's `placeholder-name` check: no place is named by what a source wrote for "no name".

Uruguay's 203 municipios are "n.a349" and the like in OCHA's file, and fourteen of Egypt's units are
"Zemam Out" (outside the cadastre), and data 2026.12.1 answers them as admin 2. Found by hand while
choosing town borders for both. The fix is the unit's real name, or no name.
"""

import re

PLACEHOLDER = re.compile(r"n\.a\.?\s?\d*|n/a|tbd|unnamed|unknown|no name given|zemam out", re.IGNORECASE)


def check_placeholder_names(geo):
    """`placeholder-name`: over every named feature of every layer."""
    from .quality import Finding  # quality runs this check

    out = []
    for pack in geo.packs:
        for layer in pack:
            if not {"id", "name"} <= set(layer.fields):
                continue
            for ident, name in zip(layer.column("id").tolist(), layer.column("name").tolist(), strict=True):
                if name and PLACEHOLDER.fullmatch(name.strip()):
                    out.append(Finding("placeholder-name", ident, f"{pack.name}/{layer.name}: {name!r}"))
    return out
