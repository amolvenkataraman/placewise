# Reviewing the decision register in the Sandbox

placewise-data's [decision register](https://github.com/amolvenkataraman/placewise-data/tree/main/decisions)
holds one entry per contested name or assignment. Each entry has a `focus` (a point and a zoom) and
the `views` whose answer it fixes. The Sandbox (#26) walks through the entries on the map, so each
one can be approved by looking at the region it is about.

The Sandbox is read-only. Approving an entry is still a git edit in placewise-data: set `status`,
`approved` and `approved_by` in the entry's front matter, then regenerate `decisions/index.json`
with `scripts/decisions_index.py` (see `decisions/README.md` there).

## Start it

From a placewise checkout with placewise-data cloned next to it (`../placewise-data`):

```sh
(cd web && pnpm install && pnpm build)   # once, and after web/ changes
placewise sandbox
```

Then open <http://127.0.0.1:8771/#decision=0001>.

`placewise sandbox` serves the register from the first of these that is set:

1. `--decisions DIR`;
2. `$PLACEWISE_DECISIONS`;
3. `../placewise-data/decisions` next to the source checkout, when it has an `index.json`.

Without a register, the map still works, and the Decisions panel says how to point it at one. Pass
`--packs DIR` to review against a particular data release, for example the 2026.11.1 packs:
`placewise sandbox --packs ~/placewise-packs/2026.11.1 --decisions ../placewise-data/decisions`.

## What the page shows

- **Decisions panel.** Every entry, with its id, title, status and default label. Entries listed
  under "Needs a closer look" in `INDEX.md` have a red mark.
- **`#decision=<id>`.** The map flies to the entry's focus, with a pin on the focus point. The
  panel shows the entry, with a table above it: one row per code in `views`. Each row gives the
  register's expected label for that view (`label` or `view_labels`), then what the engine answers
  for the focus point under that view: the label, country, admin-1 and disputed area. The answers
  are looked up live, so they show what the served packs do today, not what the entry proposes.
  A difference between the two columns is what the entry changes.
- **Prev / Next** (keys `p` and `n`) step through the register in index order. **All decisions**
  goes back to the list.
- **Worldview.** The selector, or a view's button in the table, repaints the disputed areas for
  that view and is kept in the URL: `#decision=0014&wv=RU`. Clicks on the map are looked up under
  it.
- **`#lat=..&lon=..&z=..`** (with `&wv=` if wanted) opens a place. The URL follows the map as you
  pan, so it can be copied.

Links between entries open in the Sandbox. Other relative links go to placewise-data on GitHub.

## The map (interim)

Until the wasm engine emits vector tiles (#17, [sandbox-rendering.md](sandbox-rendering.md)), the
server makes GeoJSON of three layers from the served packs and serves it under `/interim/geojson/`:

- countries, simplified to 1 km;
- admin-1, simplified to 2 km;
- the disputed areas (`worldviews`), simplified to 100 m.

The first request takes about ten seconds, so `placewise sandbox` builds the layers in the
background as it starts. There are no labels on the map yet (no bundled glyphs) and no water layers.

Disputed areas are tinted, hatched and outlined with a dashed line. Under a worldview, an area is
**green** when that view gives it to the same country as `de_facto`, and **red** when it gives it to
another country. The colour comes from Natural Earth's `adm0_a3_<view>` columns in the pack. It is
not the engine's answer, which the per-view table shows. Very small areas, such as the Spratly and
Paracel reefs, show as coloured dots.

## The smoke test

`web/sandbox/e2e/decisions.spec.ts` opens `#decision=0014` and checks the entry, the per-view table,
prev/next and the worldview in the URL. CI runs it (the `web` job) against a synthetic pack and the
test register in `tests/service/sandbox/decisions/`, and the test answers the lookups itself. To run
it against real data, start `placewise sandbox` with real packs and the register, then:

```sh
cd web/sandbox
pnpm exec playwright install chromium-headless-shell   # once
SANDBOX_URL=http://127.0.0.1:8771 pnpm smoke
```
