// The Layers tab: the groups people think in (parks, postcodes, water), and under them every layer
// of every open pack. What is on is remembered by the browser.

import type { TileLayer } from "placewise";

import { LAYER_GROUPS, groupOf, role, shareAlike, shownByDefault } from "@placewise/map";
import { escapeHtml } from "./markdown";

const STORE = "placewise-sandbox-layers-2";

export interface LayerPanel {
  shown(layer: TileLayer): boolean;
  group(id: string): boolean;
  render(layers: TileLayer[], licences: (pack: string) => string[], note: string): void;
}

export function setupLayerPanel(groups: HTMLElement, list: HTMLElement, onChange: () => void): LayerPanel {
  let saved: Record<string, boolean> = {};
  try {
    saved = JSON.parse(localStorage.getItem(STORE) ?? "{}") ?? {};
  } catch {
    saved = {};
  }
  const save = () => localStorage.setItem(STORE, JSON.stringify(saved));
  const group = (id: string) => saved[`group:${id}`] ?? LAYER_GROUPS.find((g) => g.id === id)!.on;
  const shown = (layer: TileLayer) => {
    const own = saved[layer.key];
    if (own !== undefined) return own;
    const g = groupOf(layer);
    // a layer that is off in a group that is on by default stays off until switched on itself
    return group(g.id) && (shownByDefault(layer) || !g.on);
  };
  groups.innerHTML = LAYER_GROUPS.map(
    (g) => `<li><label class="switch"><input type="checkbox" role="switch" data-group="${g.id}" ${group(g.id) ? "checked" : ""}>
      <span>${escapeHtml(g.title)}${g.note ? ` <small class="muted">${escapeHtml(g.note)}</small>` : ""}</span></label></li>`,
  ).join("");
  let drawn: TileLayer[] = [];
  groups.addEventListener("change", (event) => {
    const box = event.target as HTMLInputElement;
    const id = box.dataset.group;
    if (!id) return;
    saved[`group:${id}`] = box.checked;
    for (const l of drawn) if (groupOf(l).id === id) delete saved[l.key];
    save();
    onChange();
  });
  list.addEventListener("change", (event) => {
    const box = event.target as HTMLInputElement;
    if (!box.dataset.key) return;
    saved[box.dataset.key] = box.checked;
    save();
    onChange();
  });
  return {
    shown,
    group,
    render(layers, licences, note) {
      drawn = layers;
      const focus = (document.activeElement as HTMLElement | null)?.dataset?.key;
      const byPack = new Map<string, TileLayer[]>();
      for (const l of layers) byPack.set(l.pack, [...(byPack.get(l.pack) ?? []), l]);
      list.innerHTML =
        [...byPack]
          .map(([pack, ls]) => {
            const items = ls
              .map((l) => {
                const also = l.sources.length > 1 ? ` · also in ${l.sources.slice(1).join(", ")}` : "";
                return `<li><label><input type="checkbox" data-key="${escapeHtml(l.key)}" ${shown(l) ? "checked" : ""}> ${escapeHtml(l.layer)}</label>
                  <span class="muted">${l.count.toLocaleString("en")} ${l.kind === "point" ? "points" : "areas"} · ${escapeHtml(role(l) + also)}</span></li>`;
              })
              .join("");
            const sa = shareAlike(pack, licences(pack));
            return `<fieldset class="pack"><legend>${escapeHtml(pack)}${sa ? ' <span class="badge odbl" title="Share-alike data (ODbL): what you make from it must be shared under the same licence">ODbL</span>' : ""}</legend><ul>${items}</ul></fieldset>`;
          })
          .join("") + (note ? `<p class="muted">${escapeHtml(note)}</p>` : "");
      if (focus) list.querySelector<HTMLElement>(`[data-key="${CSS.escape(focus)}"]`)?.focus();
    },
  };
}
