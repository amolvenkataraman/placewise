// The Layers tab: the language places are named in, imagery under the map, a switch per kind of
// layer, and every layer of the open packs. sandbox.ts and layerpanel.ts keep its state.

import { IMAGERY, imagerySource } from "@placewise/map";

import { NativeSelect } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { imageryActions, imageryState } from "@/imagerypanel";
import { layerActions, layersState } from "@/layerpanel";
import { useStore } from "@/lib/store";
import { languageActions, languageState } from "@/pagestate";

function Language() {
  const { value, common, more } = useStore(languageState);
  return (
    <label className="field">
      Names in
      <NativeSelect
        id="language"
        title="The language labels and answers are named in"
        value={value}
        onChange={(event) => languageActions.choose(event.target.value)}
      >
        {common.map(([tag, label]) => (
          <option key={tag} value={tag}>
            {label}
          </option>
        ))}
        {more.length > 0 && (
          <optgroup label="More languages">
            {more.map(([tag, label]) => (
              <option key={tag} value={tag}>
                {label}
              </option>
            ))}
          </optgroup>
        )}
      </NativeSelect>
    </label>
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

export function LayersPanel() {
  return (
    <>
      <h1>Layers</h1>
      <Language />
      <Imagery />
      <Groups />
      <EveryLayer />
    </>
  );
}
