// The worldview pickers at the bottom right, the Compare button, and the names over the two halves
// of a comparison. sandbox.ts keeps their state (pagestate.ts).

import { useStore } from "@/lib/store";
import { worldviewActions, worldviewState } from "@/pagestate";

export function WorldviewPickers() {
  const { wv, options, comparing, right } = useStore(worldviewState);
  const full = (code: string) => options.find((o) => o.code === code)?.full ?? code;
  const list = options.map((o) => (
    <option key={o.code} value={o.code} title={o.full}>
      {o.short}
    </option>
  ));
  return (
    <>
      <label className="view-pick">
        <span id="worldview-label">{comparing ? "Left" : "Worldview"}</span>
        <select id="worldview" title={full(wv)} value={wv} onChange={(event) => worldviewActions.choose(event.target.value)}>
          {list}
        </select>
      </label>
      <label className="view-pick" id="right-pick" hidden={!comparing}>
        <span>Right</span>
        <select id="worldview-right" title="The worldview right of the divider" value={right || wv} onChange={(event) => worldviewActions.chooseRight(event.target.value)}>
          {list}
        </select>
      </label>
      <button type="button" id="compare-toggle" aria-pressed={comparing} title="Show two worldviews side by side" onClick={() => worldviewActions.toggleCompare()}>
        {comparing ? "Stop comparing" : "Compare"}
      </button>
    </>
  );
}

/** The view of each half, over the map. */
export function Sides() {
  const { wv, options, comparing, right } = useStore(worldviewState);
  const short = (code: string) => options.find((o) => o.code === code)?.short ?? code;
  return (
    <>
      <p id="side-left" className="side" hidden={!comparing}>
        {short(wv)}
      </p>
      <p id="side-right" className="side" hidden={!comparing}>
        {right ? short(right) : ""}
      </p>
    </>
  );
}
