// The Explore tab's area lookup: draw a box or a polygon, take the view, or clear it (draw.ts does the
// drawing; sandbox.ts keeps the state).

import { useStore } from "@/lib/store";
import { drawActions, drawState } from "@/pagestate";

export function AreaTools() {
  const { mode, hint } = useStore(drawState);
  return (
    <details className="area-tools-box">
      <summary>Look up a whole area</summary>
      <div className="area-tools" role="group" aria-label="Area lookup">
        <button
          type="button"
          id="draw-box"
          aria-pressed={mode === "box"}
          title="Press and drag on the map: the answer for the whole box"
          onClick={() => drawActions.start("box")}
        >
          Draw box
        </button>
        <button
          type="button"
          id="draw-polygon"
          aria-pressed={mode === "polygon"}
          title="Click each vertex; double-click, Enter or the first vertex closes it; Backspace takes one back; Escape stops"
          onClick={() => drawActions.start("polygon")}
        >
          Draw polygon
        </button>
        <button type="button" id="area-view" title="The answer for the area the map shows" onClick={() => drawActions.view()}>
          Area of the view
        </button>
        <button type="button" id="area-clear" title="Clear the area" onClick={() => drawActions.clear()}>
          Clear
        </button>
        <span id="draw-hint" className="muted" role="status" aria-live="polite">
          {hint}
        </span>
      </div>
    </details>
  );
}
