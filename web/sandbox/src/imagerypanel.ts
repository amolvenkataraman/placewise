// The imagery under the map: which aerial or satellite imagery (none at first), and a key for the
// sources that need one. The choice and the keys stay in this browser; a key goes only to its
// provider, in the tile requests. LayersPanel.tsx draws the controls.

import { imagerySource } from "@placewise/map";
import { store } from "./lib/store";

const STORE = "placewise-sandbox-imagery";
const keyStore = (provider: string) => `placewise-sandbox-imagery-key-${provider}`;

export const imageryState = store<{ id: string | null; key: string }>({ id: null, key: "" });

/** What the controls do: set by setupImagery. */
export const imageryActions = {
  choose: (_id: string | null) => {},
  setKey: (_key: string) => {},
};

export interface Imagery {
  /** the chosen source and its key, or null for none */
  readonly chosen: { id: string; key: string } | null;
}

export function setupImagery(onChange: (id: string | null, key: string) => void): Imagery {
  let id: string | null = localStorage.getItem(STORE);
  if (id && !imagerySource(id)) id = null;
  const keyOf = (source: string | null) => {
    const provider = source ? imagerySource(source)?.needsKey : undefined;
    return provider ? (localStorage.getItem(keyStore(provider)) ?? "") : "";
  };
  const apply = () => {
    imageryState.set({ id, key: keyOf(id) });
    onChange(id, keyOf(id));
  };
  imageryActions.choose = (next) => {
    id = next && imagerySource(next) ? next : null;
    if (id) localStorage.setItem(STORE, id);
    else localStorage.removeItem(STORE);
    apply();
  };
  imageryActions.setKey = (value) => {
    const provider = id ? imagerySource(id)?.needsKey : undefined;
    if (!provider) return;
    const key = value.trim();
    if (key) localStorage.setItem(keyStore(provider), key);
    else localStorage.removeItem(keyStore(provider));
    apply();
  };
  imageryState.set({ id, key: keyOf(id) });
  return {
    get chosen() {
      return id ? { id, key: keyOf(id) } : null;
    },
  };
}
