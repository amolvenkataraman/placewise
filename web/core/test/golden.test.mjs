// The wasm engine against the native one and the Python golden corpus (#17, #13), over real packs.
//
//   PLACEWISE_PACKS        directory of <name>-<version> packs, schema-2 directories or schema-3
//                          <name>-<version>.pw files (required; without it every test skips)
//   PLACEWISE_GOLDEN       a golden corpus (python -m placewise.tools.golden run) whose lookups are
//                          asked again here; at least 10,000 of them
//   PLACEWISE_CANON_BIN    the native placewise-canon binary: answers the same lookups natively
//   PLACEWISE_COUNTRY_NAMES  optional JSON list of the countries layer's names per row (the
//                          engine has the Python package's ISO short names without it)
//   PLACEWISE_CANON_OUT    where to write this platform's canonical hash (docs/determinism.md)
//   PLACEWISE_CANON_UNIFORM  uniform points of the canonical corpus (default 20,000)
//
// The packs are read through the range callback (the path a browser takes), from files.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { closeSync, existsSync, fstatSync, mkdtempSync, openSync, readFileSync, readSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";

import { init, openPacks } from "../dist/index.js";

const PACKS = process.env.PLACEWISE_PACKS;
const skip = PACKS ? false : "PLACEWISE_PACKS is not set";
const MIN_POINTS = 10_000;
const FIELDS = ["country", "admin1", "admin2", "city", "locality", "sublocality", "borough", "postal", "admin3"];

/** The newest <name>-<version> of each pack name, the world pack first and the rest by name. */
function packDirs(root) {
  const newest = new Map();
  for (const dir of readdirSync(root).sort()) {
    const m = /^(.+?)-(\d.*?)(\.pw)?$/.exec(dir);
    if (!m || !(m[3] || existsSync(join(root, dir, "pack.json")))) continue;
    if (!newest.has(m[1]) || dir > newest.get(m[1])) newest.set(m[1], dir);
  }
  assert.ok(newest.has("world"), `no world pack in ${root}`);
  const names = [...newest.keys()].filter((n) => n !== "world").sort();
  return ["world", ...names].map((n) => join(root, newest.get(n)));
}

/** A pack read in ranges from its files, as a browser reads it over HTTP. */
function rangedPack(dir) {
  if (dir.endsWith(".pw")) {
    const fd = openSync(dir, "r");
    const pwSize = fstatSync(fd).size;
    return {
      pwSize,
      readPw(offset, length) {
        const out = new Uint8Array(length);
        let done = 0;
        while (done < length) {
          const n = readSync(fd, out, done, length - done, offset + done);
          if (n === 0) throw new Error(`${dir}: short read`);
          done += n;
        }
        return out;
      },
      close: () => closeSync(fd),
    };
  }
  const fds = new Map();
  return {
    packJson: readFileSync(join(dir, "pack.json")),
    read(path, offset, length) {
      if (!fds.has(path)) fds.set(path, openSync(join(dir, path), "r"));
      const out = new Uint8Array(length);
      let done = 0;
      while (done < length) {
        const n = readSync(fds.get(path), out, done, length - done, offset + done);
        if (n === 0) throw new Error(`${path}: short read`);
        done += n;
      }
      return out;
    },
    close: () => fds.forEach((fd) => closeSync(fd)),
  };
}

let engine;
async function open() {
  if (engine) return engine;
  const wasm = readFileSync(fileURLToPath(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url)));
  await init(wasm);
  const names = process.env.PLACEWISE_COUNTRY_NAMES;
  const countryNames = names ? JSON.parse(readFileSync(names, "utf8")) : [];
  const started = performance.now();
  engine = await openPacks(packDirs(PACKS).map(rangedPack), { countryNames });
  const opened = performance.now();
  await engine.lookup(48.8566, 2.3522);
  console.log(`opened in ${(opened - started).toFixed(0)} ms; first lookup ${(performance.now() - opened).toFixed(0)} ms`);
  return engine;
}

