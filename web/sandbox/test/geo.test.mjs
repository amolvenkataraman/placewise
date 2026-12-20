// The area a click means, and the hash route (src/geo.ts, src/route.ts).
import assert from "node:assert/strict";
import { test } from "node:test";

import { parseBox, pickArea, pixels, width } from "../src/geo.ts";
import { formatHash, parseHash } from "../src/route.ts";

const france = { id: "FR", box: [42.3, -4.8, 51.1, 8.2] };
const paris = { id: "FR-75", box: [48.8, 2.2, 48.9, 2.5] };

test("a click means the smallest area that shows at this zoom", () => {
  assert.equal(pickArea([france, paris], 2).id, "FR");
  assert.equal(pickArea([france, paris], 10).id, "FR-75");
  assert.equal(pickArea([paris], 1).id, "FR-75", "the only one there is");
  assert.equal(pickArea([], 5), undefined);
});

test("boxes cross the antimeridian", () => {
  assert.equal(width([-20, 177, -15, -178]), 5);
  assert.deepEqual(pixels([0, 0, 0, 360], 0), [512, 0]);
  assert.deepEqual(parseBox("-20,177,-15,-178"), [-20, 177, -15, -178]);
  assert.equal(parseBox("1,2,3"), null);
  assert.equal(parseBox(undefined), null);
});

test("the hash carries the compared worldview", () => {
  const route = parseHash("#lat=30&lon=80&z=5&wv=IN&vs=CN");
  assert.equal(route.wv, "IN");
  assert.equal(route.vs, "CN");
  assert.equal(formatHash(route), "#lat=30.0000&lon=80.0000&z=5&wv=IN&vs=CN");
  assert.equal(parseHash("#vs=de_facto").vs, "de_facto");
  assert.equal(parseHash("#vs=<b>").vs, undefined);
});
