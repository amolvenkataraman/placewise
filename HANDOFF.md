# Handoff: OpenStreetMap -sa packs (placewise-data#10), halted for network maintenance

## Branches
- placewise `osm-sa` (pushed; head fd0f7a4 + this WIP handoff commit). CI run 49901765043 on fd0f7a4: **all green**.
- placewise-data: merged to `main` (943bf7d, "closes #10"); #10 is closed. Nothing left there.

## Done
- Packs (schema 3, local only, never published): $S=/var/mnt/scratch/dev/placewise-packs/work-sa
  - `$S/packs/{chn,ind,rus,dza,world-country}-sa-2026.12` and `$S/packs/pw/*.pw`, 37.9 MB, 13 countries. All complete, none half-written.
  - Plan: 202 of 800 assets (197 without -sa), in `$S/plan` and `$S/plan-nosa`.
- Engine: `Result.admin3`, `ind-sa` admin2 over `ind`'s, and `sources["licence"]`. Opt-in via `data.share_alike` in Python, the CLI, the Rust store and npm.
- Golden:
  - Default off, with -sa packs present: byte-identical to master (sha 1f2a91a8).
  - Opted in: 129,141 queries differ. Categories are in `$S/golden/diff.txt` and research/osm-sa-study.md.
- Coverage:
  - admin2 people: 94.5% without -sa, 98.5% with.
  - admin3 people: 0.8% without, 37.9% with.
- Docs: docs/share-alike.md, README, packbuild/README.md, pack-planning.md, CHANGELOG and ATTRIBUTION.md. The decision is recorded in placewise-data research/osm-sa-study.md.

## Left
1. **Merge osm-sa into master.** master has since moved (da580ea, world-admin-curve), so the green CI no longer covers the merge.
   - Next step: `git fetch origin && git merge --no-ff origin/master` into osm-sa (CHANGELOG conflicts so far were always both-sides-keep).
   - Then run ruff, pytest, `cargo test`/`clippy`, and `python -m placewise.tools.reference --check`, and push osm-sa.
   - Wait for CI to go green (`gh run view`; poll sparingly, because the API rate limit is shared).
   - Then on a detached `origin/master`: `git merge --no-ff osm-sa -m "Merge osm-sa: ..."` and `git push origin HEAD:master`. Never force-push.
2. **Issue comments, after the master push.**
   - Drafts are in `$S/issues/`: `data10.md` (comment on the closed placewise-data#10), `i25.md` (comment, then close #25), `i24.md` (comment, keep #24 open).
   - #24 stays open for: e2e boundary points (Shenzhen–HK, Zhuhai–Macao, default and CN views), and re-checking the TW-view note after 0051.
3. **Final report.**

## Half-done
None. Every background run (golden, coverage, CI watchers) has finished or been stopped.
