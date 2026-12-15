"""The golden corpus: what `lookup`, `lookup_many`, `find` and `suggest` answer, fixed for a set of
packs, and a diff that says exactly what changed (epic #19: every change that moves code into the
Rust core is held to it).

    python -m placewise.tools.golden run --packs DIR OUT.jsonl.gz      # answer the queries
    python -m placewise.tools.golden diff A.jsonl.gz B.jsonl.gz --approved golden/approved-deviations.json

`plan` says which queries are asked, `points` where, `run` answers them in worker processes,
`corpus` is the file format and `diff` the comparison.
"""
