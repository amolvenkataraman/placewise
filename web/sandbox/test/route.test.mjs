// The hash route (src/route.ts). Node strips the types.
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatHash, parseHash } from "../src/route.ts";

test("the hash carries the compared worldview", () => {
  const route = parseHash("#lat=30&lon=80&z=5&wv=IN&vs=CN");
  assert.equal(route.wv, "IN");
  assert.equal(route.vs, "CN");
  assert.equal(formatHash(route), "#lat=30.0000&lon=80.0000&z=5&wv=IN&vs=CN");
  assert.equal(parseHash("#vs=de_facto").vs, "de_facto");
  assert.equal(parseHash("#vs=<b>").vs, undefined);
});

test("the hash carries the open point, with the map's place", () => {
  const route = parseHash("#lat=50&lon=34.5&z=6&pin=50.1234567,34.5&name=Midtown");
  assert.deepEqual(route.pin, [50.1234567, 34.5]);
  assert.equal(route.name, "Midtown");
  assert.equal(formatHash(route), "#lat=50.0000&lon=34.5000&z=6&pin=50.12346,34.5&name=Midtown");
  assert.equal(parseHash("#pin=91,0").pin, undefined); // not a point
  assert.equal(parseHash("#pin=x,1").pin, undefined);
  assert.equal(parseHash("#name=Midtown").name, undefined); // a name names a pin
});

test("the hash carries the open card: the area's id, at the point clicked", () => {
  const route = parseHash("#lat=50&lon=34.5&z=6&pin=50,34.5&card=admin1%3AUA-E");
  assert.equal(route.card, "admin1:UA-E");
  assert.equal(formatHash(route), "#lat=50.0000&lon=34.5000&z=6&pin=50,34.5&card=admin1%3AUA-E");
  assert.equal(parseHash("#card=iso:UA").card, undefined); // a card needs the point it was opened at
});

test("the hash carries the open tab, the data view and the projection, for any place", () => {
  const route = parseHash("#lat=1&lon=2&z=3&tab=data&color=depth&country=UA&proj=globe");
  assert.deepEqual([route.tab, route.color, route.country, route.proj], ["data", "depth", "UA", "globe"]);
  assert.equal(formatHash(route), "#lat=1.0000&lon=2.0000&z=3&tab=data&color=depth&country=UA&proj=globe");
  assert.equal(formatHash(parseHash("#decision=0014&proj=globe&tab=layers")), "#decision=0014&tab=layers&proj=globe");
  const odd = parseHash("#tab=nope&color=<b>&country=usa&proj=equal-earth");
  assert.deepEqual([odd.tab, odd.color, odd.country, odd.proj], [undefined, undefined, undefined, undefined]);
  assert.equal(parseHash("#proj=mercator").proj, undefined); // the default is not written
});

test("a language may be a locale, or a list to fall back along", () => {
  assert.equal(parseHash("#lang=pt-BR").lang, "pt-BR");
  assert.equal(parseHash("#lang=zh-Hant-HK,en").lang, "zh-Hant-HK,en");
  assert.equal(parseHash("#lang=fr%2C%20en").lang, "fr,en"); // spaces after commas are dropped
  assert.equal(formatHash({ wv: "de_facto", lang: "pt-BR,en" }), "#lang=pt-BR,en");
  assert.equal(parseHash("#lang=fr,<b>").lang, undefined);
  assert.equal(parseHash("#lang=local").lang, undefined);
  assert.equal(parseHash("#lang=local,en").lang, "local,en"); // local first, then English
});

test("a tab the route opens anyway is not written", () => {
  assert.equal(formatHash({ decision: "0014", tab: "decisions", wv: "RU" }), "#decision=0014&wv=RU");
  assert.equal(formatHash({ lat: 1, lon: 2, pin: [1, 2], tab: "explore", wv: "de_facto" }), "#lat=1.0000&lon=2.0000&pin=1,2");
  assert.equal(formatHash({ ql: "Kalapani", tab: "explore", wv: "de_facto" }), "#ql=Kalapani");
  assert.equal(formatHash({ lat: 1, lon: 2, tab: "explore", wv: "de_facto" }), "#lat=1.0000&lon=2.0000&tab=explore");
});
