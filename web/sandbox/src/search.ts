// The search box: type-ahead suggestions from the wasm engine's search (`suggest`, the last word
// may be unfinished), Enter for a full search (`find`), and a chosen place flown to. It follows
// the ARIA combobox pattern: arrows move through the suggestions, Enter picks, Escape closes.

import type { Entity } from "placewise";

import type { PageEngine } from "./engine";
import { escapeHtml } from "./markdown";

export interface Pick {
  name: string;
  id: string;
  lat: number;
  lon: number;
  /** the zoom that shows the place whole */
  z: number;
}

/** The zoom at which a place of radius `km` fills about a third of the map. */
export function zoomFor(km: number | undefined): number {
  if (!km || km <= 0) return 12;
  return Math.max(3, Math.min(14, Math.log2(40_075 / (km * 6))));
}

export function setupSearch(
  input: HTMLInputElement,
  list: HTMLUListElement,
  engine: PageEngine,
  near: () => [number, number],
  onPick: (pick: Pick) => void,
) {
  let found: Entity[] = [];
  let active = -1;
  let asked = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };
  const pickOf = (e: Entity): Pick | null => {
    const p = e.point as { lat: number; lon: number } | undefined;
    if (!p) return null;
    return { name: String(e.name ?? e.id), id: String(e.id), lat: p.lat, lon: p.lon, z: zoomFor(e.radius_km as number | undefined) };
  };
  const choose = (e: Entity | undefined) => {
    const pick = e && pickOf(e);
    if (!pick) return;
    input.value = pick.name;
    close();
    onPick(pick);
  };
  const render = () => {
    if (!found.length) {
      list.innerHTML = `<li role="option" aria-disabled="true" class="none">No places found</li>`;
    } else {
      list.innerHTML = found
        .map((e, i) => {
          const layer = String(e.layer ?? "");
          return `<li role="option" id="suggestion-${i}" data-index="${i}" aria-selected="${i === active}">
            ${escapeHtml(String(e.name ?? e.id))} <span class="muted">${escapeHtml(String(e.kind ?? ""))} · ${escapeHtml(layer)}</span></li>`;
        })
        .join("");
    }
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    if (active >= 0) input.setAttribute("aria-activedescendant", `suggestion-${active}`);
    else input.removeAttribute("aria-activedescendant");
  };
  const ask = async (full: boolean) => {
    const text = input.value.trim();
    if (!text) {
      found = [];
      close();
      return;
    }
    const call = ++asked;
    try {
      const options = { limit: 8, near: near() };
      const answer = full ? await engine.find(text, options) : await engine.suggest(text, options);
      if (call !== asked) return;
      found = answer;
      active = -1;
      render();
      if (full) choose(found[0]);
    } catch (error) {
      if (call !== asked) return;
      list.innerHTML = `<li role="option" aria-disabled="true" class="error">${escapeHtml(String(error))}</li>`;
      list.hidden = false;
    }
  };

  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => ask(false), 120);
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (!found.length) return;
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      active = (active + step + found.length) % found.length;
      render();
    } else if (event.key === "Enter") {
      event.preventDefault();
      clearTimeout(timer);
      if (active >= 0) choose(found[active]);
      else ask(true);
    } else if (event.key === "Escape") {
      close();
    }
  });
  list.addEventListener("mousedown", (event) => {
    const li = (event.target as HTMLElement).closest<HTMLLIElement>("li[data-index]");
    if (!li) return;
    event.preventDefault();
    choose(found[Number(li.dataset.index)]);
  });
  input.addEventListener("blur", () => setTimeout(close, 150));
}
