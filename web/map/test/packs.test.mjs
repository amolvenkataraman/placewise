// Which packs the map asks for and keeps open (src/packs.ts). Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";

import { AHEAD_LIMIT, KEPT_LIMIT, REGIONAL_LIMIT, ahead, attached, bytes, isRegional, namesPacks, packTitle, wanted } from "../src/packs.ts";

const pack = (kind, covers, more = {}) => ({ kind, covers, requires: [], size: 1, layers: [], sources: [], languages: [], share_alike: false, ...more });
const catalog = {
  "world-admin": pack("admin", ["*"]),
  world: pack("base", ["*"]),
  "world-water": pack("water", ["*"]),
  "world-parks": pack("parks", ["*"]),
  "world-towns": pack("towns", ["*"], { requires: ["world"] }),
  "western-europe": pack("country", ["FR", "DE", "BE"]),
  "western-europe-postal": pack("postal", ["FR", "DE"]),
  usa: pack("country", ["US"]),
  "usa-zip": pack("postal", ["US"], { requires: ["usa"] }),
  "usa-parks": pack("parks", ["US"]),
  "usa-parks-local": pack("parks", ["US"], { requires: ["usa-parks"] }),
  "rus-sa": pack("country", ["RU"], { requires: ["world"], share_alike: true }),
  "world-names-fr": pack("names", [], { languages: ["fr"], requires: ["world"] }),
  "world-names-zh": pack("names", [], { languages: ["zh"], requires: ["world"] }),
  "usa-names-misc": pack("names", [], { languages: ["fr", "nv"], requires: ["usa"] }),
  mine: pack("other", null),
};
const wish = { zoom: 3, countries: [], always: [], parks: true, postal: false, towns: false, notable: false, language: "local" };
const all = () => true;
const regional = (names) => names.filter((n) => isRegional(catalog[n]));

test("far out, only the base packs and ones of unknown reach", () => {
  assert.deepEqual(wanted(catalog, { ...wish, countries: ["FR", "US"] }, all).sort(), ["mine", "world", "world-admin", "world-water"]);
});

test("from zoom 5 the countries in view bring their pack, from 7 their parks, with what they require", () => {
  const at5 = wanted(catalog, { ...wish, zoom: 5, countries: ["US", "FR"] }, all);
  assert.deepEqual(regional(at5), ["usa", "western-europe"]);
  const at7 = wanted(catalog, { ...wish, zoom: 7, countries: ["US"] }, all);
  assert.deepEqual(regional(at7), ["usa", "usa-parks", "usa-parks-local"]);
  assert.ok(at7.includes("world-parks"));
  assert.ok(!wanted(catalog, { ...wish, zoom: 7, countries: ["US"], parks: false }, all).includes("usa-parks"));
});

test("a zoom band early, the packs of the countries in view are fetched ahead, not wanted", () => {
  const at3 = { ...wish, zoom: 3, countries: ["US", "FR"] };
  assert.deepEqual(ahead(catalog, at3, all), ["usa", "western-europe"]);
  assert.deepEqual(regional(wanted(catalog, at3, all)), []); // not opened yet
  assert.deepEqual(ahead(catalog, { ...wish, zoom: 2.9, countries: ["US"] }, all), []);
  // at 5 the countries are wanted, and their parks come ahead; postcodes only when their layer is on
  assert.deepEqual(ahead(catalog, { ...wish, zoom: 5, countries: ["US"] }, all), ["usa-parks", "usa-parks-local"]);
  assert.deepEqual(ahead(catalog, { ...wish, zoom: 5, countries: ["US"], parks: false }, all), []);
  assert.deepEqual(ahead(catalog, { ...wish, zoom: 3, countries: ["US"], postal: true }, all), ["usa", "usa-zip"]);
  // what is wanted already is not ahead, nor what isn't served
  assert.deepEqual(ahead(catalog, { ...wish, zoom: 3, countries: ["US"], always: ["US"] }, all), []);
  assert.deepEqual(ahead(catalog, { ...wish, zoom: 3, countries: ["RU", "US"] }, (n) => n !== "rus-sa"), ["usa"]);
});

