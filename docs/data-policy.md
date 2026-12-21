# Data policy

What placewise promises about its data from 0.3.0: which releases a client reads, how often data
changes, what an update downloads, and what happens to an id that goes away. The reasons are in
[decisions-0.3.md](decisions-0.3.md#data-releases-and-updates).

This is the policy, decided ahead of the code. Until each part lands (#48's issues),
[data.md](data.md) describes what the code does today. Choosing what to install is in
[choosing-packs.md](choosing-packs.md).

## Schemas

- **Schema 3 holds until schema 4.** Once released, schema 3 does not change. A release may add
  packs, layers, languages and sections that older readers ignore; any other change is schema 4.
- **Every schema-3 pack works with every schema-3 reader.** No release names a client version.
- **A client gets new data until a release needs the next schema.** Each release publishes
  `releases.json`, listing every release with its schema and its index. A client reads the newest
  one and takes the newest release whose index it reads.
- **Older clients stay on the last release they read**, and that release stays published. placewise
  0.1.x stays on data 2026.11.1.

## Cadence

- **Quarterly:** sources are refreshed and the data is built again.
- **`.N` fixes:** a wrong answer or a broken pack gets a release such as 2026.12.1 whenever it is
  needed, not on a schedule. It changes only the packs the fix touches.

A wrong answer is filed in
[placewise-data](https://github.com/amolvenkataraman/placewise-data/issues); its
[data bug process](https://github.com/amolvenkataraman/placewise-data/blob/main/docs/data-bugs.md)
decides when a fix ships.

## Updates download only the packs that changed

- A release's index is complete in itself: every pack, the release it was published in, its size
  and its SHA-256. A pack that did not change keeps the entry it had, so its file and hash stay the
  same.
- An update downloads a pack only when its hash is one the store does not have. A `.N` fix costs
  its users only the packs it changed; a quarterly refresh, built from new sources, may change most
  of them.
- There are no binary deltas: a changed pack is downloaded whole.
- Packs from several releases are read together when the index lists them together.
- A pack is addressed by a path under the mirror's base (`2026.12.1/world-2026.12.1.pw`), never a
  URL, so every file comes from the mirror you chose, whatever an index says. Every file is checked
  against its SHA-256.

## Retired ids are redirected

An id that a release retires, because a source renumbered, split or merged places, is not simply
gone. Each release carries a table of old id to new id or ids. `get()` and override rules resolve a
retired id and say that it was redirected, so a stored id keeps working and the answer shows that
it moved.

Retirements are rare. The first table covers 2026.11.1 to the final 2026.12 release: India's `lgd:`
ids.