/** The golden corpus's lookups: [{q, r}], errors left out. */
function goldenLookups() {
  const lines = gunzipSync(readFileSync(process.env.PLACEWISE_GOLDEN)).toString("utf8").split("\n");
  const out = [];
  for (const line of lines.slice(1)) {
    if (!line) continue;
    const rec = JSON.parse(line);
    if ((rec.q.op === "lookup" || rec.q.op === "lookup_many") && !rec.r.error) out.push(rec);
  }
  return out;
}

const optionsOf = (q) => ({ worldview: q.worldview ? [q.worldview].flat() : ["de_facto"], near: q.near ?? true });

/** Answer every record's query with the wasm engine, batched by options. */
async function answerAll(e, records) {
  const groups = new Map();
  records.forEach((rec, i) => {
    const key = JSON.stringify(optionsOf(rec.q));
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(i);
  });
  const answers = new Array(records.length);
  for (const [key, idx] of groups) {
    for (let s = 0; s < idx.length; s += 2000) {
      const part = idx.slice(s, s + 2000);
      const found = await e.lookupMany(
        part.map((i) => records[i].q.lat),
        part.map((i) => records[i].q.lon),
        JSON.parse(key),
      );
      part.forEach((i, k) => (answers[i] = found[k]));
    }
  }
  return answers;
}

/** A Place as the corpus has it: without the layer row it names, and without the `names` list, which
 * the corpus leaves out for its size (placewise.tools.golden.run). */
const plain = (p) => {
  if (p == null) return null;
  const { layer, row, make, names, ...rest } = p;
  return canonical(rest);
};
const canonical = (v) =>
  Array.isArray(v)
    ? v.map(canonical)
    : v && typeof v === "object"
      ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, canonical(v[k])]))
      : v;
const samePlace = (a, b) => JSON.stringify(plain(a)) === JSON.stringify(plain(b));

const close = (a, b) => (a === b) || (a != null && b != null && Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a)));
const sortedEntries = (o) => JSON.stringify(Object.entries(o ?? {}).sort());

/** What differs between the wasm answer and the Python one, on what both compute. */
function differences(w, py) {
  const out = [];
  if (w.label !== py.label) out.push("label");
  if ((w.tz ?? null) !== (py.tz ?? null)) out.push("tz");
  for (const f of FIELDS) {
    if (!samePlace(w[f], py[f])) out.push(f);
  }
  if (sortedEntries(w.sources) !== sortedEntries(py.sources)) out.push("sources");
  const near = (r) => (r.near ?? []).map((n) => n.place.id);
  if (JSON.stringify(near(w)) !== JSON.stringify(near(py))) out.push("near");
  else if (!(w.near ?? []).every((n, i) => close(n.distance_km, py.near[i].distance_km))) out.push("near.distance_km");
  else if (!(w.near ?? []).every((n, i) => samePlace(n.place, py.near[i].place))) out.push("near.place");
  for (const f of ["airport", "water"]) {
    if (!samePlace(w[f]?.place, py[f]?.place) || (w[f]?.relation ?? null) !== (py[f]?.relation ?? null)) out.push(f);
  }
  const rel = (m) => JSON.stringify(Object.entries(m ?? {}).map(([k, v]) => [k, v.relation]).sort());
  if (rel(w.matches) !== rel(py.matches)) out.push("matches");
  const d = (x) => (x ? [x.name, x.applied_view, x.administered_by ?? null, [...(x.claimants ?? [])].sort(), x.decision ?? null] : null);
  if (JSON.stringify(d(w.disputed)) !== JSON.stringify(d(py.disputed))) out.push("disputed");
  for (const f of ["regions", "within"]) {
    if (JSON.stringify((w[f] ?? []).map(plain)) !== JSON.stringify((py[f] ?? []).map(plain))) out.push(f);
  }
  return out;
}

const overridden = (r) => Object.values(r.sources ?? {}).some((s) => String(s).startsWith("override"));

test("the canonical corpus hash, for docs/determinism.md", { skip }, async () => {
  const e = await open();
  const uniform = Number(process.env.PLACEWISE_CANON_UNIFORM ?? 20_000);
  const found = e.canonicalHash(uniform);
  assert.match(found.sha256, /^[0-9a-f]{64}$/);
  console.log(JSON.stringify(found));
  if (process.env.PLACEWISE_CANON_OUT) writeFileSync(process.env.PLACEWISE_CANON_OUT, `${JSON.stringify(found)}\n`);
});