test("at most AHEAD_LIMIT packs are fetched ahead, the middle country's first", () => {
  const many = Object.fromEntries(["A", "B", "C", "D", "E", "F"].map((c) => [`p${c}`, { ...catalog.usa, covers: [c] }]));
  const got = ahead({ ...catalog, ...many }, { ...wish, zoom: 4, countries: ["F", "E", "D", "C", "B", "A"] }, all);
  assert.equal(got.length, AHEAD_LIMIT);
  assert.equal(got[0], "pF");
});

test("postcodes and towns load when their layer is on, an open answer's country at any zoom", () => {
  const postal = wanted(catalog, { ...wish, zoom: 5, countries: ["US"], postal: true }, all);
  assert.deepEqual(regional(postal), ["usa", "usa-zip"]);
  assert.ok(wanted(catalog, { ...wish, towns: true }, all).includes("world-towns"));
  assert.deepEqual(regional(wanted(catalog, { ...wish, always: ["FR"] }, all)), ["western-europe"]);
});

test("a pack the Sandbox doesn't serve is never wanted", () => {
  const got = wanted(catalog, { ...wish, zoom: 5, countries: ["RU"] }, (n) => !catalog[n].share_alike);
  assert.deepEqual(regional(got), []);
});

test("names packs follow the language, a script's falls back to its language's", () => {
  assert.deepEqual(namesPacks(catalog, "fr", ["world"]), ["world-names-fr"]);
  assert.deepEqual(namesPacks(catalog, "zh-Hans", ["world"]), ["world-names-zh"]);
  assert.deepEqual(namesPacks(catalog, "local", ["world"]), []);
  // and only for the packs the map uses: another country's names are no use here
  assert.deepEqual(namesPacks(catalog, "fr", ["world", "usa"]), ["usa-names-misc", "world-names-fr"]);
  assert.deepEqual(wanted(catalog, { ...wish, language: "fr" }, all).filter((n) => n.includes("names")), ["world-names-fr"]);
});

test("open regional packs stay while there is room, the last used longest", () => {
  const many = { world: catalog.world };
  for (let i = 0; i < 20; i++) many[`c${i}`] = pack("country", [`C${i}`]);
  const open = Array.from({ length: 12 }, (_, i) => `c${i}`); // c0 used last
  const next = attached(many, ["world", "c15", "c16"], all, open);
  assert.deepEqual(next, ["world", "c0", "c1", "c15", "c16", "c2", "c3"]);
  assert.equal(next.filter((n) => isRegional(many[n])).length, KEPT_LIMIT);
  // what the map wants stays, up to its own limit
  const wide = wanted(many, { ...wish, zoom: 6, countries: Array.from({ length: 20 }, (_, i) => `C${i}`) }, all);
  assert.equal(attached(many, wide, all, open).filter((n) => isRegional(many[n])).length, REGIONAL_LIMIT);
});

test("a pack waits for the ones it requires, and leaves with them", () => {
  const notUsa = (n) => n !== "usa";
  assert.ok(!attached(catalog, ["world", "usa", "usa-zip"], notUsa, []).includes("usa-zip"));
  assert.deepEqual(attached(catalog, ["world", "usa", "usa-zip"], all, []), ["world", "usa", "usa-zip"]);
  assert.deepEqual(attached(catalog, ["world"], all, ["world-names-fr"]), ["world"]);
});

test("packs have names for people", () => {
  const country = (c) => ({ US: "United States", RU: "Russia" })[c] ?? c;
  const title = (name) => packTitle(name, catalog[name], country);
  assert.equal(title("western-europe"), "Western Europe");
  assert.equal(title("western-europe-postal"), "Western Europe postcodes");
  assert.equal(title("usa-zip"), "United States postcodes");
  assert.equal(title("usa-parks-local"), "United States local parks");
  assert.equal(title("rus-sa"), "Russia (OpenStreetMap)");
  assert.equal(title("world-names-fr"), "Names in French");
  assert.equal(bytes(3_140_000), "3.1 MB");
  assert.equal(bytes(640), "1 KB");
  assert.equal(bytes(0), "0 KB"); // nothing is not "1 KB"
});

test("a list of languages wants the names packs of each, in its order", () => {
  assert.deepEqual(namesPacks(catalog, "zh-Hant-HK,fr", ["world"]), ["world-names-zh", "world-names-fr"]);
  assert.deepEqual(namesPacks(catalog, "local,fr", ["world"]), ["world-names-fr"]);
  assert.deepEqual(namesPacks(catalog, "fr,fr-CA", ["world"]), ["world-names-fr"]);
});
