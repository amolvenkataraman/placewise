// The page's engine, in a Worker: the wasm build of the core (the `placewise` package, #17) over
// the packs `placewise sandbox` serves, read with synchronous HTTP Range requests (which block
// this worker, never the page). It answers lookups, searches and names, and makes the map's
// vector tiles (docs/sandbox.md, "How it works"). It starts with no packs; the page adds and drops
// them (`setPacks`), and the packs that stay keep what they have read.
//
// Jobs queue here and run one at a time, the page's questions first (lookups, search), then label
// tiles, then geometry tiles, newest first: a tile the map no longer needs is cancelled before it
// runs.

import { type Engine, type PackInfo, init, openPacks, servedPack } from "placewise";

type Op =
  | "setPacks" | "packs" | "lookup" | "lookupArea" | "find" | "suggest" | "get" | "names" | "tileLayers" | "tile";

interface Job {
  id: number;
  op: Op;
  args: unknown[];
  priority: number;
}

/** Decoded frames kept per pack: the world's are read all the time, a region's while it is in view. */
const WORLD_CACHE = 48 * 1024 * 1024;
const REGION_CACHE = 12 * 1024 * 1024;

const queue: Job[] = [];
const cancelled = new Set<number>();
let running = false;
let scheduled = false;

/** The module's memory, which grows and never shrinks: the page replaces a worker that holds too much. */
let memory: WebAssembly.Memory | undefined;
const ready = init().then((module) => {
  memory = (module as { memory: WebAssembly.Memory }).memory;
});
let engine: Engine | null = null;
let open = new Set<string>();

async function setPacks(order: string[], served: PackInfo[], countryNames?: string[]) {
  const added = await Promise.all(
    order
      .filter((name) => !open.has(name))
      .map((name) => {
        const pack = served.find((p) => p.name === name);
        if (!pack) throw new Error(`${name} isn't served`);
        return servedPack(pack, { frameCacheBytes: name.startsWith("world") ? WORLD_CACHE : REGION_CACHE });
      }),
  );
  // the server lists a share-alike pack only when data.share_alike opts in to them
  const options = { countryNames, served, shareAlike: true };
  if (engine) await engine.setPacks(order, added, options);
  else engine = await openPacks(added, options);
  open = new Set(order);
}

async function answer(op: Op, args: unknown[]): Promise<unknown> {
  await ready;
  if (op === "setPacks") return setPacks(...(args as Parameters<typeof setPacks>));
  if (!engine) {
    if (op === "packs" || op === "tileLayers" || op === "find" || op === "suggest") return [];
    throw new Error("no pack is open yet");
  }
  return (engine as unknown as Record<string, (...a: unknown[]) => unknown>)[op](...args);
}

function priority(op: Op, args: unknown[]): number {
  if (op !== "tile") return 0;
  const options = (args[3] ?? {}) as { labels?: boolean };
  return options.labels ? 1 : 2;
}

async function run(job: Job) {
  const post = (message: object, transfer: Transferable[] = []) =>
    (self as unknown as Worker).postMessage({ ...message, held: memory?.buffer.byteLength }, transfer);
  const started = performance.now();
  try {
    const result = await answer(job.op, job.args);
    const ms = performance.now() - started; // how long the engine took, for the page's metrics
    if (result instanceof Uint8Array) {
      const copy = result.slice(); // its own buffer, handed over without a copy
      post({ id: job.id, result: copy, ms }, [copy.buffer]);
    } else {
      post({ id: job.id, result, ms });
    }
  } catch (error) {
    post({ id: job.id, error: String(error instanceof Error ? error.message : error) });
  }
}

function schedule() {
  if (scheduled || running) return;
  scheduled = true;
  // a macrotask: messages that arrived meanwhile (cancellations) are read first
  setTimeout(async () => {
    scheduled = false;
    let best = -1;
    for (let i = 0; i < queue.length; i++) {
      const [a, b] = [queue[i], queue[best]];
      // questions in the order asked, tiles newest first
      if (best < 0 || a.priority < b.priority || (a.priority === b.priority && a.priority > 0 && a.id > b.id)) best = i;
    }
    if (best < 0) return;
    const [job] = queue.splice(best, 1);
    if (cancelled.delete(job.id)) {
      (self as unknown as Worker).postMessage({ id: job.id, error: "cancelled" });
    } else {
      running = true;
      await run(job);
      running = false;
    }
    if (queue.length) schedule();
  }, 0);
}

self.onmessage = (event: MessageEvent<{ id: number; op: Op | "cancel"; args?: unknown[] }>) => {
  const { id, op, args = [] } = event.data;
  if (op === "cancel") {
    if (queue.some((j) => j.id === id)) cancelled.add(id);
    return;
  }
  queue.push({ id, op, args, priority: priority(op, args) });
  schedule();
};

ready.then(
  () => (self as unknown as Worker).postMessage({ id: 0, result: "ready" }),
  (error) => (self as unknown as Worker).postMessage({ id: 0, error: String(error) }),
);
