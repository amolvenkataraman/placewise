// The downloads in progress, as chips over the map: what is being fetched and how far it is, and a
// retry for one that failed. A chip leaves once its pack is in the engine.

import type { Library } from "./library";
import { escapeHtml } from "./markdown";
import { bytes } from "@placewise/map";

export function renderProgress(root: HTMLElement, live: HTMLElement, library: Library, title: (name: string) => string) {
  const wanted = library.want;
  const busy = wanted.filter((n) => ["queued", "checking", "fetching"].includes(library.status(n).state));
  const opening = wanted.filter((n) => library.status(n).state === "ready" && !library.open.includes(n));
  const failed = wanted.filter((n) => library.status(n).state === "failed");
  const chips = [...busy, ...opening].slice(0, 4).map((n) => {
    const s = library.status(n);
    const share = s.state === "fetching" && s.size ? Math.min(1, (s.done ?? 0) / s.size) : s.state === "ready" ? 1 : 0;
    const what = s.state === "fetching" ? `${Math.round(share * 100)}% of ${bytes(s.size)}` : s.state === "checking" ? "checking" : s.state === "ready" ? "opening" : "waiting";
    return `<li class="chip-load" data-pack="${escapeHtml(n)}"><span class="spin" aria-hidden="true"></span>
      <span class="name">${escapeHtml(title(n))}</span> <span class="muted">${what}</span>
      <progress max="1" value="${share.toFixed(3)}" aria-label="${escapeHtml(title(n))}"></progress></li>`;
  });
  const more = busy.length + opening.length - 4;
  if (more > 0) chips.push(`<li class="chip-load"><span class="muted">and ${more} more</span></li>`);
  for (const n of failed.slice(0, 3)) {
    chips.push(`<li class="chip-load failed" data-pack="${escapeHtml(n)}"><span aria-hidden="true">⚠</span> <span class="name">${escapeHtml(title(n))}</span>
      <span class="muted" title="${escapeHtml(library.status(n).error ?? "")}">failed</span>
      <button type="button" data-retry="${escapeHtml(n)}">Retry</button></li>`);
  }
  if (library.state.error) {
    chips.push(`<li class="chip-load failed"><span aria-hidden="true">⚠</span> <span class="name">${escapeHtml(library.state.error)}</span>
      <button type="button" data-retry="">Retry</button></li>`);
  }
  // keep a focused Retry button where it is
  const html = chips.join("");
  if (root.dataset.html !== html) {
    root.innerHTML = html;
    root.dataset.html = html;
  }
  const said = failed.length ? `${failed.map(title).join(", ")} failed to load` : busy.length ? `Loading ${busy.map(title).join(", ")}` : "";
  if (live.textContent !== said) live.textContent = said;
}
