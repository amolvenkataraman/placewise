# HANDOFF: UC1 throughput (#11), stopped for network maintenance

Branch `uc1-throughput` (from origin/master da580ea). Its WIP commit is not golden-checked yet.
Drop this file before merging.

## Done (code, in the WIP commit)
1. `placewise-pack/edges.rs` `bound()`: the cap lower bound is computed from the chord
   (c + c³/24 − r − SLACK), with no atan2. It is never above the exact bound. Before, about 75% of
   the atan time was bounds: there are about 10× more bounds than edges.
2. `edges.rs` `feature_angle_within(limit)` and `polygon.rs` `nearest_edge_km_within(max_km)`.
   `naming/common.rs::near_features` uses them, so a shore-snap test opens only the caps within km.
3. `edges.rs` `search(upper)`: `nearest` and `feature_angle_within` also prune by the least
   `reach()`, an upper bound on any feature-tree cap. Unit tests pass. **Not measured yet**, and
   no golden run covers it.
4. Engine: `answer::Admin.coast` / `Coast`. `Admin::places_coast` runs one unlimited
   nearest-country search per point outside every polygon (used when `everything` and the water
   layers include a marine layer). The territorial sea, `offshore()` and `water::on_sea` all
   read it, where before each ran its own search.
5. `near=False` skips water's near searches (`Water::answer(.., coast, near)`). **This is a
   semantics change.** With `near=False`, `near` no longer holds the lakes, seas and rivers
   beside a point. A point on the sea still keeps its offshore-country entry. The golden run
   will show this as `near[]` differences on `lookup_many` e2e `near=False` queries. Those need
   an approved-deviation class. diff.py can't narrow by `near` yet: add a `"near"` key to
   `Deviation`, additive.

## Measurements so far
Inflated packs, all 14, 20k uniform points, best of 3 warm passes, points per CPU-second, load 6–8.

| Build | Every field | `near=False` |
|---|---|---|
| base (master) | 18.5–19.3k | 22.2k |
| b1 (chord bounds) | 25.4–26.6k | |
| b2 (+ limited snap) | 29.0–29.9k | 35.4k |
| b3 (+ coast once, near-gated water) | 30.3k | 42.5k |

b4 (upper-bound pruning, 2026-12-16 21:40, load 11.6–13.8, 2 interleaved rounds):

| Build | Every field | `near=False` |
|---|---|---|
| base | 13,700–18,500 | 20,900–21,300 |
| b3 | 28,300 | 31,500–38,200 |
| b4 | 30,200–30,700 | 43,600–44,500 |

Golden diff of b4 against base, with `--rel-tol 0` (workuc1/diff-b4.txt): 120 of 1,326,079 queries
differ, 1,603 leaf differences. Every one is a `lookup_many` e2e `near=False` query losing a water
entry from `near`: 123 entries (38 river, 25 sea, 21 bay, 20 lake, 11 ocean, 4 channel, and one
each of gulf, lagoon, reservoir and strait; one has no type). The uniform, borders, disputed and
search sets are unchanged, as are every other field and every query with `near`. So changes 1–4
are exact, and change 5 is the only behaviour change. It is awaiting the maintainer's decision;
nothing is merged to master.

Memory is unchanged so far: about 1.0 GB anonymous per process inflated, 1.39 GB compressed.

Profile after b1: the countries nearest search takes 187 ms per 20k points, mostly heap pushes.
Next are rivers, parks and marine `near_boundary`, then Python result building (about 15%).

## Scratch
`/var/mnt/scratch/dev/placewise-golden/workuc1` (`env.sh`; `scripts/`):

- `snap.sh SRC NAME`: builds the extension into `snap/NAME`. Run with `PYTHONPATH=snap/NAME`;
  the editable `src/placewise/_core.abi3.so` is shared by both venvs.
- `ab.sh`: interleaved A/B runs.
- `count.sh`: per-call bound and edge counters, on an instrumented copy of the tree.
- `perfrun.sh`: profiles warm passes only, using `venv-prof` and `buildprof.sh`.

Packs: `$PACKS_C` (workidx/pre) and `$PACKS_I` (`inflated/`).

Baseline golden for master: `golden-base.jsonl.gz`, done (queries from
`workidx/golden-pre.jsonl.gz`).

## Exact next step
1. Measure b4 with `scripts/snap.sh $WT b4; scripts/ab.sh $PACKS_I near 20000 2 b3 b4`.
2. Run the golden corpus for the branch: `PYTHONPATH=$W/snap/b4 .venv/bin/python -m
   placewise.tools.golden run --packs $PACKS_I --queries-from $W/../workidx/golden-pre.jsonl.gz
   --workers 6 $W/golden-b4.jsonl.gz`.
3. Diff it against `golden-base.jsonl.gz` with `--rel-tol 0`. Expect only the `near=False`
   water `near[]` class.
4. Split the WIP into small commits.

## Left
- Shared memory (task 2): `catalog.rs` decodes columns, coordinates and string tables into the
  heap (`Coords` as f64, `Table` as `String`, `Strs.codes`). They should be read in place from
  the map (`Cow`) for inflated packs, and a decoded-cache option chosen and documented for
  compressed packs.
- Further hotspots: the parks and rivers near searches, and Python `build_results`.
- Full UC1, UC2 and UC3 measurements in both storage modes.
- A "proposed UC1 budgets" section in docs/use-cases.md.
- Docs: use-cases, the `near=False` semantics, approved-deviations.
- `--no-ff` merge with CI green, and a comment on #11.

## Update 22:15 (resumed)
- Merged master d03ecd0 (11f4605). Read string tables in place (32f3b0c); stored bands as 4-byte edges (d161661).
  Golden corpus for the branch after both, sha256 6c47bf9d…: byte for byte b4's, so both changes
  are exact.
- docs/use-cases.md: "Proposed UC1 budgets" (c92e72b), with every measurement; budgets unchanged.
- Still waiting: the maintainer's decision on the `near=False` water change; no merge to master
  until then. When it comes: an approved-deviation class (diff.py needs a `near` filter), drop
  this file, `--no-ff` merge with CI green, and the #11 comment.
- Next for memory: prebuild per-feature border trees and bands into packs (or a shared cache
  file). They are about 450 of the 842 MB a process holds.
