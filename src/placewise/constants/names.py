"""The name index packs carry for forward search (docs/pack-format-schema2.md, "Name index")."""

NAMES_DIR = "names"  # reserved layer directory: no layer may be called this
NAMES_JSON = "names.json"
NAMES_FORMAT = 1  # the layout of names/ this code reads and writes
# key forms (names.json "keys"; absent: latin1): docs/search.md, "Keys"
KEYS_LATIN1 = "latin1"  # NFKD, marks dropped, lower case: every pack before #14
KEYS_MULTI = "nfkc1"  # NFKC, full case folding, Han variant folding: packs with names tables
KEY_FORMS = (KEYS_LATIN1, KEYS_MULTI)
INSIDE_DIR = "inside"  # names/inside/<layer>.npy: a point inside each polygon feature
# the fuzzy trigram postings, packed (optional: readers without them build them in memory)
TRIGRAM_CODES = "trigram_codes.npy"
TRIGRAM_START = "trigram_start.npy"
TRIGRAM_COUNTS = "trigram_counts.npy"
TRIGRAM_REPEATS = "trigram_repeats.npy"
TRIGRAM_POSTINGS = "trigram_postings.bin"
# decoded postings of at least TRIGRAM_KEEP_MIN keys stay in memory, the oldest dropped first once
# they hold more than TRIGRAM_KEEP_TOTAL keys (8 bytes each) per pack
TRIGRAM_KEEP_MIN = 2_000
TRIGRAM_KEEP_TOTAL = 500_000
TRIGRAM_FILES = (TRIGRAM_CODES, TRIGRAM_START, TRIGRAM_COUNTS, TRIGRAM_REPEATS, TRIGRAM_POSTINGS)
# each entry's languages and script (docs/pack-format.md, "Each entry's languages and script"),
# optional: readers that don't know them ignore them, and an index written before them has none
LANG = "lang"  # per entry: its language set, an index into the sets (u2, or u4 past LANG_SETS_U2)
LANG_SETS = "lang_sets"  # every set's languages, indexes into names.json "langs", each set ascending
LANG_SETS_START = "lang_sets.start"  # set s is lang_sets[start[s]:start[s + 1]] (u4)
SCRIPT = "script"  # per entry: its key's script, an index into names.json "scripts" (u1)
LANG_SECTIONS = (LANG, LANG_SETS, LANG_SETS_START, SCRIPT)
LANG_SETS_U2 = 1 << 16  # `lang` is u2 while there are fewer sets than this
UND = "und"  # a name no source gives the language of; a code has no language (its set is empty)

# what an entry's text is to its feature; an entry's name_kind is its index here
NAME_KINDS = ("official", "alias", "former", "abbreviation", "code")
OFFICIAL, ALIAS, FORMER, ABBREVIATION, CODE = range(len(NAME_KINDS))
CODE_KIND = NAME_KINDS[CODE]

# placewise.model.PlaceKind values (tests keep the two in step); an entry's kind is its index here
PLACE_KINDS = (
    "country",
    "admin1",
    "admin2",
    "locality",
    "sublocality",
    "borough",
    "region",
    "postal_code",
    "park",
    "water",
    "airport",
    "university",
    "building",
    "station",
    "peak",
    "island",
    "beach",
    "trail",
    "highway",
    "landmark",
    "ski_area",
    "viewpoint",
    "timezone",
    "custom",
    "admin3",  # appended: an entry's kind is its index, so existing indexes never move
)

# fuzzy matching: keys share padded character trigrams with the query; a key is a candidate when
# it shares at least this fraction of the query's distinct trigrams (and at least one)
FUZZY_MIN_SHARED = 0.4
# ...the best this many candidates by trigram overlap get the edit-distance check
FUZZY_EDIT_POOL = 64
# ...and a key further than this many edits (per character of the longer string) is dropped
FUZZY_MAX_EDIT_RATIO = 0.34

# radius of a point feature without a radius column, from its population (a disc of
# POINT_DENSITY_PER_KM2 people per km², clamped), else POINT_DEFAULT_RADIUS_KM
POINT_DENSITY_PER_KM2 = 2_000.0
POINT_MIN_RADIUS_KM = 0.5
POINT_MAX_RADIUS_KM = 40.0
POINT_DEFAULT_RADIUS_KM = 1.0
