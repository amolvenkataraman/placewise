# Search and data: decisions for 0.3.0

Decided on 2026-12-21, before 0.3.0, because the core library is hard to change once released. These
are decisions, not yet the behaviour: until each lands, [search.md](search.md), [data.md](data.md)
and [pack-format.md](pack-format.md) describe what the code does. Names of arguments and fields here
are provisional; what they mean is not. The work is in #48's issues.

## Search

### What a caller says

- `locale`: one BCP-47 tag, the language and region names are shown in (`en-CA`, `zh-Hant-HK`).
- `languages`: the languages the user may type, in order. Defaults to the locale's language.
- Both are optional and recommended. Without them, local names and English.
- `lookup` and `find` take the same two, with the same defaults: one setting drives both.
- Every default is written in the function's signature, and how it is derived is documented, so a
  caller who wants something else can see what to change.
- Search's options are made with a builder of their own, in their own module: matching rules will
  change more often than the rest of the library.

### Which names match, and how

A query is matched against every installed name. Results get richer as packs are added, so an app
chooses what to install ([Apps choose their packs](#apps-choose-their-packs)).

| Names | Match |
|---|---|
| a place's local (native) names, English, and `languages` | exact, prefix, typos, some of a name's words |
| romanizations of a local name ("Taibei", "Xinbei") | as English: typos allowed |
| languages people commonly learn at school, for the user's language | exact |
| a query part in a script none of the user's languages use | exact, against names in that script |
| any other name | none |

- "Londres" finds London for an English user: French is taught at school in English-speaking
  countries. "Poo" doesn't find the United States by its Vai name.
- A German city typed in German is found whatever `languages` says: it is the city's local name.
- "School languages" come from a sourced table per language (for English: French, Spanish, German
  and others taught across the English-speaking countries), kept in placewise-data and shown by
  the builder as part of the defaults it derives.
- A pasted Hindi or French name can't be a typo of a Chinese query, so it matches exactly.

### Per-language rules

- Accents fold: "Zurich" finds Zürich, "Sao Paulo" São Paulo (done).
- Traditional and Simplified Chinese fold: "台北" finds 臺北 (done, CLDR's table). Rendering in the
  app's script is the app's choice.
- A Japanese user's Han query matches Chinese names exactly. Japanese old and new forms (県/縣) fold
  once a sourced table exists.
- A comma-separated part is read in its own script ("Shibuya, 東京"). A part is not split by script,
  and names in two scripts are not paired ("Paris 巴黎" is no query for one place). A name that mixes
  scripts ("台北101") matches as one name.
- search.md gets a table of every language's rules. An example corpus proves them with queries that
  break when a rule is wrong. Data changes, so it is evidence, not a complete list.

### What a result is

- A **hit**: `id`, `kind`, `score`, `point`, `bbox`, one display name for the locale and worldview,
  where it is (country, admin 1 and city as ids and display names), `disputed`, and `match`.
- `match`: the name matched as indexed, its language tag, its kind (official, alias, former,
  abbreviation, code), how (exact, prefix, typo, words), the span of the query used and the span of
  the name hit, and the pack it came from. An app shows the place in its own locale with the
  matched name as secondary text.
- No `names` or `aliases` lists: `get(id, locale=…)` gives the whole place. The first result for
  "London" was 44 KB of JSON with 424 names.
- A query equal to some of a name's words finds it ("Golan" finds the Golan Heights), below a
  whole-name match.

### The name index records each entry's language and script

Tiers need both per entry. They are added to the schema-3 name index as a section older readers
ignore, written by a data release before 0.3.0, which 0.3.0's search reads.

### What a Geocoder was made from

`Geocoder.data`, fixed when the Geocoder is made: the releases its packs come from, the packs open,
and the gaps (no names pack for a language asked for).

## Lookup

A lookup's places (country, admin 1, city ...) carry their id and name. Anything richer comes from
`get(id)`. A lookup in London was 246 KB of JSON with 2,041 names.

## Data releases and updates

### One schema, then the next

- Schema 3 doesn't change after release. A release may add packs, layers, languages and sections;
  anything else is schema 4. Every schema-3 pack works with every schema-3 reader: no release
  names a client version.
- Each release publishes `releases.json`, every release with its schema and its index. A client
  reads the newest one (GitHub: `releases/latest/download/releases.json`; a mirror:
  `<base>/releases.json`) and takes the newest release whose index it reads.
- A client gets new data until a release needs the next schema; older clients stay on the last
  release they read, which stays published. 0.1.x stays on 2026.11.1.

### Only what changed is downloaded

- A release's index is complete in itself: from that one file a client knows every pack, the
  release it was published in, its size and SHA-256.
- A pack is addressed by a path under the mirror's base, `2026.12.1/world-2026.12.1.pw`, never a
  URL. The store refuses a scheme or host, `..`, a backslash, a query or an empty segment, so every
  file is read from the same mirror whatever an index says.
- The store keeps a file whose hash it already has; readers open a set of packs from several
  releases when the index lists them together. No binary deltas: fetching a changed pack is what
  publishing them per file is for.
- The release builder starts from the previous release's index and uploads only what changed. It
  refuses a release whose index is incomplete or malformed, or names a file that isn't reachable
  from the public internet or doesn't hash to its entry, and checks again once published.

### Retired ids are redirected

Each release carries old id → new id(s). `get()` and override rules resolve a retired id and say it
was redirected. Changes are rare; the first table covers 2026.11.1 to the final 2026.12 (India's
`lgd:` ids).

As built (#54): the table is a section of the pack whose ids were retired (`retired/*`,
[pack-format.md](pack-format.md#retired-ids)), read by one resolver in the core that `get()` and
override rules call in every client. Each entry has at most one successor, or none with a note
saying why (a city with two namesakes in its state, a district no successor holds 90% of). The
table is bounded: it names the release it maps from and the last release that carries it
(`until`, a year on), and builds after that drop it, so it never accumulates. India's first: 1,773
`lgd:` ids, 1,589 with a successor, about 21 KB compressed.

### Cadence

Sources are refreshed quarterly. A wrong answer or a broken pack gets a `.N` release whenever
needed; it costs users only the packs that changed.

### Apps choose their packs

A guide says what each kind of app installs (a city lookup, a hiking app, a server), what it
weighs, what an update costs, and that search finds more with each names pack.
