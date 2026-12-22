// The start screen: what will be fetched, from where to where, and the user's agreement. Nothing is
// downloaded before it. The browser remembers the answer; packs already in the folder cost nothing.
// StartScreen.tsx draws it.

import type { SandboxState } from "./api";
import { store } from "./lib/store";

const KEY = "placewise-sandbox-agreed";

export const agreed = () => localStorage.getItem(KEY) === "yes";

/** `state` the server's, while the screen is shown; `leaving` while it fades. */
export const startState = store<{ state: SandboxState | null; leaving: boolean }>({ state: null, leaving: false });

/** What the start button does: set by askToStart. */
export const startActions = {
  start: () => {},
};

/** Shows the screen and resolves once the user starts. */
export function askToStart(state: SandboxState): Promise<void> {
  startState.set({ state, leaving: false });
  return new Promise((resolve) => {
    startActions.start = () => {
      startActions.start = () => {};
      localStorage.setItem(KEY, "yes");
      startState.set({ leaving: true });
      setTimeout(() => startState.set({ state: null, leaving: false }), matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 250);
      resolve();
    };
  });
}
