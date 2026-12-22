// The top of the Explore tab (inspector.ts): the welcome, a point's answer, an area's, or an area's
// card. Its data-* attributes are what the page measures (scripts/uc4.mjs, the tests).

import { Answer, Names, Skeleton, Views } from "@/components/Answer";
import { Card } from "@/components/Card";
import { AREA_FIELDS, type Context, type Panel, areaTitle, inspectorState, viewName } from "@/inspector";
import { useStore } from "@/lib/store";
import { worldviewState } from "@/pagestate";

const INTRO = (
  <>
    <h1>placewise Sandbox</h1>
    <p>Every place on this map, and every answer about it, comes from placewise packs on your own machine.</p>
    <ul className="hints">
      <li>
        <strong>Click</strong> an area to zoom to it and open its card.
      </li>
      <li>
        <strong>Double-click</strong> to resolve the exact point: every field, its source, and how each worldview answers.
      </li>
      <li>
        <strong>Right-click</strong> where areas lie on each other to choose one.
      </li>
      <li>
        <strong>Zoom in</strong> and the detail of the countries in view loads by itself.
      </li>
      <li>
        Pick a <strong>worldview</strong> at the bottom right, or compare two.
      </li>
    </ul>
  </>
);

/** The raw answer, folded. */
function Raw({ value }: { value: unknown }) {
  return (
    <details className="raw">
      <summary>The answer as JSON</summary>
      <pre id="inspector-json">{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}

function Content({ ctx, panel, current }: { ctx: Context | null; panel: Panel; current: string }) {
  if (panel.kind === "intro") return INTRO;
  if (panel.kind === "empty" || !ctx) return <p className="muted">Click an area, double-click a point, or draw a box or a polygon.</p>;
  if (panel.kind === "card") return <Card ctx={ctx} card={panel} current={current} />;
  if (panel.kind === "area") {
    const heading = <h2 id="inspect-title">{areaTitle(panel.area)}</h2>;
    if (panel.error) {
      return (
        <>
          {heading}
          <p className="error">{panel.error}</p>
        </>
      );
    }
    const answer = panel.answer;
    if (!answer) {
      return (
        <>
          {heading}
          <p className="muted" id="inspect-state" role="status">
            Looking up the area under {viewName(ctx.register, panel.wv)}…
          </p>
          <Skeleton lines={5} />
        </>
      );
    }
    const total = AREA_FIELDS.length;
    const straddle = answer.straddles.length;
    const summary = straddle
      ? `${total - straddle} of ${total} fields are the same everywhere in the area; ${straddle} straddle it (or can't be proven not to).`
      : `Every field is the same everywhere in the area.`;
    return (
      <>
        {heading}
        <p className="area-summary" id="area-summary">
          {summary}{" "}
          <span className="muted">Looked up at {answer.at.map(([y, x]) => `${y.toFixed(4)}, ${x.toFixed(4)}`).join("; ")} and proven for the whole area.</span>
        </p>
        <Answer ctx={ctx} r={answer.result} wv={panel.wv} area={answer} />
        <Raw value={answer} />
      </>
    );
  }
  const { title, lat, lon } = panel;
  const where = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
  const heading = (
    <h2 id="inspect-title">
      {title ? (
        <>
          {title} <span className="muted">{where}</span>
        </>
      ) : (
        where
      )}
    </h2>
  );
  if (panel.error) {
    return (
      <>
        {heading}
        <p className="error">{panel.error}</p>
      </>
    );
  }
  if (!panel.result) {
    return (
      <>
        {heading}
        <p className="muted" id="inspect-state" role="status">
          Looking up under {viewName(ctx.register, panel.wv)}…
        </p>
        <Skeleton lines={5} />
      </>
    );
  }
  return (
    <>
      {heading}
      <Answer ctx={ctx} r={panel.result} wv={panel.wv} />
      <section id="views-box">
        {panel.views ? (
          <Views ctx={ctx} views={panel.views} current={current} />
        ) : (
          <>
            <p className="muted" role="status">
              Looking up under every view…
            </p>
            <Skeleton lines={4} />
          </>
        )}
      </section>
      <section id="names-box">
        {panel.names?.length ? (
          <>
            <h3>Names in every language</h3>
            <Names ctx={ctx} blocks={panel.names} />
          </>
        ) : null}
      </section>
      <Raw value={panel.result} />
    </>
  );
}

export function Inspector() {
  const { panel, ctx, state, firstMs, engineMs, totalMs, areaMs } = useStore(inspectorState);
  const { wv } = useStore(worldviewState);
  return (
    <div
      id="inspector"
      aria-live="polite"
      data-state={state}
      data-first-ms={firstMs}
      data-engine-ms={engineMs}
      data-total-ms={totalMs}
      data-area-ms={areaMs}
    >
      <Content ctx={ctx} panel={panel} current={wv} />
    </div>
  );
}
