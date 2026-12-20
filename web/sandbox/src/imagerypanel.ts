// The Layers tab's imagery: which aerial or satellite imagery lies under the map (none at first),
// and a key for the sources that need one. The choice and the keys stay in this browser; a key goes
// only to its provider, in the tile requests.

import { IMAGERY, imagerySource } from "@placewise/map";
import { escapeHtml } from "./markdown";

const STORE = "placewise-sandbox-imagery";
const keyStore = (provider: string) => `placewise-sandbox-imagery-key-${provider}`;

export interface ImageryPanel {
  /** the chosen source and its key, or null for none */
  readonly chosen: { id: string; key: string } | null;
}

export function setupImageryPanel(root: HTMLElement, onChange: (id: string | null, key: string) => void): ImageryPanel {
  let id: string | null = localStorage.getItem(STORE);
  if (id && !imagerySource(id)) id = null;
  const keyOf = (source: string | null) => {
    const provider = source ? imagerySource(source)?.needsKey : undefined;
    return provider ? (localStorage.getItem(keyStore(provider)) ?? "") : "";
  };
  root.innerHTML = `<label class="field">Imagery <select id="imagery" title="Aerial or satellite imagery under the map">
      <option value="">None</option>
      ${IMAGERY.map((s) => `<option value="${s.id}">${escapeHtml(s.title)}</option>`).join("")}
    </select></label>
    <label class="field" id="imagery-key-field" hidden>Key <input id="imagery-key" type="password" autocomplete="off" spellcheck="false"></label>
    <p class="muted" id="imagery-note"></p>`;
  const select = root.querySelector<HTMLSelectElement>("#imagery")!;
  const keyField = root.querySelector<HTMLElement>("#imagery-key-field")!;
  const keyInput = root.querySelector<HTMLInputElement>("#imagery-key")!;
  const note = root.querySelector<HTMLElement>("#imagery-note")!;
  const show = () => {
    const source = id ? imagerySource(id) : undefined;
    select.value = id ?? "";
    keyField.hidden = !source?.needsKey;
    keyInput.value = keyOf(id);
    note.textContent = source
      ? `${source.note}. Its tiles come from the provider over the internet, which sees the part of the map you look at.${source.needsKey && !keyInput.value ? " Enter your key to show it." : ""}`
      : "Imagery comes from its provider over the internet, only once you choose one.";
  };
  const apply = () => {
    show();
    onChange(id, keyOf(id));
  };
  select.addEventListener("change", () => {
    id = select.value || null;
    if (id) localStorage.setItem(STORE, id);
    else localStorage.removeItem(STORE);
    apply();
  });
  keyInput.addEventListener("change", () => {
    const provider = id ? imagerySource(id)?.needsKey : undefined;
    if (!provider) return;
    const key = keyInput.value.trim();
    if (key) localStorage.setItem(keyStore(provider), key);
    else localStorage.removeItem(keyStore(provider));
    apply();
  });
  show();
  return {
    get chosen() {
      return id ? { id, key: keyOf(id) } : null;
    },
  };
}
