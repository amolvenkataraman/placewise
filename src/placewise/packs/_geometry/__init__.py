"""Planar polygon geometry shared by the pack writer and reader, so both see exactly the same
numbers: degrees and e7 integers, grid cells, the even-odd test (planar.py); the polygon grid index
of docs/pack-format-schema2.md (grid_index.py). Readers answer containment in the compiled reader
(crates/placewise-pack), exactly, on the stored e7 integers; these float tests build packs."""