test("wasm lookups match the native engine and the Python golden answers", {
  skip: skip || (process.env.PLACEWISE_GOLDEN ? false : "PLACEWISE_GOLDEN is not set"),
}, async () => {
  const e = await open();
  const records = goldenLookups();
  assert.ok(records.length >= MIN_POINTS, `${records.length} lookups in the corpus, fewer than ${MIN_POINTS}`);
  const started = performance.now();
  const answers = await answerAll(e, records);
  const ms = performance.now() - started;
  console.log(`${records.length} lookups in ${ms.toFixed(0)} ms (${((records.length / ms) * 1000).toFixed(0)}/s)`);

  // the native engine, the same session code compiled for this machine: identical, bit for bit
  const bin = process.env.PLACEWISE_CANON_BIN;
  if (bin) {
    const dir = mkdtempSync(join(tmpdir(), "placewise-wasm-"));
    const queries = join(dir, "queries.jsonl");
    writeFileSync(queries, records.map((r) => JSON.stringify({ lat: r.q.lat, lon: r.q.lon, ...optionsOf(r.q) })).join("\n"));
    const names = process.env.PLACEWISE_COUNTRY_NAMES;
    const args = ["answer", PACKS, queries, ...(names ? ["--country-names", names] : [])];
    const run = spawnSync(bin, args, { maxBuffer: 1 << 30, encoding: "utf8" });
    assert.equal(run.status, 0, run.stderr);
    const native = run.stdout.trim().split("\n").map((l) => JSON.parse(l).r);
    assert.equal(native.length, records.length);
    let same = 0;
    native.forEach((n, i) => {
      assert.deepStrictEqual(answers[i], n, `point ${records[i].q.lat}, ${records[i].q.lon}: wasm and native differ`);
      same++;
    });
    console.log(`native: ${same} of ${records.length} identical`);
  }

  // the Python package: the same answers but where it adds what the core doesn't (override rules)
  const classes = new Map();
  let compared = 0;
  const examples = [];
  records.forEach((rec, i) => {
    if (overridden(rec.r)) {
      classes.set("override rule applied (Python only)", (classes.get("override rule applied (Python only)") ?? 0) + 1);
      return;
    }
    compared++;
    for (const d of differences(answers[i], rec.r)) {
      classes.set(d, (classes.get(d) ?? 0) + 1);
      if (examples.length < 20) examples.push(`${rec.q.lat},${rec.q.lon} ${d}: ${JSON.stringify(answers[i][d] ?? answers[i].label)} vs ${JSON.stringify(rec.r[d] ?? rec.r.label)}`);
    }
  });
  console.log(`python: ${compared} compared;`, Object.fromEntries(classes));
  for (const x of examples) console.log("  ", x);
  const unexplained = [...classes.keys()].filter((k) => !k.includes("Python only"));
  assert.deepEqual(unexplained, [], "wasm answers differ from the Python golden corpus");
});

/** The golden corpus's searches (find, and suggest for every prefix): [{q, r}]. */
function goldenSearches() {
  const lines = gunzipSync(readFileSync(process.env.PLACEWISE_GOLDEN)).toString("utf8").split("\n");
  const out = [];
  for (const line of lines.slice(1)) {
    if (!line) continue;
    const rec = JSON.parse(line);
    if (rec.q.op === "find" || rec.q.op === "suggest") out.push(rec);
  }
  return out;
}

/** An Entity as the golden corpus keeps it: places without their `names` lists. */
const entityOf = (v) =>
  Array.isArray(v)
    ? v.map(entityOf)
    : v && typeof v === "object"
      ? Object.fromEntries(Object.keys(v).sort().filter((k) => k !== "names").map((k) => [k, entityOf(v[k])]))
      : v;

