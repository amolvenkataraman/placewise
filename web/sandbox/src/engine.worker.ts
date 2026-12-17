// The page's engine, in a Worker: the wasm build of the core (the `placewise` package, #17) over
// the packs `placewise sandbox` serves, read with synchronous HTTP Range requests (which block
// this worker, never the page). It answers lookups, searches and names, and makes the map's
// vector tiles (docs/sandbox-rendering.md).
//
// Jobs queue here and run one at a time, the page's questions first (lookups, search), then label
// tiles, then geometry tiles, newest first: a tile the map no longer needs is cancelled before it
// runs.

import { type Engine, connect, init } from "placewise";

type Op = "packs" | "lookup" | "lookupArea" | "find" | "suggest" | "get" | "names" | "tileLayers" | "tile" | "dataVersion";

interface Job {
  id: number;
  op: Op;
  args: unknown[];
  priority: number;
}

const queue: Job[] = [];
const cancelled = new Set<number>();
let running = false;
let scheduled = false;

const ready: Promise<Engine> = init().then(() => connect({ frameCacheBytes: 48 * 1024 * 1024 }));

function priority(op: Op, args: unknown[]): number {
  if (op !== "tile") return 0;
  const options = (args[3] ?? {}) as { labels?: boolean };
  return options.labels ? 1 : 2;
}

async function run(job: Job) {
  const started = performance.now();
  try {
    const engine = await ready;
    const call = (engine as unknown as Record<string, (...a: unknown[]) => unknown>)[job.op];
    const result = await call.apply(engine, job.args);
    const ms = performance.now() - started; // how long the engine took, for the page's metrics
    if (result instanceof Uint8Array) {
      const copy = result.slice(); // its own buffer, handed over without a copy
      (self as unknown as Worker).postMessage({ id: job.id, result: copy, ms }, [copy.buffer]);
    } else {
      (self as unknown as Worker).postMessage({ id: job.id, result, ms });
    }
  } catch (error) {
    (self as unknown as Worker).postMessage({ id: job.id, error: String(error instanceof Error ? error.message : error) });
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
      if (best < 0 || queue[i].priority < queue[best].priority || (queue[i].priority === queue[best].priority && queue[i].id > queue[best].id)) best = i;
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
