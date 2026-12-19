"""What `placewise.geo` answers to fixed inputs, and a diff that says exactly what a change moved
(#44: every function ported to geocoordinates is held to its answers before the port).

    python -m placewise.tools.geodiff run OUT.jsonl.gz --queries-from golden/geo-before.jsonl.gz
    python -m placewise.tools.geodiff diff golden/geo-before.jsonl.gz OUT.jsonl.gz \
        --deviations golden/geo-deviations.json [--release]

`cases` says which functions are asked what, `run` records the answers (an exception is an answer
too) and `diff` compares two recordings. A difference must be listed in the deviations file with its
reason; `--release` also fails on a listed one that no person has approved.
"""
