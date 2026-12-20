// The search box: type-ahead suggestions from the wasm engine's search (`suggest`, the last word
// may be unfinished), Enter for a full search (`find`), and a chosen place flown to. It follows
// the ARIA combobox pattern: arrows move through the suggestions, Enter picks, Escape closes.

import type { PageEngine } from "@placewise/map";
import { escapeHtml } from "./markdown";
import { type Pick, suggestion } from "./suggestion";

export function setupSearch(
  input: HTMLInputElement,
  list: HTMLUListElement,
  engine: PageEngine,
  near: () => [number, number],
  onPick: (pick: Pick) => void,
) {
  let found: NonNullable<ReturnType<typeof suggestion>>[] = [];
  let active = -1;
  let asked = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };
  const choose = (pick: Pick | undefined) => {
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
        .map(
          (e, i) => `<li role="option" id="suggestion-${i}" data-index="${i}" aria-selected="${i === active}">
            <span dir="auto">${escapeHtml(e.name)}</span> <span class="muted">${escapeHtml(e.about)}</span></li>`,
        )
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
      found = answer.map(suggestion).filter((e) => e !== null);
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