/** A search as the golden corpus asks it: limit 10, its options as `find`'s keywords. */
async function search(e, q) {
  const options = { limit: 10, ...q.options };
  try {
    return q.op === "suggest" ? await e.suggest(q.text, options) : await e.find(q.text, options);
  } catch (err) {
    return { error: String(err.message ?? err) };
  }
}

test("wasm searches match the native engine and the Python golden answers", {
  skip: skip || (process.env.PLACEWISE_GOLDEN ? false : "PLACEWISE_GOLDEN is not set"),
}, async () => {
  const e = await open();
  const records = goldenSearches();
  assert.ok(records.length > 0, "no searches in the corpus");
  const answers = [];
  for (const rec of records) answers.push(await search(e, rec.q));

  const bin = process.env.PLACEWISE_CANON_BIN;
  if (bin) {
    const dir = mkdtempSync(join(tmpdir(), "placewise-wasm-"));
    const queries = join(dir, "searches.jsonl");
    writeFileSync(queries, records.map((r) => JSON.stringify(r.q)).join("\n"));
    const names = process.env.PLACEWISE_COUNTRY_NAMES;
    const args = ["answer", PACKS, queries, ...(names ? ["--country-names", names] : [])];
    const run = spawnSync(bin, args, { maxBuffer: 1 << 30, encoding: "utf8" });
    assert.equal(run.status, 0, run.stderr);
    const native = run.stdout.trim().split("\n").map((l) => JSON.parse(l).r);
    assert.equal(native.length, records.length);
    native.forEach((n, i) => {
      // the native error is the session's text; JavaScript gets it as an Error's message
      const w = answers[i];
      if (n.error !== undefined) assert.equal(w.error, n.error, `${records[i].q.text}: wasm and native differ`);
      else assert.deepStrictEqual(w, n, `${records[i].q.text}: wasm and native differ`);
    });
    console.log(`native: ${records.length} of ${records.length} searches identical`);
  }

  // the Python package: the same Entities, whole (places without their `names` lists, as the
  // corpus keeps them), under the same rules: the repo layer (aliases.toml: "GTA", "Bay Area" ...)
  // the engine embeds and applies by default, as the Python package reads it from its files
  const differ = [];
  const fields = new Map();
  records.forEach((rec, i) => {
    if (rec.r.error !== undefined && answers[i].error !== undefined) return; // both refuse it
    const w = entityOf(answers[i]);
    const p = entityOf(rec.r);
    if (JSON.stringify(w) === JSON.stringify(p)) return;
    differ.push(rec.q);
    if (!Array.isArray(w) || !Array.isArray(p) || w.length !== p.length) {
      fields.set("entities", (fields.get("entities") ?? 0) + 1);
      return;
    }
    w.forEach((x, k) => {
      for (const f of new Set([...Object.keys(x), ...Object.keys(p[k])])) {
        if (JSON.stringify(x[f]) !== JSON.stringify(p[k][f])) fields.set(f, (fields.get(f) ?? 0) + 1);
      }
    });
  });
  console.log(`python: ${records.length - differ.length} of ${records.length} searches answer the same Entities;`, Object.fromEntries(fields));
  for (const q of differ.slice(0, 20)) console.log("  ", JSON.stringify(q));
  assert.deepEqual(differ, [], "wasm searches differ from the Python golden corpus");
});

test("a map label names a country as a lookup does", { skip }, async () => {
  const wasm = readFileSync(fileURLToPath(new URL("../dist/wasm/placewise_wasm_bg.wasm", import.meta.url)));
  await init(wasm);
  const world = packDirs(PACKS)[0];
  const engine = await openPacks([rangedPack(world)]);
  const china = (options) => {
    const tile = new TextDecoder().decode(engine.tile(3, 6, 3, { geometry: false, labels: true, ...options }));
    return ["中国", "People's Republic of China", "China"].find((name) => tile.includes(name));
  };
  const at = { lat: 39.9, lon: 116.4 };
  for (const options of [{ languages: ["local"] }, { languages: ["en"] }, { languages: ["en"], worldview: ["TW"] }])
    assert.equal(china(options), (await engine.lookup(at.lat, at.lon, options)).country.name, JSON.stringify(options));
});
