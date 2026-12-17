// What placewise answers in a country, for the Sandbox's coverage overlay: a port of
// packbuild/coverage/grade.py (placewise-data's README map, coverage/map.svg) and the map's colours
// (packbuild/coverage/worldmap.py, FILLS and HATCH). It mirrors grade.py rule for rule and must
// change with it; web/sandbox/test/coverage.test.mjs checks it against grade.py's own answers over
// a trimmed 2026.11.1 report (test/coverage-fixture.json, which tests/packbuild/test_coverage_sandbox.py
// re-derives with grade.py).
//
// One level per country, from a coverage report's de facto population shares and feature counts,
// on seven steps; the first rule that holds wins (see grade.py's docstring for the full text):
//   0 No data, 1 Region only, 2 Approximate, 3 Mostly accurate, 4 Accurate, 5 Some extras,
//   6 Most extras.
//
// Pure: no DOM, no imports (Node loads it with its type stripping for the parity test).

/** A coverage report (packbuild.coverage, placewise-data's coverage/computed/<version>.json), as
 * far as this module reads it. */
export interface Report {
  keys?: Record<string, unknown>;
  worldviews: Record<string, { countries: Record<string, CountryEntry | undefined> } | undefined>;
  features?: Record<string, { attributes?: Record<string, Record<string, number[] | undefined>> } | undefined>;
}

export interface CountryEntry {
  population_share?: Record<string, number | null | undefined> | null;
  [key: string]: unknown;
}

export const THRESHOLD = 0.9; // of the country's people
export const LEVELS = [0, 1, 2, 3, 4, 5, 6] as const;
export const LABELS: Record<number, string> = {
  0: "No data",
  1: "Region only",
  2: "Approximate",
  3: "Mostly accurate",
  4: "Accurate",
  5: "Some extras",
  6: "Most extras",
};
export const MEANINGS: Record<number, string> = {
  0: "not measured, or nothing below the country",
  1: "country and state or province; no city for most people",
  2: "a city, but with known limits: the nearest point, Natural Earth state lines",
  3: "the city, town or village from municipal boundaries for 70% or more of people",
  4: "official state and city boundaries: every point answers accurately",
  5: "accurate, with 2 or 3 of the 6 extras",
  6: "accurate, with 4 or more of the 6 extras",
};
export const MOSTLY = 0.7; // of the country's people, for "Mostly accurate"
// countries whose admin 2 units are municipalities: {code: [pack layer, the units]}
export const MUNICIPAL: Record<string, [string, string]> = {
  BR: ["bra/admin2", "municípios (IBGE via COD-AB)"],
  MX: ["mex/admin2", "municipios (INEGI via COD-AB)"],
  JP: ["jpn/admin2", "shi, machi, mura and Tokyo's special wards (MLIT N03)"],
  CO: ["col/admin2", "municipios (DANE via COD-AB)"],
  AU: ["aus/admin2", "local government areas (ABS)"],
  TW: ["twn/admin2", "townships, cities and districts (NLSC)"],
  KR: ["asia/admin2", "si, gun and gu (COD-AB)"],
};
// official boundaries the engine answers from (pack/layer): states or provinces, and cities
export const OFFICIAL_ADMIN1 = ["usa/states", "can/provinces"];
export const CITY_OUTLINES = ["usa/places", "can/csd", "ind/cities"];
const PARKS = ["usa-parks", "can-parks", "eur-parks"];
export const PARK_OUTLINES = PARKS.flatMap((p) => ["national", "state", "regional"].map((t) => `${p}/parks_${t}`));
export const LOCAL_PARKS = ["usa-parks-local/parks_local", "can-parks/parks_local"];
export const POSTCODE_AREAS = ["usa-zip/zcta", "can/fsa", "ind/pincodes"];
export const PRESENT = 0.05; // of the people: less is a neighbour's metro area reaching over a border

/** An extra: ["share", key, minimum share of people] or ["features", layers]. */
export type Rule = readonly ["share", string, number] | readonly ["features", readonly string[]];

export const RULES: Record<string, Rule> = {
  "counties and districts": ["share", "admin2:*", THRESHOLD],
  "postcode areas": ["features", POSTCODE_AREAS],
  "metro areas": ["share", "metro:*", PRESENT],
  "curated regions": ["share", "region:*", PRESENT],
  "park outlines": ["features", PARK_OUTLINES],
  "city and county parks": ["features", LOCAL_PARKS],
};
export const EXTRAS: readonly string[] = Object.keys(RULES);
export const SOME = 2;
export const MOST = 4;
// in the world packs for nearly every country, so not counted
export const WORLDWIDE = ["lakes and rivers", "landmarks", "airports", "postcode points", "time zones"];

// one colour per level, worst to best (packbuild/coverage/worldmap.py FILLS), and the stripes over a
// country below the greens that has extras (HATCH)
export const FILLS: Record<number, string> = {
  0: "#d1352b",
  1: "#ef8628",
  2: "#f3c234",
  3: "#8cc3ee",
  4: "#2a5fb8",
  5: "#7fc466",
  6: "#1d6b37",
};
export const HATCH: Record<"some" | "most", string> = { some: FILLS[5], most: FILLS[6] };

