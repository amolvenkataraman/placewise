// The guided tour: a few places, each showing one thing the Sandbox does. It waits for nothing: each
// step moves the map and opens what it talks about, and can be left at any time. Tour.tsx draws it.

import { store } from "./lib/store";

export interface TourStep {
  title: string;
  text: string;
  enter(): void;
}

/** The step shown (`at` -1: none), of `steps`. */
export const tourState = store<{ at: number; steps: { title: string; text: string }[] }>({ at: -1, steps: [] });

/** What the tour's buttons do: set by setupTour. */
export const tourActions = {
  start: () => {},
  next: () => {},
  back: () => {},
  end: () => {},
};

export function setupTour(steps: TourStep[], onEnd: () => void) {
  let before: HTMLElement | null = null;
  const at = () => tourState.get().at;
  const end = () => {
    if (at() < 0) return;
    tourState.set({ at: -1 });
    onEnd();
    before?.focus();
  };
  const show = (i: number) => {
    tourState.set({ at: i, steps: steps.map(({ title, text }) => ({ title, text })) });
    steps[i].enter();
  };
  tourActions.next = () => (at() === steps.length - 1 ? end() : show(at() + 1));
  tourActions.back = () => show(at() - 1);
  tourActions.end = end;
  const start = () => {
    before = document.activeElement as HTMLElement | null;
    show(0);
  };
  tourActions.start = start;
  return {
    start,
    end,
    /** the title of the step shown, or null */
    get title() {
      return at() < 0 ? null : steps[at()].title;
    },
  };
}
