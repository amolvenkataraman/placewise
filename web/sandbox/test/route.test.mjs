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
