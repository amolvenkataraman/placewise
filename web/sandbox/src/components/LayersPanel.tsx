// The Layers tab: the projection, imagery under the map, a switch per kind of layer, every layer
// of the open packs, and a reset of each, or of every setting of the page. sandbox.ts and
// layerpanel.ts keep its state; the language is chosen beside the worldview (LanguagePicker.tsx).

import { IMAGERY, imagerySource } from "@placewise/map";
import type { ReactNode } from "react";

import { NativeSelect } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { imageryActions, imageryState } from "@/imagerypanel";
import { layerActions, layersState } from "@/layerpanel";
import { useStore } from "@/lib/store";
import { projectionActions, projectionState, settingsActions } from "@/pagestate";

/** A section's heading, with its reset button on the right. */
function Heading({ children, reset }: { children: ReactNode; reset?: { id: string; label: string; run(): void } }) {
  return (
    <div className="section-head">
      <h2>{children}</h2>
      {reset && (
        <button type="button" id={reset.id} className="plain" title={reset.label} onClick={reset.run}>
          Reset
        </button>
      )}
    </div>
  );
}

const PROJECTION_NOTES: Record<string, string> = {
  mercator: "Shapes stay true, sizes don't: Greenland looks as big as Africa. The web's own projection, best for a city.",
  globe: "Sizes as they are, the world seen from space. It turns into Mercator as you zoom in.",
};

function Projection() {
  const { value } = useStore(projectionState);
  return (
    <div id="projection-control">
      <label className="field">
        Projection
        <NativeSelect id="projection" title="How the round world is drawn flat" value={value} onChange={(event) => projectionActions.choose(event.target.value)}>
          <option value="mercator">Mercator</option>
          <option value="globe">Globe</option>
        </NativeSelect>
      </label>
      <p className="muted" id="projection-note">
        {PROJECTION_NOTES[value]}
      </p>
    </div>
  );
}

function Imagery() {
  const { id, key: apiKey } = useStore(imageryState);
  const source = id ? imagerySource(id) : undefined;
  const note = source
    ? `${source.note}. Its tiles come from the provider over the internet, which sees the part of the map you look at.${
        source.needsKey && !apiKey ? " Enter your key to show it." : ""
      }`
    : "Imagery comes from its provider over the internet, only once you choose one.";
  return (
    <div id="imagery-control">
      <label className="field">
        Imagery
        <NativeSelect
          id="imagery"
          title="Aerial or satellite imagery under the map"
          value={id ?? ""}
          onChange={(event) => imageryActions.choose(event.target.value || null)}
        >
          <option value="">None</option>
          {IMAGERY.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title}
            </option>
          ))}
        </NativeSelect>
      </label>
      <label className="field" id="imagery-key-field" hidden={!source?.needsKey}>
        Key
        <input
          id="imagery-key"
          key={source?.needsKey ?? ""}
          type="password"
          autoComplete="off"
          spellCheck={false}
          defaultValue={apiKey}
          onBlur={(event) => imageryActions.setKey(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") imageryActions.setKey(event.currentTarget.value);
          }}
          className="h-9 min-w-0 flex-1 rounded-lg border border-input bg-card px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
        />
      </label>
      <p className="muted" id="imagery-note">
        {note}
      </p>
    </div>
  );
}

function Groups() {
  const { groups } = useStore(layersState);
  return (
    <>
    <Heading reset={{ id: "layers-reset-groups", label: "Every kind of layer and every layer as at first", run: () => layerActions.reset() }}>
      What the map shows
    </Heading>
    <ul id="layer-groups" className="my-3 list-none divide-y divide-border border-y border-border p-0">
      {groups.map((g) => (
        <li key={g.id}>
          <label className="flex cursor-pointer items-center gap-3 py-2.5">
            <Switch data-group={g.id} checked={g.on} onCheckedChange={(on) => layerActions.setGroup(g.id, on)} />
            <span className="leading-snug">
              {g.title}
              {g.note && <small className="block text-xs text-muted-foreground">{g.note}</small>}
            </span>
          </label>
        </li>
      ))}
    </ul>
    </>
  );
}

function EveryLayer() {
  const { packs, note } = useStore(layersState);
  return (
    <details>
      <summary>Every layer of the open packs</summary>
      <div id="layer-list">
        {packs.map(({ pack, shareAlike, layers }) => (
          <fieldset className="pack" key={pack}>
            <legend>
              {pack}
              {shareAlike && (
                <>
                  {" "}
                  <span className="badge odbl" title="Share-alike data (ODbL): what you make from it must be shared under the same licence">
                    ODbL
                  </span>
                </>
              )}
            </legend>
            <ul>
              {layers.map((l) => (
                <li key={l.key}>
                  <label>
                    <input
                      type="checkbox"
                      data-key={l.key}
                      checked={l.on}
                      onChange={(event) => layerActions.setLayer(l.key, event.target.checked)}
                    />{" "}
                    {l.layer}
                  </label>{" "}
                  <span className="muted">{l.detail}</span>
                </li>
              ))}
            </ul>
          </fieldset>
        ))}
        {note && <p className="muted">{note}</p>}
      </div>
    </details>
  );
}

function ResetAll() {
  return (
    <section className="reset-all">
      <Heading>Start again</Heading>
      <p className="muted">
        Every setting as at first: the layers, imagery, projection, language, worldview, comparison, the Data tab's colours and the
        theme. Keys you entered for imagery stay in this browser.
      </p>
      <button type="button" id="reset-all" onClick={() => settingsActions.resetAll()}>
        Reset every setting
      </button>
    </section>
  );
}

export function LayersPanel() {
  return (
    <>
      <h1>Layers</h1>
      <Projection />
      <Imagery />
      <Groups />
      <EveryLayer />
      <ResetAll />
    </>
  );
}
