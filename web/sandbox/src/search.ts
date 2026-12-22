// The search box: type-ahead suggestions from the wasm engine's search (`suggest`, the last word
// may be unfinished), Enter for a full search (`find`), and a chosen place flown to. It follows
// the ARIA combobox pattern: arrows move through the suggestions, Enter picks, Escape closes.
// Search.tsx draws it.

import type { PageEngine } from "@placewise/map";
import { store } from "./lib/store";
import { type Pick, suggestion } from "./suggestion";

type Found = NonNullable<ReturnType<typeof suggestion>>;

/** The box's text, the suggestions (`open` whether they show), the one the arrows reached, and an
 * error in their place. */
export const searchState = store<{ text: string; found: Found[]; active: number; open: boolean; error: string }>({
  text: "",
  found: [],
  active: -1,
  open: false,
  error: "",
});

/** What the box does: set by setupSearch. */
export const searchActions = {
  input: (_text: string) => {},
  /** a key in the box; whether it was the search's */
  key: (_key: string): boolean => false,
  pick: (_index: number) => {},
  blur: () => {},
};

export function setupSearch(engine: PageEngine, near: () => [number, number], onPick: (pick: Pick) => void) {
  let asked = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const get = () => searchState.get();

  const close = () => searchState.set({ open: false, active: -1 });
  const choose = (pick: Pick | undefined) => {
    if (!pick) return;
    searchState.set({ text: pick.name, open: false, active: -1 });
    onPick(pick);
  };
  const ask = async (full: boolean) => {
    const text = get().text.trim();
    if (!text) {
      searchState.set({ found: [], open: false, active: -1 });
      return;
    }
    const call = ++asked;
    try {
      const options = { limit: 8, near: near() };
      const answer = full ? await engine.find(text, options) : await engine.suggest(text, options);
      if (call !== asked) return;
      const found = answer.map(suggestion).filter((e) => e !== null);
      searchState.set({ found, active: -1, open: true, error: "" });
      if (full) choose(found[0]);
    } catch (error) {
      if (call !== asked) return;
      searchState.set({ error: String(error), open: true });
    }
  };

  searchActions.input = (text) => {
    searchState.set({ text });
    clearTimeout(timer);
    timer = setTimeout(() => ask(false), 120);
  };
  searchActions.key = (key) => {
    const { found, active } = get();
    if (key === "ArrowDown" || key === "ArrowUp") {
      if (!found.length) return false;
      const step = key === "ArrowDown" ? 1 : -1;
      searchState.set({ active: (active + step + found.length) % found.length, open: true, error: "" });
      return true;
    }
    if (key === "Enter") {
      clearTimeout(timer);
      if (active >= 0) choose(found[active]);
      else void ask(true);
      return true;
    }
    if (key === "Escape") close();
    return false;
  };
  searchActions.pick = (i) => choose(get().found[i]);
  searchActions.blur = () => setTimeout(close, 150);
}
