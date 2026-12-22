// The tour's card (tour.ts): the step, its text, and the buttons that move through it.

import { useEffect, useRef } from "react";

import { useStore } from "@/lib/store";
import { tourActions, tourState } from "@/tour";

export function Tour() {
  const { at, steps } = useStore(tourState);
  const next = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (at >= 0) next.current?.focus();
  }, [at]);
  const step = at >= 0 ? steps[at] : null;
  return (
    <div
      id="tour"
      role="dialog"
      aria-labelledby="tour-title"
      hidden={!step}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          tourActions.end();
        }
      }}
    >
      {step && (
        <>
          <p className="muted" id="tour-count">
            Step {at + 1} of {steps.length}
          </p>
          <h2 id="tour-title">{step.title}</h2>
          <p>{step.text}</p>
          <div className="row">
            <button type="button" className="plain" data-tour="end" onClick={() => tourActions.end()}>
              End tour
            </button>
            <span className="grow" />
            {at > 0 && (
              <button type="button" data-tour="back" onClick={() => tourActions.back()}>
                Back
              </button>
            )}{" "}
            <button type="button" ref={next} className="primary" data-tour="next" onClick={() => tourActions.next()}>
              {at === steps.length - 1 ? "Done" : "Next"}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
