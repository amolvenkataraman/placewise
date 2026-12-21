// The Layers tab's state: the groups people think in (parks, postcodes, water), and under them every
// layer of every open pack. What is on is remembered by the browser. LayersPanel.tsx draws it.

import type { TileLayer } from "placewise";

import { LAYER_GROUPS, groupOf, role, shareAlike, shownByDefault } from "@placewise/map";
import { store } from "./lib/store";

const STORE = "placewise-sandbox-layers-2";

export interface LayerRow {
  key: string;
  layer: string;
  on: boolean;
  /** its feature count, what it is, and the other packs it is also in */
  detail: string;
}

export interface LayersState {
  groups: { id: string; title: string; note?: string; on: boolean }[];
  packs: { pack: string; shareAlike: boolean; layers: LayerRow[] }[];
  note: string;
}

export const layersState = store<LayersState>({ groups: [], packs: [], note: "" });

/** What the tab's switches do: set by setupLayerPanel. */
export const layerActions = {
  setGroup: (_id: string, _on: boolean) => {},
  setLayer: (_key: string, _on: boolean) => {},
  /** every group and layer as it is by default */
  reset: () => {},
};

export interface LayerPanel {
  shown(layer: TileLayer): boolean;
  group(id: string): boolean;
  render(layers: TileLayer[], licences: (pack: string) => string[], note: string): void;
}

export function setupLayerPanel(onChange: () => void): LayerPanel {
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
  let drawn: TileLayer[] = [];
  let licences: (pack: string) => string[] = () => [];
  let note = "";
  const publish = () => {
    const byPack = new Map<string, TileLayer[]>();
    for (const l of drawn) byPack.set(l.pack, [...(byPack.get(l.pack) ?? []), l]);
    layersState.set({
      groups: LAYER_GROUPS.map((g) => ({ id: g.id, title: g.title, note: g.note, on: group(g.id) })),
      packs: [...byPack].map(([pack, ls]) => ({
        pack,
        shareAlike: shareAlike(pack, licences(pack)),
        layers: ls.map((l) => ({
          key: l.key,
          layer: l.layer,
          on: shown(l),
          detail: `${l.count.toLocaleString("en")} ${l.kind === "point" ? "points" : "areas"} · ${role(l)}${
            l.sources.length > 1 ? ` · also in ${l.sources.slice(1).join(", ")}` : ""
          }`,
        })),
      })),
      note,
    });
  };
  layerActions.setGroup = (id, on) => {
    saved[`group:${id}`] = on;
    for (const l of drawn) if (groupOf(l).id === id) delete saved[l.key];
    save();
    publish();
    onChange();
  };
  layerActions.reset = () => {
    saved = {};
    localStorage.removeItem(STORE);
    publish();
    onChange();
  };
  layerActions.setLayer = (key, on) => {
    saved[key] = on;
    save();
    publish();
    onChange();
  };
  publish();
  return {
    shown,
    group,
    render(layers, licencesOf, text) {
      drawn = layers;
      licences = licencesOf;
      note = text;
      publish();
    },
  };
}
