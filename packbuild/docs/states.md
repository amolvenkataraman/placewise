# Official states, country by country

`packbuild/state_borders` turns a country's official borders into its first level: the states,
provinces, prefectures or départements a lookup answers as `admin1`
([docs/naming.md](../../docs/naming.md#official-states)). Each is the union of the units that name the
country's towns ([municipal.md](municipal.md)), so a point's town and state can't contradict each other.
What differs between countries is in one record each, `packbuild/state_records/<ISO3>.json`.

```
export MUNICIPAL_PACKS=<folder of the published packs, with index-v3.json>
S="python -m packbuild.state_borders"

$S draft TUR                     # gives each state the world pack's admin1 it overlaps; lists the rest
$S validate                      # form, licence and upstream, as a town record's
$S build TUR --out <folder>      # tur-states-2026.12.2.pw
$S check TUR --built <folder>    # who changes state, and what GeoNames says
```

The cache, the people (GHS-POP) and the dependencies are those of the town borders.

## The record

| Key | |
|---|---|
| `source` | the units' publisher: `id`, `licence`, `upstream`, `date`, under the same licence rules as a town record |
| `units` | the unit layer, as in the country's town record, with its `level` |
| `filter` | units left out, as in a town record (`drop`: Germany's water areas) |
| `state` | how a unit says its state: `column`, and `matches` with one group for a code inside it; or `within`, a layer of the publisher's states or provinces, for units that carry no code (each goes to the one holding most of it) |
| `moves` | units a newer law gives to another state: `units` (id prefixes), `to`, `why` |
| `left_out` | states not built, and why: the world pack's outline stands there |
| `replaced` | `ids` of the world pack's `admin1`s that no longer exist, and `why`: beside the border, where Natural Earth's outline runs outside the file's, the nearest state answers and not the old one |
| `states` | per code the `id`, and where useful `name`, `names`, `type`; `why` where most of its people were elsewhere before |
| `contested`, `known_limits` | what a reader must know |

**Which id.** The world pack's `admin1` id where it is the same state, as then the answer keeps its codes
and every language. The overlap proposes it, **a person checks it by name**: of Vietnam's mergers of
2025, Bắc Ninh overlaps the old Bắc Giang most. A state the world pack lacks takes its ISO 3166-2 code
(`iso:ID-PS`). Where the world pack has the state under a wrong name (iso:VN-66 is "Red River Delta"), the
unit keeps an id of its own (its publisher's code: `rpe:obcina:92` for Podčetrtek, which the world pack calls by its
neighbour's name in Slovene) until that is corrected, so that no answer shows the wrong name. Look at the answers in
the country's own languages, as the wrong name may be only there. A unit with an id of its own answers `name` in every
language; `names` are for search.

**The current, official division wins.** Units keep their borders for longer than provinces do, so an
older file still gives today's provinces when its units are put together as today's law does
(Indonesia's four provinces of 2022). Where that can't be done, leave the state out.

**Whose borders.** The upstream has to be the country's own authority. A copy by an aid agency (Malaysia's
is UNHCR's, Pakistan's WFP's, Singapore's UNICEF's) isn't built, nor one whose provenance is flagged
(Morocco) or OpenStreetMap's (Hungary).

**Contested ground is not decided here.** The engine leaves every disputed area, and every admin1 the
worldview tables have entries about, to them, whatever a file says. List what the file claims.

## The check

`check` asks the engine twice, with the world pack alone and with the new one:

- **Who changes state**: the people of every 500 m cell whose `admin1` differs, by border, most first, with a
  point to look at. This is what catches a wrong line. On data 2026.12.1 it finds 649,000 people of
  Tuzla in Kocaeli, a million of Gwangju in South Jeolla, a million of Mexico City in the State of Mexico.
- **What GeoNames says**: the first-level division GeoNames files each city under, a source of its own.
  With the right borders far fewer cities disagree (72 of Türkiye's before, 14 after); what is left is a
  city on the country's border, or GeoNames' own mistake. It says nothing where GeoNames' first level is
  another one than ours (the Philippines' regions).

- **Who is answered an admin 1 that is none of the states**: one left out (Sardinia's), or an old one missing
  from `replaced`.
- **Who is in no official state**: the people outside every outline of the pack, where the old line still
  answers. A coast's cells are normal; a town's worth inland is ground the build lost. The build itself
  refuses a unit or a state that comes out smaller than the outlines it was made of.

`packbuild.quality` asks the second question of a whole release (`state-line`).
