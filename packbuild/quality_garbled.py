"""packbuild.quality's `garbled-name` check: no name has a letter lost to a wrong character encoding.

The French communes of geoBoundaries have "H½rdt" and "Marcq-en-Bar½ul" for Hœrdt and Marcq-en-Barœul,
and Belgium's has "Le R÷ulx": œ, which Latin-1 lacks, read back through another table. Found by hand in
a first town-border pack. The record's `clean.replace` puts the letter back.

A finding is a name with a fraction or a division sign before a letter ("1½ Mile Creek" is no
finding), the replacement character, a control character, or UTF-8 read as Latin-1 ("Ã©" for é).
"""

import re

GARBLED = re.compile(
    r"[½¼¾÷¤](?=[^\W\d_])"
    r"|[\ufffd\x00-\x1f\x7f-\x9f]"
    r"|[\u00c3\u00c2][\u00a0-\u00bf]"
)


def check_garbled_names(geo):
    """`garbled-name`: over every named feature of every layer."""
    from .quality import Finding  # quality runs this check

    out = []
    for pack in geo.packs:
        for layer in pack:
            if not {"id", "name"} <= set(layer.fields):
                continue
            for ident, name in zip(layer.column("id").tolist(), layer.column("name").tolist(), strict=True):
                if name and GARBLED.search(name):
                    out.append(Finding("garbled-name", ident, f"{pack.name}/{layer.name}: {name!r}"))
    return out
