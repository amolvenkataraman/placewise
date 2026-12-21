# Choosing packs

What three kinds of app install, what that weighs, and what keeping it current costs. Sizes are to
download, from data 2026.12.1 ([data.md](data.md#which-packs-there-are) lists every pack).
`placewise data plan` prints the exact set and its size before anything is fetched, and `placewise
data install` takes the same options:

```
placewise data plan --regions CA --languages fr --kinds base,country,parks,water
```

`--regions` takes ISO codes, `*` for everywhere, or `--bbox S,W,N,E`. `--kinds` takes `base`,
`admin`, `country`, `postal`, `parks`, `water`, `notable` and `towns`; the default is `base,country`.
[pack-planning.md](pack-planning.md#contract) says how the set is chosen.

## A city lookup

An app that names the city, state and country of a point.

| Install | Size | What it answers |
|---|---|---|
| `world` | 38 MB | countries, states, 172,000 cities, airports, time zones, worldviews, search |
| `world` and the country packs of the countries you serve | `usa` 41 MB, `can` 45 MB, `ind` 33 MB, most others 2 to 7 MB | the city as the country's own data draws it, with its county or district and metro area |
| `world-admin` alone | 8 MB | countries and states only; small enough to bundle in a phone app ([pack-format.md](pack-format.md#world-admin)) |

`world` is always needed (or `world-admin` in its place). Auto mode's default fetches a country pack
the first time a lookup falls in that country ([data.md](data.md#auto-mode)); that tells the
download host which country was looked up. Add `postal` for postcodes: `usa-zip` is 30 MB, the
other postcode packs 2 to 7 MB.

## A hiking app

An app that names where a trail or a photo is: the park, the lake or river, the nearest town.

```
placewise data install --regions CA --kinds base,country,parks,water
```

That is `world`, the country pack, its parks and `world-water` (28 MB, every sea, river and lake of
10 km² and more). Parks are outlines in the US (`usa-parks` 31 MB, `usa-parks-local` 26 MB for city
and county parks) and Canada (`can-parks` 9 MB), and points elsewhere (`world-parks`, 1 MB). For
Canada this comes to about 121 MB; `plan` gives the exact figure. A phone app may ask for a `--bbox`
around its area instead of a whole country. Elsewhere, add `towns` for town outlines (`world-towns`,
6 MB); it has none in the US, Canada or India, whose country packs already draw their towns.

## A server

`placewise serve` answering many clients, anywhere ([self-hosting.md](self-hosting.md)).

```
placewise data install --regions '*' --kinds base,country,postal,parks,water,notable,towns
placewise data mode locked
```

In the 2026.12 release this downloads about 445 MB of location packs: the plan's 729 MB less its
names packs, the default-off share-alike `-sa` packs (37.9 MB) and `world-admin` (8 MB, kind
`admin`, which this command does not ask for); `plan` gives the exact figure. It installs no
names packs, because it asks for no language: add `--languages` with the languages your clients
search in (for example `--languages fr,de,ja`) and their names packs come too, mostly under 1 MB
each; the names packs of every language came to 236 MB
([pack-planning.md](pack-planning.md#the-202612-plan)). Install as an admin step and run in
`locked` mode, so nothing downloads at runtime. Keep the packs `inflated` (about four times the
disk) so processes share their memory and start faster ([data.md](data.md#storage)).

## What an update costs

`placewise data update` fetches newer packs; it is never automatic and never deletes the old ones
(`placewise data prune` does). Under the [data policy](data-policy.md), from 0.3.0:

- a `.N` fix downloads only the packs it changed;
- a quarterly refresh is built from new sources, and may change most of what you have, so budget
  for close to your whole install;
- a release that needs a newer placewise than yours is not offered: you stay on the last release
  your version reads.

## Search finds more with each names pack

The `world` pack's search index holds its places' local names, their English names, and the other
names its sources give them: "Москва" finds Moscow, "Bruxelles" Brussels. A names pack adds a
language's names for the places of one pack, with a search index of their own, so a query in that
language finds the place by those names too, ranked with the rest ([search.md](search.md#names-packs)).
Without the pack, a query in that language finds only the names the location pack already has.

Names packs are mostly under 1 MB each. Ask for a language (`--languages fr`, `languages=["fr"]` or
`names.languages`) and its names packs come with the packs you install; in auto mode they are
fetched when first asked for. [naming.md](naming.md#names-in-local-languages) says which name a
lookup shows.
