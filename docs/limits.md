# Limits

What placewise knowingly doesn't do, and why. Each was looked at and accepted; a limit that starts to
hurt is worth an issue. What the **data** is missing is listed in placewise-data's
[known-gaps.md](https://github.com/amolvenkataraman/placewise-data/blob/main/docs/known-gaps.md), and
each guide's "Known gaps" section has the limits of its own subject: [naming](naming.md#known-gaps),
[parks](parks.md#known-gaps), [worldviews](worldviews.md#known-gaps).

## Labels

| Limit | Why it stays | What to do |
|---|---|---|
| "Taipei, Taipei City, Taiwan" repeats itself | Dropping "City" by rule would break places where the two differ: Jilin City is not Jilin | Use `label_parts` |
| "Offshore, 15 km S of ..." is English in every language | It is a sentence, not a name, and placewise translates no sentences | Build it from `Result.water` and `Result.near` |
| Korean labels have commas, smallest place first | Korean addresses run largest first with spaces; changing it waits for someone who needs it | Use `label_parts` |

## Which packs are installed

| Limit | Why it stays | What to do |
|---|---|---|
| Mong Kok answers "Hong Kong" or "Mong Kok" as its city, depending on `world-towns` | Finer towns come with the finer pack | Install the packs `placewise data plan` lists |
| Toronto has no Chinese name without `can-names-misc` | Less common languages of a region share one pack. The plan picks it; only a hand-picked set misses it | As above |

## Search and areas

| Limit | Why it stays | What to do |
|---|---|---|
| Two places of one name and like size (Abyei, Manali) come in an order that may surprise | No source says which is better known | Pass `near`, `countries` or `admin1` |
| `lookup_area` calls a field "not uniform" near water and across PIN code borders where it may be the same | It only claims what it can prove | Look up the points you care about |
| `lookup_area` calls `admin1` "not uniform" across the world pack's old state line, even where official states run elsewhere | The old line is still in the world pack, and it only claims what it can prove | As above |
| An override hook's `area_effects` is believed | It is the caller's own statement about the caller's own code | Declare every field the hook writes |

## Clients

| Limit | Why it stays | What to do |
|---|---|---|
| Some helpers (tracks, privacy, file formats, text parsing) are in Python only | 0.3.0 shares the engine and search; helpers follow when an application needs them | |
| The Sandbox's browser tab can use about 800 MB | It is a local tool that opens a whole data release ([sandbox.md](sandbox.md)) | Close the tab |
