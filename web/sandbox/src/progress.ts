// The downloads in progress, as chips over the map: what is being fetched and how far it is, and a
// retry for one that failed. A chip leaves once its pack is in the engine. Progress.tsx draws them.

import type { Library } from "./library";
import { store } from "./lib/store";
import { bytes } from "@placewise/map";

export type Chip =
  | { kind: "loading"; pack: string; name: string; what: string; share: number }
  | { kind: "more"; count: number }
  | { kind: "failed"; pack: string; name: string; error: string }
  | { kind: "error"; error: string };

export const progressState = store<{ chips: Chip[]; said: string }>({ chips: [], said: "" });

/** What a chip's Retry does (`""`: the release's index): set by sandbox.ts. */
export const progressActions = {
  retry: (_pack: string) => {},
};

export function renderProgress(library: Library, title: (name: string) => string) {
  const wanted = library.want;
  const busy = wanted.filter((n) => ["queued", "checking", "fetching"].includes(library.status(n).state));
  const opening = wanted.filter((n) => library.status(n).state === "ready" && !library.open.includes(n));
  const failed = wanted.filter((n) => library.status(n).state === "failed");
  const chips: Chip[] = [...busy, ...opening].slice(0, 4).map((n) => {
    const s = library.status(n);
    const share = s.state === "fetching" && s.size ? Math.min(1, (s.done ?? 0) / s.size) : s.state === "ready" ? 1 : 0;
    const what = s.state === "fetching" ? `${Math.round(share * 100)}% of ${bytes(s.size)}` : s.state === "checking" ? "checking" : s.state === "ready" ? "opening" : "waiting";
    return { kind: "loading", pack: n, name: title(n), what, share: Number(share.toFixed(3)) };
  });
  const more = busy.length + opening.length - 4;
  if (more > 0) chips.push({ kind: "more", count: more });
  for (const n of failed.slice(0, 3)) chips.push({ kind: "failed", pack: n, name: title(n), error: library.status(n).error ?? "" });
  if (library.state.error) chips.push({ kind: "error", error: library.state.error });
  const said = failed.length ? `${failed.map(title).join(", ")} failed to load` : busy.length ? `Loading ${busy.map(title).join(", ")}` : "";
  const now = progressState.get();
  if (JSON.stringify(now.chips) !== JSON.stringify(chips) || now.said !== said) progressState.set({ chips, said });
}