export interface Grade {
  level: number;
  /** the EXTRAS the country has, in EXTRAS order */
  extras: string[];
  /** the ones it lacks (none when not measured) */
  missing: string[];
  why: string;
}

/** The grade's label ("Accurate"). */
export function label(g: Grade): string {
  return LABELS[g.level];
}

/** "most" or "some" when a level below the greens has that many extras, else null. */
export function hatch(g: Grade): "most" | "some" | null {
  if (g.level >= 5) return null;
  return g.extras.length >= MOST ? "most" : g.extras.length >= SOME ? "some" : null;
}

/** Python's round() to an integer: halves to even. */
function pyRound(x: number): number {
  const f = Math.floor(x);
  const d = x - f;
  if (d > 0.5) return f + 1;
  if (d < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}

/** How many features of `layers` the report counts in country `code`. */
export function features(doc: Report, layers: readonly string[], code: string): number {
  let n = 0;
  for (const layer of layers) {
    const attributes = doc.features?.[layer]?.attributes ?? {};
    const first = Object.values(attributes)[0] ?? {};
    const counts = first[code];
    n += counts && counts.length ? counts[0] : 0;
  }
  return n;
}

function has(doc: Report, code: string, share: Record<string, number | null | undefined>, rule: Rule): boolean {
  if (rule[0] === "share") {
    const value = share[rule[1]] || 0;
    return rule[2] ? value >= rule[2] : value > 0;
  }
  return features(doc, rule[1], code) > 0;
}

/** The Grade of country `code` in coverage report `doc`. */
export function grade(doc: Report, code: string): Grade {
  const entry = doc.worldviews.de_facto?.countries[code] ?? {};
  const share = entry.population_share;
  if (!share || Object.keys(share).length === 0 || share["admin0:*"] === undefined || share["admin0:*"] === null) {
    return { level: 0, extras: [], missing: [], why: "not measured: no population cell falls in it" };
  }
  const have = EXTRAS.filter((name) => has(doc, code, share, RULES[name]));
  const missing = EXTRAS.filter((name) => !have.includes(name));
  const city = share["locality:*"] || 0;
  if ((share["admin1:*"] || 0) < THRESHOLD) {
    return { level: 0, extras: have, missing, why: "nothing below the country for most people" };
  }
  const official = features(doc, CITY_OUTLINES, code) && features(doc, OFFICIAL_ADMIN1, code);
  if (official && city >= THRESHOLD) {
    const level = have.length >= MOST ? 6 : have.length >= SOME ? 5 : 4;
    const why = `official state and city boundaries, ${have.length} of ${EXTRAS.length} extras`;
    return { level, extras: have, missing, why };
  }
  const layer = MUNICIPAL[code]?.[0] ?? "";
  const municipal = share["admin2:*"] || 0;
  if (layer && features(doc, [layer], code) && municipal >= MOSTLY) {
    const pct = pyRound(100 * municipal);
    const why = `municipal boundaries (${layer}) give the city, town or village for ${pct}% of people`;
    return { level: 3, extras: have, missing, why };
  }
  if (city < THRESHOLD) {
    return { level: 1, extras: have, missing, why: `a city answers for only ${pyRound(100 * city)}% of people` };
  }
  if (features(doc, CITY_OUTLINES, code)) {
    return { level: 2, extras: have, missing, why: "city boundaries, but state lines are approximate" };
  }
  return {
    level: 2,
    extras: have,
    missing,
    why: "the city is the nearest GeoNames point, not a municipal boundary",
  };
}

/** {country code: Grade} over a report's de facto countries ("-", the cells no country claims,
 * left out). */
export function grades(doc: Report): Record<string, Grade> {
  const out: Record<string, Grade> = {};
  for (const code of Object.keys(doc.worldviews.de_facto?.countries ?? {})) {
    if (code !== "-") out[code] = grade(doc, code);
  }
  return out;
}

/** The deepest admin level (0 to 3) answered for THRESHOLD of the people at every level above. */
export function adminDepth(share: Record<string, number | null | undefined> | null | undefined): number {
  let level = 0;
  for (const n of [1, 2, 3]) {
    if ((share?.[`admin${n}:*`] || 0) < THRESHOLD) break;
    level = n;
  }
  return level;
}

/** The population-share keys the report measures ("admin0:*", "admin1:local", "locality:en" ...),
 * in the report's `keys` order. */
export function metricKeys(doc: Report): string[] {
  if (doc.keys) return Object.keys(doc.keys);
  const seen = new Set<string>();
  for (const entry of Object.values(doc.worldviews.de_facto?.countries ?? {})) {
    for (const k of Object.keys(entry?.population_share ?? {})) seen.add(k);
  }
  return [...seen];
}

/** The worldviews the report measures ("de_facto", "CN", ...). */
export function reportViews(doc: Report): string[] {
  return Object.keys(doc.worldviews);
}

/** {country code: share of its people} for population-share `key` under `worldview` (countries
 * without a number left out; "-" left out). */
export function shares(doc: Report, worldview: string, key: string): Record<string, number> {
  const out: Record<string, number> = {};
  const countries = doc.worldviews[worldview]?.countries ?? {};
  for (const [code, entry] of Object.entries(countries)) {
    const value = entry?.population_share?.[key];
    if (code !== "-" && typeof value === "number") out[code] = value;
  }
  return out;
}
