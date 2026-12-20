// The guided tour: a few places, each showing one thing the Sandbox does. It waits for nothing: each
// step moves the map and opens what it talks about, and can be left at any time.

import { escapeHtml } from "./markdown";

export interface TourStep {
  title: string;
  text: string;
  enter(): void;
}

export function setupTour(root: HTMLElement, steps: TourStep[], onEnd: () => void) {
  let at = -1;
  let before: HTMLElement | null = null;
  const end = () => {
    if (at < 0) return;
    at = -1;
    root.hidden = true;
    root.innerHTML = "";
    onEnd();
    before?.focus();
  };
  const show = (i: number) => {
    at = i;
    const step = steps[i];
    root.innerHTML = `<p class="muted" id="tour-count">Step ${i + 1} of ${steps.length}</p><h2 id="tour-title">${escapeHtml(step.title)}</h2><p>${escapeHtml(step.text)}</p>
      <div class="row"><button type="button" class="plain" data-tour="end">End tour</button><span class="grow"></span>
        ${i ? '<button type="button" data-tour="back">Back</button>' : ""}
        <button type="button" class="primary" data-tour="next">${i === steps.length - 1 ? "Done" : "Next"}</button></div>`;
    root.hidden = false;
    root.querySelector<HTMLElement>('[data-tour="next"]')!.focus();
    step.enter();
  };
  root.addEventListener("click", (event) => {
    const to = (event.target as HTMLElement).closest<HTMLElement>("[data-tour]")?.dataset.tour;
    if (to === "end" || (to === "next" && at === steps.length - 1)) end();
    else if (to === "next") show(at + 1);
    else if (to === "back") show(at - 1);
  });
  root.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      end();
    }
  });
  return {
    start() {
      before = document.activeElement as HTMLElement | null;
      show(0);
    },
    end,
  };
}
